"""プロジェクト内の保存先とモデル設定。"""

import json
import os
from pathlib import Path

from rag import env_file

# 定数: リポジトリルートの絶対パス。
PROJECT_ROOT = Path(__file__).resolve().parents[2]
# 定数: 取得するモデルとリモートコードの固定リビジョン。
MODEL_PINS = json.loads((PROJECT_ROOT / "model-cache.json").read_text(encoding="utf-8"))
# 定数: 検索対象フォルダーを書いた環境ごとの設定ファイル（.env の SEARCH_ROOTS。Gitに含めない）。
SEARCH_ROOTS_PATH = env_file.ENV_PATH
# 定数: 検索対象フォルダー（WSL内のパス）。登録・検索・プレビュー・削除の許可範囲。
DATA_ROOTS = env_file.search_roots()
# 定数: 互換用。先頭の検索対象フォルダー（未設定なら無し。使う前にprepare_directoriesで止める）。
DATA_ROOT = DATA_ROOTS[0] if DATA_ROOTS else None
# 定数: 任意の出力ファイルの保存先。
OUTPUT_ROOT = PROJECT_ROOT / "output"
# 定数: Linux 側のランタイム保存先。WSL 仮想ディスク内に置く。
# 定数: 保存場所を専用WSL仮想ディスク内に固定する。
RUNTIME_ROOT = Path("/home/nook/runtime")
# 定数: 移行元として保持する旧Qdrant Localの保存先。
LEGACY_QDRANT_PATH = RUNTIME_ROOT / "qdrant_data"
# 定数: 専用WSL内のQdrant Serverと接続先。
QDRANT_SERVER_ROOT = RUNTIME_ROOT / "qdrant-server"
QDRANT_PORT = int(os.environ.get("NOOK_QDRANT_PORT", "6333"))
QDRANT_URL = f"http://127.0.0.1:{QDRANT_PORT}"
# 定数: 更新判定用 SQLite ファイル。
INDEX_STATE_PATH = RUNTIME_ROOT / "index_state.sqlite3"
# 定数: 動画フレームなどの一時ファイル保存先。
TEMP_ROOT = RUNTIME_ROOT / "tmp"
# 定数: Hugging Face モデルの固定リビジョン。
MODEL_ID = MODEL_PINS["checkpoint"]["repo_id"]
MODEL_REVISION = MODEL_PINS["checkpoint"]["revision"]
# 定数: Qdrant コレクションとベクトルの仕様。
COLLECTION_NAME = "rag_multimodal"
VECTOR_SIZE = 1024
# 定数: 全形式のベクトルを保存する数値型。
VECTOR_DATATYPE = "float16"
# 定数: 初期PoC用のテキスト分割幅と重複幅。
TEXT_CHUNK_SIZE = 1000
TEXT_CHUNK_OVERLAP = 100
# 定数: 動画のフレーム抽出間隔とシーン検出感度。
VIDEO_SAMPLE_INTERVAL = 5.0
VIDEO_SCENE_THRESHOLD = 27.0

# 定数: キャッシュと一時ファイルをWSL仮想ディスク内に集約する。
os.environ["RAG_RUNTIME_DIR"] = str(RUNTIME_ROOT)
os.environ["HF_HOME"] = str(RUNTIME_ROOT / "cache" / "huggingface")
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TORCH_HOME"] = str(RUNTIME_ROOT / "cache" / "torch")
os.environ["XDG_CACHE_HOME"] = str(RUNTIME_ROOT / "cache" / "xdg")
os.environ["PIP_CACHE_DIR"] = str(RUNTIME_ROOT / "cache" / "pip")
os.environ["TMPDIR"] = str(TEMP_ROOT)


def prepare_directories() -> None:
    """入力共有を確認し、WSL仮想ディスク内の作業ディレクトリを作る。"""
    if not DATA_ROOTS:
        raise RuntimeError(f"検索対象フォルダー（SEARCH_ROOTS）が設定されていません: {SEARCH_ROOTS_PATH}")
    for data_root in DATA_ROOTS:
        # /mnt/<共有名> 配下は、その共有がマウントされていることを確認する。
        parts = data_root.parts
        if len(parts) >= 3 and parts[1] == "mnt":
            mount_root = Path(*parts[:3])
            if not mount_root.is_mount():
                raise RuntimeError(f"入力共有がWSLにマウントされていません: {mount_root}")
        if not data_root.is_dir():
            raise RuntimeError(f"入力フォルダーがありません: {data_root}")
    for directory in (
        OUTPUT_ROOT,
        QDRANT_SERVER_ROOT,
        TEMP_ROOT,
        RUNTIME_ROOT / "frames",
        RUNTIME_ROOT / "logs",
        RUNTIME_ROOT / "cache" / "huggingface",
        RUNTIME_ROOT / "cache" / "torch",
        RUNTIME_ROOT / "cache" / "xdg",
        RUNTIME_ROOT / "cache" / "pip",
    ):
        directory.mkdir(parents=True, exist_ok=True)


prepare_directories()
