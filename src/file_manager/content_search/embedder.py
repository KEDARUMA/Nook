"""ファイルマネージャーRAGで共有する埋め込みモデル（初回利用時に読み込み、計算は1本ずつ）。"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Sequence

from .media import AUDIO_RATE

# 定数: EmbeddingGemma 2の保存ベクトル次元とモデル設定の位置。
VECTOR_SIZE = 256
MODEL_PINS_PATH = Path(__file__).resolve().parents[3] / "model-cache.json"

# 状態: 読み込み済みのモデルと、読み込み・計算を1本に絞るロック。
_MODEL = None
_LOAD_LOCK = threading.Lock()
_ENCODE_LOCK = threading.Lock()


class LockedEmbedder:
    """検索と登録が同じGPUモデルを同時に使わないよう、計算ごとにロックする。"""

    def __init__(self, model) -> None:
        self._model = model

    def embed_texts(self, texts: Sequence[str]):
        """テキストをベクトルにする。"""
        with _ENCODE_LOCK:
            return self._model.embed_texts(texts)

    def embed_queries(self, texts: Sequence[str]):
        """検索文用の指示でテキストを埋め込む。"""
        with _ENCODE_LOCK:
            return self._model.embed_texts(texts, prompt_name="SearchQuery")

    def embed_media(self, kind: str, data):
        """動画区間または音声区間を埋め込む。"""
        with _ENCODE_LOCK:
            return self._model.embed_media(kind, data)

    def embed_images(self, paths: Sequence[Path]):
        """画像をベクトルにする。枚数が多い（漫画・動画）ときは小分けにロックし、検索を長く待たせない。"""
        import numpy as np

        paths = list(paths)
        if len(paths) <= LOCK_BATCH:
            with _ENCODE_LOCK:
                return self._model.embed_images(paths)
        parts = []
        for start in range(0, len(paths), LOCK_BATCH):
            with _ENCODE_LOCK:
                parts.append(self._model.embed_images(paths[start : start + LOCK_BATCH]))
        return np.concatenate(parts, axis=0)


# 定数: 1回のロックで計算する画像の枚数。
LOCK_BATCH = 4


class GemmaEmbedder:
    """EmbeddingGemma 2で各入力を共通の256次元空間に埋め込む。"""

    def __init__(self) -> None:
        # キャッシュとオフライン設定をモデルライブラリより先に読み込む。
        from rag import config  # noqa: F401
        import torch
        from sentence_transformers import SentenceTransformer

        if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported(including_emulation=False):
            raise RuntimeError("EmbeddingGemma 2の実行にはBF16対応のCUDA GPUが必要です")
        pin = json.loads(MODEL_PINS_PATH.read_text(encoding="utf-8"))["embeddinggemma2"]
        self.model = SentenceTransformer(
            pin["repo_id"], revision=pin["revision"], device="cuda", local_files_only=True,
            model_kwargs={"dtype": torch.bfloat16},
        )

    def _encode(self, values, **options):
        """埋め込みを256次元に切り詰めて正規化し、BF16の値をFP32で渡す。"""
        return self.model.encode(
            values, batch_size=LOCK_BATCH, truncate_dim=VECTOR_SIZE, normalize_embeddings=True,
            convert_to_tensor=True, show_progress_bar=False, **options,
        ).float().cpu().numpy()

    def embed_texts(self, texts, *, prompt_name="Document"):
        """文書または検索文を埋め込む。"""
        return self._encode(list(texts), prompt_name=prompt_name)

    def embed_images(self, paths):
        """画像をファイルパスから埋め込む。"""
        return self._encode([{"image": str(path)} for path in paths])

    def embed_media(self, kind, data):
        """デコード済みの区間をモダリティに合わせて埋め込む。"""
        if kind == "video":
            return self._encode({"video": data}, processing_kwargs={"video": {"do_sample_frames": False}})
        return self._encode({"audio": {"array": data, "sampling_rate": AUDIO_RATE}})


def get_embedder() -> LockedEmbedder:
    """モデルを（未読み込みなら読み込んで）返す。"""
    global _MODEL
    with _LOAD_LOCK:
        if _MODEL is None:
            _MODEL = GemmaEmbedder()
        return LockedEmbedder(_MODEL)
