"""Nookの接続先と検索対象を設定ファイルから読む。"""

import json
import os
import re
from pathlib import Path

# 定数: rag サブディレクトリと、環境ごとの設定ファイル。
PROJECT_ROOT = Path(__file__).resolve().parents[2]
# 定数: 通常版に使うJSON設定と、旧形式のファイル名。
JSON_PATH = PROJECT_ROOT / "nook.config.json"
LEGACY_PATH = PROJECT_ROOT / ".env"
ENV_PATH = Path(os.environ.get("NOOK_CONFIG_FILE") or os.environ.get("NOOK_ENV_FILE")
                or (JSON_PATH if JSON_PATH.exists() or not LEGACY_PATH.exists() else LEGACY_PATH))
# 定数: 複数の値の区切り文字（パスに空白を含められるよう | を使う）。
LIST_SEPARATOR = "|"
# 定数: 動画登録時に使うFFmpegのCPU復号スレッド数。
VIDEO_DECODE_KEY = "VIDEO_DECODE_THREADS"


def load_env(env_path: Path = ENV_PATH) -> dict:
    """設定を読む。旧形式では空行・コメントと値を囲む引用符を除く。"""
    if not env_path.is_file():
        return {}
    text = env_path.read_text(encoding="utf-8-sig")
    if env_path.suffix.casefold() == ".json":
        values = json.loads(text)
        if not isinstance(values, dict):
            raise ValueError(f"JSONの設定はオブジェクトで指定してください: {env_path}")
        return values
    values = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def video_decode_limit() -> int:
    """Nookのプロセスが使える論理CPU数を返す。"""
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0))
    return os.cpu_count() or 1


def video_decode_settings(config_path: Path | None = None) -> dict:
    """保存値と現在のCPU数から、画面とFFmpegで使う値を求める。"""
    config_path = config_path or Path(os.environ.get("NOOK_CONFIG_FILE") or ENV_PATH)
    limit = video_decode_limit()
    saved = load_env(config_path).get(VIDEO_DECODE_KEY)
    if config_path.suffix.casefold() != ".json":
        saved = int(saved) if saved and re.fullmatch(r"[0-9]+", saved) else None
    threads = min(saved, limit) if type(saved) is int and saved > 0 else None
    return {"threads": threads, "limit": limit, "effective": threads or limit}


def env_list(key: str, env_path: Path = ENV_PATH) -> list[str]:
    """JSONの配列を取得する。旧形式では | 区切りの値を読む。"""
    value = load_env(env_path).get(key, "")
    if isinstance(value, list):
        if any(not isinstance(item, str) or not item or any(ord(char) < 32 for char in item) for item in value):
            raise ValueError(f"{key} は空でない文字列の配列で指定してください: {env_path}")
        return value
    if not isinstance(value, str):
        raise ValueError(f"{key} は文字列の配列で指定してください: {env_path}")
    return [item.strip() for item in value.split(LIST_SEPARATOR) if item.strip()]


def env_paths(key: str, env_path: Path = ENV_PATH) -> list[Path]:
    """| 区切りのパスを Path の一覧で返す。"""
    return [Path(item) for item in env_list(key, env_path)]


def storage_entries(config_path: Path = ENV_PATH) -> list[dict]:
    """設定からストレージ接続の一覧を読む。"""
    configured = load_env(config_path).get("STORAGE_CONNECTIONS", [])
    if isinstance(configured, str):
        configured = json.loads(configured or "[]")
    if not isinstance(configured, list) or any(not isinstance(item, dict) for item in configured):
        raise ValueError("STORAGE_CONNECTIONS はJSONのオブジェクトの配列で指定してください")
    return configured


def smb_mount(entry: dict) -> tuple[str, str] | None:
    """まとめて登録したSMB共有の接続元とWSL側のマウント先を返す。"""
    if entry.get("kind") != "smb" or not any(key in entry for key in ("mount", "source", "roots")):
        return None
    source, mount = entry.get("source"), entry.get("mount")
    parts = source[2:].split("/") if isinstance(source, str) and source.startswith("//") else []
    if len(parts) < 2 or not all(parts):
        raise ValueError("SMBのsourceにはUNCの共有パスを指定してください")
    if not isinstance(mount, str) or not Path(mount).is_absolute():
        raise ValueError("SMBのmountにはWSLの絶対パスを指定してください")
    if any(ord(char) < 32 for char in source + mount):
        raise ValueError("SMBのパスに制御文字は使えません")
    return source, mount


def smb_roots(entry: dict, mount: str) -> list[tuple[Path, str]]:
    """SMB共有内の表示パスと表示名を返す。旧形式の相対パスにも対応する。"""
    roots = entry.get("roots")
    if not isinstance(roots, list):
        raise ValueError("SMBのrootsはpathとlabelを持つオブジェクトの配列で指定してください")
    mount_path = Path(mount)
    folders = []
    for root in roots:
        if not isinstance(root, (dict, str)):
            raise ValueError("SMBのrootsに不正な項目があります")
        legacy = isinstance(root, str)
        value = root if legacy else root.get("path")
        if not isinstance(value, str) or not value or any(ord(char) < 32 for char in value):
            raise ValueError("SMBのrootsに不正なパスがあります")
        path = Path(value)
        if ".." in path.parts or "\\" in value:
            raise ValueError("SMBのrootsに不正なパスがあります")
        if legacy:
            if path.is_absolute():
                raise ValueError("旧形式のSMBのrootsは共有内の相対パスを指定してください")
            path = mount_path / path
            label = path.name or str(path)
        else:
            if not path.is_absolute():
                raise ValueError("SMBのrootsのpathにはWSLの絶対パスを指定してください")
            label = root.get("label")
        if not path.is_relative_to(mount_path):
            raise ValueError("SMBのrootsのpathはマウント先の配下を指定してください")
        if not isinstance(label, str) or not label.strip() or any(ord(char) < 32 for char in label):
            raise ValueError("SMBのrootsのlabelには空でない表示名を指定してください")
        folders.append((path, label))
    return folders


def connection_paths(entry: dict) -> list[Path]:
    """ローカルまたはSMBの接続から、表示するWSLパスを順番に返す。"""
    share = smb_mount(entry)
    if share is not None:
        return [path for path, _ in smb_roots(entry, share[1])]
    if entry.get("kind") == "local" and "roots" in entry:
        return [path for path, _ in local_roots(entry)]
    if entry.get("kind") in {"local", "smb"}:
        path = entry.get("path")
        if not isinstance(path, str) or not Path(path).is_absolute():
            raise ValueError("ストレージのpathにはWSLの絶対パスを指定してください")
        return [Path(path)]
    return []


def root_settings(entry: dict) -> list[dict]:
    """各ルートのパスと表示名を検証し、設定順に返す。"""
    roots = entry.get("roots")
    if not isinstance(roots, list) or not roots:
        raise ValueError("rootsにはpathとlabelを持つオブジェクトを1件以上指定してください")
    for root in roots:
        if not isinstance(root, dict):
            raise ValueError("rootsに不正な項目があります")
        path, label = root.get("path"), root.get("label")
        if not isinstance(path, str) or any(ord(char) < 32 for char in path):
            raise ValueError("rootsのpathが不正です")
        if not isinstance(label, str) or not label.strip() or any(ord(char) < 32 for char in label):
            raise ValueError("rootsのlabelには空でない表示名を指定してください")
    return roots


def local_roots(entry: dict) -> list[tuple[Path, str]]:
    """ローカルのWindowsまたはWSLの絶対パスと表示名を返す。"""
    folders = []
    for root in root_settings(entry):
        value = root["path"]
        if drive := re.fullmatch(r"([a-zA-Z]):[\\/](.*)", value):
            value = f"/mnt/{drive[1].lower()}/" + drive[2].replace("\\", "/")
        path = Path(value)
        if not path.is_absolute() or ".." in path.parts or "\\" in value or value.startswith("//"):
            raise ValueError("ローカルのrootsのpathにはWindowsかWSLの絶対パスを指定してください")
        folders.append((path, root["label"]))
    return folders


def share_mounts(config_path: Path = ENV_PATH) -> list[tuple[str, str]]:
    """WSLの起動時にマウントする共有を、旧設定にも対応して返す。"""
    old_sources = env_list("SHARE_DEVICES", config_path)
    old_mounts = env_list("SHARE_MOUNTS", config_path)
    if len(old_sources) != len(old_mounts):
        raise ValueError("旧設定の SHARE_DEVICES と SHARE_MOUNTS の件数が一致しません")
    mounts: dict[str, str] = {}
    shares = list(zip(old_sources, old_mounts))
    for entry in storage_entries(config_path):
        share = smb_mount(entry)
        if share is not None:
            shares.append(share)
    for source, mount in shares:
        if mount in mounts and mounts[mount] != source:
            raise ValueError(f"同じマウント先に異なるSMB共有が指定されています: {mount}")
        mounts[mount] = source
    return [(source, mount) for mount, source in mounts.items()]


def search_roots(env_path: Path = ENV_PATH) -> list[Path]:
    """ファイルマネージャーと共通の検索ルートを返す。"""
    configured = env_paths("FILE_MANAGER_ROOTS", env_path) or env_paths("SEARCH_ROOTS", env_path)
    return configured or [path for entry in storage_entries(env_path) for path in connection_paths(entry)]


def explorer_roots(env_path: Path = ENV_PATH) -> list[Path]:
    """旧形式の一覧ルートを返す。追加接続のルートは接続管理で組み立てる。"""
    return (env_paths("FILE_MANAGER_ROOTS", env_path) or env_paths("EXPLORER_ROOTS", env_path)
            or env_paths("SEARCH_ROOTS", env_path))
