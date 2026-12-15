"""Jina CLIP v2 によるテキスト・画像Embedding。"""

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Sequence

# 環境変数を外部ライブラリが読む前に設定する。
from .config import MODEL_ID, MODEL_REVISION, VECTOR_SIZE

import numpy as np
import torch
from PIL import Image
from sentence_transformers import SentenceTransformer

# 定数: Embedding処理の診断ログ。
LOGGER = logging.getLogger(__name__)
# 定数: 画像をまとめてGPUに渡す枚数。RTX 3070の実測で最速（16以上はVRAMを超えて低速化）。
IMAGE_BATCH_SIZE = 8
# 定数: 計算前に画像を収める枠の一辺。モデルが512×512で計算するため、前処理を軽くする。
IMAGE_MAX_SIDE = 512


class EmbeddingProvider:
    """テキストと画像を同じベクトル空間へ変換する。"""

    def __init__(self, device: str = "cuda") -> None:
        """モデルを読み込み、指定デバイスを選ぶ。"""
        model_started = time.perf_counter()
        LOGGER.info(
            "embedding.model.load.started device=%s model=%s revision=%s",
            device,
            MODEL_ID,
            MODEL_REVISION,
        )
        if device == "cuda" and not torch.cuda.is_available():
            LOGGER.error("embedding.model.load.failed reason=cuda_unavailable")
            raise RuntimeError(
                "CUDA GPUを利用できません。WSL内のGPU設定を確認してください。"
            )
        self.device = device
        try:
            self.model = SentenceTransformer(
                MODEL_ID,
                revision=MODEL_REVISION,
                trust_remote_code=True,
                device=device,
            )
        except Exception:
            LOGGER.exception("embedding.model.load.failed device=%s", device)
            raise
        if device == "cuda":
            # GPUではfloat16で計算する（float32の約2倍速く、ベクトルはほぼ同じ）。
            self.model.half()
        LOGGER.info(
            "embedding.model.load.completed elapsed_seconds=%.3f",
            time.perf_counter() - model_started,
        )

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        """テキスト一覧を正規化済みベクトルへ変換する。"""
        if not texts:
            return np.empty((0, VECTOR_SIZE), dtype=np.float32)
        encode_started = time.perf_counter()
        LOGGER.info("embedding.text.encode.started item_count=%d", len(texts))
        try:
            vectors = self.model.encode(
                list(texts),
                batch_size=1,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
        except Exception:
            LOGGER.exception(
                "embedding.text.encode.failed item_count=%d", len(texts)
            )
            raise
        LOGGER.info(
            "embedding.text.encode.completed item_count=%d elapsed_seconds=%.3f",
            len(texts),
            time.perf_counter() - encode_started,
        )
        return np.asarray(vectors, dtype=np.float32)

    def embed_images(self, image_paths: Sequence[Path]) -> np.ndarray:
        """画像ファイル一覧を、まとめた枚数ずつ正規化済みベクトルへ変換する。

        GPUが1組を計算している間に、次の組の画像を別スレッドで読み込む。
        """
        if not image_paths:
            return np.empty((0, VECTOR_SIZE), dtype=np.float32)
        chunks = [
            list(image_paths[start : start + IMAGE_BATCH_SIZE])
            for start in range(0, len(image_paths), IMAGE_BATCH_SIZE)
        ]
        results = []
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="image-decode") as decoder:
            pending = decoder.submit(self._decode_images, chunks[0])
            for index in range(len(chunks)):
                images = pending.result()
                if index + 1 < len(chunks):
                    pending = decoder.submit(self._decode_images, chunks[index + 1])
                results.append(self._encode_images(images))
        return np.concatenate(results, axis=0)

    def _decode_images(self, image_paths: Sequence[Path]) -> list:
        """画像ファイルを読み込み、RGB画像の一覧にする。"""
        decode_started = time.perf_counter()
        LOGGER.info("embedding.image.decode.started image_count=%d", len(image_paths))
        images = []
        try:
            for image_index, image_path in enumerate(image_paths, start=1):
                LOGGER.info(
                    "embedding.image.decode.item_started index=%d extension=%s",
                    image_index,
                    image_path.suffix.casefold(),
                )
                with Image.open(image_path) as image:
                    image_format = image.format or "unknown"
                    width, height = image.size
                    # JPEGは縮小しながら読み込み、縦横比を保ってIMAGE_MAX_SIDEの枠に収める。
                    image.draft("RGB", (IMAGE_MAX_SIDE, IMAGE_MAX_SIDE))
                    rgb = image.convert("RGB")
                    rgb.thumbnail((IMAGE_MAX_SIDE, IMAGE_MAX_SIDE), Image.Resampling.LANCZOS)
                    images.append(rgb)
                LOGGER.info(
                    "embedding.image.decode.item_completed index=%d format=%s width=%d height=%d",
                    image_index,
                    image_format,
                    width,
                    height,
                )
        except Exception:
            LOGGER.exception(
                "embedding.image.decode.failed image_count=%d", len(image_paths)
            )
            raise
        LOGGER.info(
            "embedding.image.decode.completed image_count=%d elapsed_seconds=%.3f",
            len(image_paths),
            time.perf_counter() - decode_started,
        )
        return images

    def _encode_images(self, images: list) -> np.ndarray:
        """読み込み済みの画像をまとめてGPUで計算する。VRAM不足なら半分ずつ計算し直す。"""
        encode_started = time.perf_counter()
        LOGGER.info("embedding.image.encode.started image_count=%d", len(images))
        try:
            vectors = self.model.encode(
                images,
                batch_size=len(images),
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
        except torch.cuda.OutOfMemoryError:
            if len(images) == 1:
                LOGGER.exception("embedding.image.encode.failed image_count=1")
                raise
            torch.cuda.empty_cache()
            LOGGER.warning("embedding.image.encode.split image_count=%d", len(images))
            middle = len(images) // 2
            return np.concatenate(
                [self._encode_images(images[:middle]), self._encode_images(images[middle:])],
                axis=0,
            )
        except Exception:
            LOGGER.exception(
                "embedding.image.encode.failed image_count=%d", len(images)
            )
            raise
        LOGGER.info(
            "embedding.image.encode.completed image_count=%d elapsed_seconds=%.3f",
            len(images),
            time.perf_counter() - encode_started,
        )
        return np.asarray(vectors, dtype=np.float32)
