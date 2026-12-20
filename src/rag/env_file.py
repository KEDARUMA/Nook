"""環境ごとの設定（共有のマウント・対象フォルダー）を書いた .env を読む。

.env はGitに含めない。書式は .env.example を参照（KEY=値、複数の値は | 区切り）。
"""

import os
from pathlib import Path

# 定数: rag サブディレクトリと、環境ごとの設定ファイル。
PROJECT_ROOT = Path(__file__).resolve().parents[2]
# 定数: 起動モードが指定した設定ファイル。通常はリポジトリ直下の .env。
ENV_PATH = Path(os.environ.get("NOOK_ENV_FILE") or PROJECT_ROOT / ".env")
# 定数: 複数の値の区切り文字（パスに空白を含められるよう | を使う）。
LIST_SEPARATOR = "|"


def load_env(env_path: Path = ENV_PATH) -> dict[str, str]:
    """KEY=値 の行を読む。空行・#で始まる行は無視し、値を囲む引用符は外す。無ければ空。"""
    values: dict[str, str] = {}
    if not env_path.is_file():
        return values
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def env_list(key: str, env_path: Path = ENV_PATH) -> list[str]:
    """| 区切りの値を前後の空白を除いた一覧で返す（空の要素は除く）。"""
    value = load_env(env_path).get(key, "")
    return [item.strip() for item in value.split(LIST_SEPARATOR) if item.strip()]


def env_paths(key: str, env_path: Path = ENV_PATH) -> list[Path]:
    """| 区切りのパスを Path の一覧で返す。"""
    return [Path(item) for item in env_list(key, env_path)]


def search_roots(env_path: Path = ENV_PATH) -> list[Path]:
    """RAG登録・検索の対象フォルダー（SEARCH_ROOTS）。"""
    return env_paths("SEARCH_ROOTS", env_path)


def explorer_roots(env_path: Path = ENV_PATH) -> list[Path]:
    """エクスプローラーのルートに並べるフォルダー（EXPLORER_ROOTS。未設定なら SEARCH_ROOTS と同じ）。"""
    return env_paths("EXPLORER_ROOTS", env_path) or search_roots(env_path)
