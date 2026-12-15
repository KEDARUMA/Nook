"""共有フォルダーを閲覧・操作するローカルWebサーバー（RAG検索とは独立）。

一覧はファイル台帳（file_ledger.sqlite3）から作り、削除・コピー・リネームは実ファイルと台帳の両方へ反映する。
"""

import argparse
import gzip
import hashlib
import json
import logging
import math
import mimetypes
import io
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from collections.abc import Callable
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

# 定数: ファイルマネージャーの配置先とPythonソースのルート。
MODULE_DIRECTORY = Path(__file__).resolve().parent
SOURCE_DIRECTORY = MODULE_DIRECTORY.parent
if str(SOURCE_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SOURCE_DIRECTORY))

from rag import env_file  # noqa: E402  環境ごとの設定（.env）
from file_manager import ledger as file_ledger  # noqa: E402  台帳の同期（update-ledger.pyと同じ処理）
from file_manager import video_split  # noqa: E402  長い動画の分割（split-long-videos.pyと同じ処理）
from rag.duplicates import DUPLICATE_SIMILARITY_THRESHOLD  # noqa: E402
# ファイルマネージャーRAGの登録状態とファイル名検索（標準ライブラリのみ。モデル・Qdrantは検索・登録時に読む）。
from file_manager.content_search import job as rag_job  # noqa: E402
from file_manager.content_search import names as rag_names  # noqa: E402
from file_manager.content_search import state as rag_state  # noqa: E402
# 定数: ルート直下に並べる共有フォルダーを書いた環境ごとの設定ファイル（Gitに含めない）。
ROOTS_CONFIG_PATH = env_file.ENV_PATH
# 定数: 一覧の取得元となるファイル台帳（scripts/update-ledger.pyが作るSQLite）。
DEFAULT_LEDGER_PATH = Path("/home/argonaut/runtime/file_ledger.sqlite3")
# 定数: 台帳でパスを持つテーブル（操作時に同じ変更を反映する）。
LEDGER_TABLES = ("files", "videos", "scenes", "dirs")
# 定数: 台帳のkind列を拡張子から決める対応表（file_manager.ledgerと同じ規則）。
LEDGER_KIND_BY_SUFFIX = {
    **{suffix: "video" for suffix in (".mp4", ".mov", ".mkv", ".avi", ".webm")},
    **{suffix: "image" for suffix in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")},
    **{suffix: "archive" for suffix in (".zip", ".rar")},
    ".pdf": "pdf",
    ".txt": "text",
}
# 定数: 台帳のパス区切り（update-ledger.pyと同じくOSの区切り）の次の文字。範囲検索の上限に使う。
_AFTER_SEP = chr(ord(os.sep) + 1)
# 定数: 画面の静的ファイルの置き場所。
UI_DIRECTORY = MODULE_DIRECTORY / "ui"
# 定数: 画面の組み込み位置に対応するビュワーのHTML・CSS・JavaScript断片。
VIEWER_DIRECTORY = SOURCE_DIRECTORY / "viewer"
VIEWER_FRAGMENTS = {
    "index.html": ("overlays.html",),
    "file-manager.js": ("viewer.js",),
    "file-manager.css": (
        "overlay-base.css", "comic-controls.css", "video-controls.css", "comic.css", "playback.css", "touch.css",
    ),
}
# 定数: ブラウザへ返す静的ファイルとMIMEタイプ。
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/explorer.css": ("file-manager.css", "text/css; charset=utf-8"),
    "/explorer.js": ("file-manager.js", "text/javascript; charset=utf-8"),
    "/icons.js": ("icons.js", "text/javascript; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json; charset=utf-8"),
    "/vendor/anvaka-panzoom.min.js": ("vendor/anvaka-panzoom.min.js", "text/javascript; charset=utf-8"),
}


def read_ui_asset(file_name: str) -> bytes:
    """断片を元の位置に組み込み、既存の表示順と初期化順で配信する。"""
    body = (UI_DIRECTORY / file_name).read_bytes()
    for fragment in VIEWER_FRAGMENTS.get(file_name, ()):
        if file_name.endswith(".html"):
            marker = f"<!-- viewer:{fragment} -->"
        else:
            marker = f"/* viewer:{fragment} */"
        start, found, end = body.partition(marker.encode("ascii"))
        if not found:
            raise ValueError(f"ビュワーの組み込み位置がありません: {fragment}")
        fragment_body = (VIEWER_DIRECTORY / fragment).read_bytes()
        body = start + fragment_body + end.removeprefix(b"\r").removeprefix(b"\n")
    return body


# 定数: 拡張子別の種類アイコン（file-icon-vectors、MIT）の置き場とURLの接頭辞・名前の形。
FILE_ICON_DIR_NAME = "vendor/file-icons"
FILE_ICON_URL_PREFIX = "/vendor/file-icons/"
FILE_ICON_NAME_PATTERN = re.compile(r"[a-z0-9]{1,8}\.svg")
# 定数: 新しいタブで表示する（ダウンロードしない）MIMEタイプの接頭辞。
INLINE_MIME_PREFIXES = ("image/", "video/", "audio/", "text/plain")
# 定数: 新しいタブで表示するMIMEタイプ。
INLINE_MIME_TYPES = {"application/pdf"}
# 定数: ファイル配信時の読み込み単位。
CHUNK_SIZE = 64 * 1024
# 定数: リクエスト本文の上限（パス一覧のJSONのみ受け付ける）。
MAX_BODY_SIZE = 4 * 1024 * 1024

# 定数: サムネイルを置く各フォルダー内のフォルダー名（台帳・RAG索引・一覧から除外する）。
THUMB_DIR_NAME = ".thumb"
# 定数: サムネイルの長辺（px）。
THUMB_MAX_SIDE = 160
# 定数: サムネイルを作る動画・画像の拡張子。
THUMB_VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".avi", ".webm"}
THUMB_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}
# 定数: 中の最初の画像をサムネイルにする書庫の拡張子。
THUMB_ARCHIVE_SUFFIXES = {".zip", ".rar", ".7z"}
# 定数: 書庫から取り出す画像の大きさの上限（バイト）。
THUMB_ARCHIVE_MEMBER_LIMIT = 64 * 1024 * 1024
# 定数: 分割RARの名前（part1.rarなど、扱わない）。
THUMB_SPLIT_RAR_PATTERN = re.compile(r"\.part0*\d+\.rar$", re.IGNORECASE)
# 定数: bsdtarで書庫内の名前を扱うための環境変数。
BSDTAR_ENV = {**os.environ, "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8"}
# 定数: 動画から切り出す位置（再生時間に対する割合）。
THUMB_VIDEO_POSITION = 0.1
# 定数: ffmpeg・ffprobeの待ち時間の上限（秒）。
THUMB_COMMAND_TIMEOUT = 60
# 状態: 同時に作るサムネイルの数を抑える（NAS・CPUの負荷対策）。
THUMB_SEMAPHORE = threading.Semaphore(2)
# 定数: サムネイル応答のブラウザキャッシュ時間（秒）。URLに更新日時を含めるので長めでよい。
THUMB_CACHE_SECONDS = 7 * 24 * 3600
# 定数: グリッド表示用サムネイルの種類（名前→(列数, 長辺px)）。無指定は従来の1枚サムネイル。
THUMB_GRID_VARIANTS = {"grid2": (2, 640), "grid3": (3, 960)}
# 定数: グリッド用の単体画像・タイルのJPEG画質。
THUMB_GRID_QUALITY = 85
# 定数: フォルダーのグリッド用サムネイルの縦横比（幅:高さ=4:3、画面のマスと同じ）と、アイコンをマスに収める割合。
THUMB_FOLDER_RATIO = 3 / 4
THUMB_FOLDER_ICON_SCALE = 0.8
# 定数: 背景のフォルダーの色（種類アイコンのfolder.svgと同じ。奥の面・タブと手前の面）。
THUMB_FOLDER_BACK_COLOR = (235, 186, 22, 255)
THUMB_FOLDER_FRONT_COLOR = (239, 206, 74, 255)
# 定数: 背景のフォルダーの形（幅・高さに対する割合）。タブの幅・奥の面の上端・手前の面の上端・角丸。
THUMB_FOLDER_TAB_WIDTH = 0.42
THUMB_FOLDER_BACK_TOP = 0.08
THUMB_FOLDER_FRONT_TOP = 0.2
THUMB_FOLDER_RADIUS = 0.03
# 定数: 背景のフォルダーを滑らかに描くための拡大倍率（大きく描いて縮める）。
THUMB_FOLDER_SUPERSAMPLE = 2
# 定数: 中身のアイコンの影（背景と同じ色のサブフォルダーも見分けられるように）。ぼかし半径・ずらし幅・濃さ。
THUMB_FOLDER_SHADOW_BLUR = 3
THUMB_FOLDER_SHADOW_OFFSET = 2
THUMB_FOLDER_SHADOW_OPACITY = 0.45

# 定数: コミックビュワーで開く書庫の拡張子。
COMIC_ARCHIVE_SUFFIXES = {".zip", ".rar", ".7z"}
# 定数: 書庫を全展開しておく一時フォルダー（既定）。
DEFAULT_COMIC_CACHE_PATH = Path(tempfile.gettempdir()) / "explorer-comics"
# 定数: 展開を残しておく冊数（古いものから消す）。
COMIC_CACHE_KEEP = 10
# 定数: 展開済みページ一覧のファイル名。
COMIC_MANIFEST_NAME = "pages.json"
# 定数: bsdtarで書庫を全展開するときの待ち時間の上限（秒）。
COMIC_EXTRACT_TIMEOUT = 600
# 定数: 表示用の縮小画像の長辺（px）・JPEG画質・保存先（展開フォルダー内）。スマホの表示を軽くするため。
COMIC_SCREEN_MAX_SIDE = 1600
COMIC_SCREEN_QUALITY = 85
COMIC_SCREEN_DIR_NAME = "screen"
# 定数: ページ選択用の小画像の長辺（px）と保存フォルダー名（展開フォルダーの中）。
COMIC_THUMB_MAX_SIDE = 320
COMIC_THUMB_DIR_NAME = "thumb"
# 状態: 同時に縮小する数を抑える（先読みの要求が重なってもCPUを使い切らないため）。
COMIC_SCREEN_SEMAPHORE = threading.Semaphore(3)
# 定数: フォルダー内の画像をコミックビュワーで見るときの縮小版の置き場（書庫の展開フォルダーの隣、ローカル）の接尾辞と、残す枚数。
IMAGE_SCREEN_CACHE_SUFFIX = "-images"
IMAGE_SCREEN_CACHE_KEEP = 2000
# 定数: 展開フォルダーのキー（32桁の16進数）と、展開したページ画像の名前（4桁の連番）。
COMIC_KEY_PATTERN = re.compile(r"[0-9a-f]{32}")
COMIC_PAGE_NAME_PATTERN = re.compile(r"\d{4}\.[a-z]+")
# 状態: 展開と古い展開の削除を直列化するロック。
COMIC_LOCK = threading.Lock()

# 定数: 診断ログ。
LOGGER = logging.getLogger(__name__)


class ExplorerError(Exception):
    """利用者に返す操作エラー。"""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def load_roots(config_path: Path = ROOTS_CONFIG_PATH) -> list[Path]:
    """環境ごとの設定（.env の EXPLORER_ROOTS、未設定なら SEARCH_ROOTS）から共有フォルダーの一覧を読む。"""
    roots = env_file.explorer_roots(config_path)
    if not roots:
        raise SystemExit(f"共有フォルダー（EXPLORER_ROOTS・SEARCH_ROOTS）が設定されていません: {config_path}")
    return roots


def split_virtual_path(virtual_path: str) -> list[str]:
    """仮想パス（ルート番号/サブ/...）を要素に分け、不正な要素を拒否する。"""
    if not virtual_path:
        return []
    parts = virtual_path.split("/")
    for part in parts:
        if part in {"", ".", ".."} or "\\" in part or "\0" in part:
            raise ExplorerError("不正なパスです")
    return parts


def _is_within(path: Path, root: Path) -> bool:
    """pathがroot自身またはその配下かを判定する。"""
    return path == root or root in path.parents


def _virtual_root_index(roots: list[Path], parts: list[str]) -> int:
    """仮想パスの共有ルート番号を、実ファイルを参照せず検証する。"""
    if not parts:
        raise ExplorerError("ルートは操作できません")
    try:
        root_index = int(parts[0])
    except ValueError as error:
        raise ExplorerError("不正なパスです") from error
    if not 0 <= root_index < len(roots):
        raise ExplorerError("共有フォルダーが見つかりません", 404)
    return root_index


def resolve_entry(roots: list[Path], virtual_path: str) -> tuple[Path, Path, bool]:
    """仮想パスを実パスへ変換する。戻り値は（実パス, ルート実パス, ルート自身か）。

    末尾要素はリンクを辿らず、親までをルート内で解決する（リンク自体の削除・リネームのため）。
    """
    parts = split_virtual_path(virtual_path)
    root_index = _virtual_root_index(roots, parts)
    root_real = roots[root_index].resolve()
    if len(parts) == 1:
        return root_real, root_real, True
    parent_real = root_real.joinpath(*parts[1:-1]).resolve()
    if not _is_within(parent_real, root_real):
        raise ExplorerError("共有フォルダーの外は操作できません", 403)
    return parent_real / parts[-1], root_real, False


# 定数: パス入力で前後から取り除く文字（空白と引用符）。
PATH_INPUT_STRIP = " \t\r\n\"'“”‘’"


def virtual_from_input(roots: list[Path], text: str) -> str:
    """入力されたパスを仮想パスにする。受け付ける形式は次の3つ。

    共有フォルダー名から（media/sub/a.mp4）、Linuxの実パス（/mnt/share2/media/sub/a.mp4）、
    UNC（\\\\ホスト\\共有名\\残り。/mnt/共有名/残り として扱う）。前後の空白・引用符は取り除く。
    """
    value = text.strip(PATH_INPUT_STRIP)
    if not value:
        raise ExplorerError("パスを入力してください")
    if value.startswith("\\\\"):
        parts = [part for part in value.split("\\") if part]
        if len(parts) < 2:
            raise ExplorerError("UNCパスには共有名が必要です")
        value = "/mnt/" + "/".join(parts[1:])
    if value.startswith("/"):
        parts = [part for part in value.split("/") if part]
        for index, root in enumerate(roots):
            for candidate in dict.fromkeys([Path(root), Path(root).resolve()]):
                root_parts = [part for part in str(candidate).split("/") if part]
                if parts[: len(root_parts)] == root_parts:
                    rest = parts[len(root_parts):]
                    return "/".join([str(index), *rest])
        raise ExplorerError("共有フォルダーの外のパスです", 403)
    parts = [part for part in value.split("/") if part]
    for index, root in enumerate(roots):
        if parts and parts[0] == (Path(root).name or str(root)):
            return "/".join([str(index), *parts[1:]])
    raise ExplorerError("共有フォルダー名で始まるパスではありません", 404)


def locate_path(roots: list[Path], text: str) -> dict:
    """入力されたパスの仮想パスと、フォルダーかどうかを返す。見つからなければエラー。"""
    virtual_path = virtual_from_input(roots, text)
    split_virtual_path(virtual_path)  # 「..」などの不正な要素を拒否する
    target = resolve_target(roots, virtual_path)
    if not target.exists():
        raise ExplorerError(f"見つかりません: {text.strip(PATH_INPUT_STRIP)}", 404)
    return {"path": virtual_path, "is_dir": target.is_dir()}


def resolve_target(roots: list[Path], virtual_path: str) -> Path:
    """一覧表示・配信用に、リンクも辿ってルート内の実体へ解決する。"""
    entry, root_real, _ = resolve_entry(roots, virtual_path)
    target = entry.resolve()
    if not _is_within(target, root_real):
        raise ExplorerError("共有フォルダーの外は操作できません", 403)
    return target


def open_ledger(ledger_path: Path) -> sqlite3.Connection:
    """既存のファイル台帳を開く（ない場合は新規作成せずエラーにする）。"""
    if not ledger_path.is_file():
        raise ExplorerError(f"ファイル台帳が見つかりません: {ledger_path}", 500)
    connection = sqlite3.connect(f"file:{ledger_path}?mode=rw", uri=True, timeout=30)
    connection.execute("PRAGMA busy_timeout=30000")
    # 同期より前の台帳にはフォルダーの記録（dirs）の表がないので作っておく（中身は次の同期で入る）。
    connection.execute("CREATE TABLE IF NOT EXISTS dirs (path TEXT PRIMARY KEY, mtime_ns INTEGER NOT NULL)")
    return connection


def ledger_key(roots: list[Path], virtual_path: str) -> str:
    """仮想パスを台帳のpath列と同じ形式（設定ルート＋相対パス）に変換する。"""
    parts = split_virtual_path(virtual_path)
    root_index = int(parts[0])
    return str(Path(roots[root_index]).joinpath(*parts[1:]))


def _under_condition() -> str:
    """指定パス自身とその配下に絞るSQL条件（主キーの範囲検索になる）。"""
    # 区切り文字の次の文字を上限にすると、「key＋区切り」で始まるパスだけが範囲に入る。
    return "(path = ? OR (path >= ? AND path < ?))"


def _under_params(key: str) -> tuple[str, str, str]:
    """_under_conditionへ渡す値を作る。"""
    return key, key + os.sep, key + _AFTER_SEP


def _kind_label(name: str, is_dir: bool) -> str:
    """「種類」列の表示名（拡張子の大文字、フォルダーは「フォルダー」）を返す。"""
    if is_dir:
        return "フォルダー"
    suffix = Path(name).suffix.lstrip(".").upper()
    return suffix or "ファイル"


def _format_mtime(mtime_ns: int | None) -> str:
    """台帳の更新日時（ナノ秒）を表示用の文字列にする。"""
    if not mtime_ns:
        return ""
    return datetime.fromtimestamp(mtime_ns / 1e9).strftime("%Y/%m/%d %H:%M")


def _entry_info(
    name: str, virtual_path: str, is_dir: bool, mtime_ns: int | None, size, star_level: int | None = None
) -> dict:
    """一覧の1行分の情報を作る。star_levelは★の段階（なしはNone、★は0、数字は1〜10）。"""
    return {
        "name": name,
        "path": virtual_path,
        "is_dir": is_dir,
        "modified": _format_mtime(mtime_ns),
        "mtime": (mtime_ns or 0) / 1e9,
        "kind": _kind_label(name, is_dir),
        "size": None if is_dir else size,
        "starred": star_level is not None and not is_dir,
        "star_level": None if is_dir else star_level,
    }


def list_directory(
    roots: list[Path],
    connection: sqlite3.Connection,
    virtual_path: str,
    starred: dict[str, int] | None = None,
) -> dict:
    """台帳から仮想パス配下の一覧を作る。空パスは共有フォルダーの一覧。

    starredは★付きファイルの台帳パスから★の段階への対応で、各ファイル行の★表示に使う。
    """
    starred = starred or {}
    if not virtual_path:
        entries = []
        for index, root in enumerate(roots):
            key = str(Path(root))
            latest = connection.execute(
                f"SELECT MAX(mtime_ns) FROM files WHERE {_under_condition()}", _under_params(key)
            ).fetchone()[0]
            info = _entry_info(root.name or key, str(index), True, latest, None)
            info["kind"] = "共有フォルダー"
            info["is_root"] = True
            info["available"] = root.is_dir()
            entries.append(info)
        return {"path": "", "entries": entries}

    parts = split_virtual_path(virtual_path)
    resolve_entry(roots, virtual_path)  # 仮想パスの検証（ルート番号・共有フォルダー外の拒否）
    key = ledger_key(roots, virtual_path)
    prefix = key + os.sep
    folders: dict[str, int] = {}
    files: list[dict] = []
    rows = connection.execute(
        "SELECT path, size, mtime_ns FROM files WHERE path >= ? AND path < ? ORDER BY path",
        (prefix, key + _AFTER_SEP),
    )
    for path, size, mtime_ns in rows:
        rest = path[len(prefix):]
        name, separator, _ = rest.partition(os.sep)
        if name == THUMB_DIR_NAME:
            continue  # サムネイル置き場は表示しない
        if separator:
            # 配下にファイルがあるフォルダー。更新日時は配下の最新値。
            folders[name] = max(folders.get(name, 0), mtime_ns)
        else:
            files.append(
                _entry_info(name, f"{virtual_path}/{name}", False, mtime_ns, size, starred.get(path))
            )
    # 同期で記録したフォルダーのうち直下のもの。中にファイルがない（空の）フォルダーも出し、日時はフォルダー自身のもの。
    dir_rows = connection.execute(
        "SELECT path, mtime_ns FROM dirs WHERE path >= ? AND path < ?", (prefix, key + _AFTER_SEP)
    )
    for path, mtime_ns in dir_rows:
        name = path[len(prefix):]
        if os.sep in name or name == THUMB_DIR_NAME or name in folders:
            continue
        # 読めなかったフォルダーの印（負の値）は日時なしにする。
        folders[name] = mtime_ns if mtime_ns >= 0 else None
    known_dir = connection.execute("SELECT 1 FROM dirs WHERE path = ?", (key,)).fetchone() is not None
    if not folders and not files and len(parts) > 1 and not known_dir:
        raise ExplorerError("フォルダーが見つかりません", 404)
    entries = [
        _entry_info(name, f"{virtual_path}/{name}", True, mtime_ns, None)
        for name, mtime_ns in folders.items()
    ]
    entries.extend(files)
    return {"path": virtual_path, "entries": entries}


def ledger_delete(connection: sqlite3.Connection, key: str) -> None:
    """台帳から指定パス自身とその配下の行を消す。"""
    for table in LEDGER_TABLES:
        connection.execute(f"DELETE FROM {table} WHERE {_under_condition()}", _under_params(key))


def ledger_add_copy(connection: sqlite3.Connection, source_key: str, target: Path, target_key: str) -> None:
    """複製したファイルを台帳へ追加し、動画情報・場面検出結果も新しいパスで複製する。"""
    # 複製先の実ファイルを読み直し、update-ledger.pyと同じ形式で記録する。
    if target.is_dir() and not target.is_symlink():
        paths = []
        for current, directory_names, file_names in os.walk(target):
            # サムネイル置き場は台帳へ入れない。
            directory_names[:] = [name for name in directory_names if name != THUMB_DIR_NAME]
            paths.extend(Path(current) / name for name in file_names)
            # 複製先のフォルダー（空のものも一覧に出すため）を実際の更新日時で記録する。
            connection.execute(
                "INSERT OR REPLACE INTO dirs (path, mtime_ns) VALUES (?, ?)",
                (target_key + current[len(str(target)):], os.stat(current).st_mtime_ns),
            )
    else:
        paths = [target]
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    new_stats: dict[str, tuple[int, int]] = {}
    for path in paths:
        stat = os.lstat(path)
        key = target_key + str(path)[len(str(target)):]
        new_stats[key] = (stat.st_size, stat.st_mtime_ns)
        connection.execute(
            "INSERT OR REPLACE INTO files (path, size, mtime_ns, kind, scanned_at) VALUES (?, ?, ?, ?, ?)",
            (key, stat.st_size, stat.st_mtime_ns,
             LEDGER_KIND_BY_SUFFIX.get(path.suffix.casefold(), "other"), now),
        )
    # 中身が同じなので、動画情報と場面検出結果はコピー元の値を複製先の大きさ・日時で引き継ぐ。
    video_rows = connection.execute(
        "SELECT path, duration, fps, width, height, codec, error FROM videos WHERE "
        + _under_condition(),
        _under_params(source_key),
    ).fetchall()
    for path, *values in video_rows:
        key = target_key + path[len(source_key):]
        if key in new_stats:
            connection.execute(
                "INSERT OR REPLACE INTO videos (path, size, mtime_ns, duration, fps, width, height, codec, error)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (key, *new_stats[key], *values),
            )
    scene_rows = connection.execute(
        f"SELECT path, threshold, scenes_json FROM scenes WHERE {_under_condition()}",
        _under_params(source_key),
    ).fetchall()
    for path, threshold, scenes_json in scene_rows:
        key = target_key + path[len(source_key):]
        if key in new_stats:
            connection.execute(
                "INSERT OR REPLACE INTO scenes (path, threshold, size, mtime_ns, scenes_json)"
                " VALUES (?, ?, ?, ?, ?)",
                (key, threshold, *new_stats[key], scenes_json),
            )


def ledger_sync_removed(connection: sqlite3.Connection, key: str, real_path: Path) -> None:
    """台帳の指定パス配下のうち、実ファイルが既にない行を消す（途中で失敗した削除の後始末）。"""
    rows = connection.execute(
        f"SELECT path FROM files WHERE {_under_condition()}", _under_params(key)
    ).fetchall()
    for (path,) in rows:
        if not os.path.lexists(str(real_path) + path[len(key):]):
            for table in LEDGER_TABLES:
                connection.execute(f"DELETE FROM {table} WHERE path = ?", (path,))
    dir_rows = connection.execute(
        f"SELECT path FROM dirs WHERE {_under_condition()}", _under_params(key)
    ).fetchall()
    for (path,) in dir_rows:
        if not os.path.lexists(str(real_path) + path[len(key):]):
            connection.execute("DELETE FROM dirs WHERE path = ?", (path,))


def ledger_rename(connection: sqlite3.Connection, old_key: str, new_key: str) -> None:
    """台帳のパスの先頭部分を新しい名前へ置き換える。"""
    # 新しい名前の位置に残っている古い行（実体はない）を先に消し、主キーの衝突を防ぐ。
    ledger_delete(connection, new_key)
    for table in LEDGER_TABLES:
        connection.execute(
            f"UPDATE {table} SET path = ? || substr(path, ?) WHERE {_under_condition()}",
            (new_key, len(old_key) + 1, *_under_params(old_key)),
        )


def thumb_path(entry: Path, variant: str = "", extension: str = "jpg") -> Path:
    """サムネイルの保存先（同じ階層の.thumb/元名.jpg、グリッド用は元名.grid2.jpg、フォルダーは名前.grid2.pngなど）を返す。"""
    suffix = f".{variant}" if variant else ""
    return entry.parent / THUMB_DIR_NAME / f"{entry.name}{suffix}.{extension}"


def thumb_paths(entry: Path) -> list[Path]:
    """項目の全種類のサムネイルの保存先を返す。削除・改名・移動で一緒に扱う。

    フォルダーのグリッド用（PNG）と、以前のJPEG形式の残りも含める。並び順は項目によらず同じ。
    """
    paths = [thumb_path(entry, variant) for variant in ("", *THUMB_GRID_VARIANTS)]
    return paths + [thumb_path(entry, variant, "png") for variant in THUMB_GRID_VARIANTS]


def _thumb_is_fresh(thumb: Path, source_stat: os.stat_result) -> bool:
    """サムネイルが元ファイルと同じ更新日時で作られたものか判定する。"""
    try:
        thumb_stat = thumb.stat()
    except OSError:
        return False
    # 共有フォルダーでは日時を書き換えられないため、元より新しければ有効とする。
    return thumb_stat.st_size > 0 and thumb_stat.st_mtime_ns >= source_stat.st_mtime_ns


def _video_duration(connection: sqlite3.Connection | None, key: str, source: Path) -> float:
    """動画の再生時間（秒）を台帳から、なければffprobeで調べる。分からなければ0。"""
    if connection is not None:
        row = connection.execute("SELECT duration FROM videos WHERE path = ?", (key,)).fetchone()
        if row and row[0]:
            return float(row[0])
    try:
        completed = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(source)],
            capture_output=True, text=True, timeout=THUMB_COMMAND_TIMEOUT, check=False,
        )
        return float(completed.stdout.strip() or 0)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0.0


def _write_thumb(source: Path, output: Path, duration: float) -> None:
    """動画は指定位置の1コマ、画像は縮小したものを長辺THUMB_MAX_SIDEのJPEGで書き出す。"""
    if source.suffix.casefold() in THUMB_VIDEO_SUFFIXES:
        position = max(0.0, duration * THUMB_VIDEO_POSITION)
        scale = (
            f"scale={THUMB_MAX_SIDE}:{THUMB_MAX_SIDE}:force_original_aspect_ratio=decrease"
        )
        completed = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{position:.3f}",
             "-i", str(source), "-frames:v", "1", "-vf", scale, "-q:v", "5", "-f", "image2", str(output)],
            capture_output=True, text=True, timeout=THUMB_COMMAND_TIMEOUT, check=False,
        )
        if completed.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
            raise ExplorerError(f"動画のサムネイルを作れません: {completed.stderr.strip()[-200:]}", 500)
        return
    from PIL import Image

    # 書庫は中の最初の画像をメモリへ取り出して使う。
    image_source = (
        io.BytesIO(archive_first_image(source))
        if source.suffix.casefold() in THUMB_ARCHIVE_SUFFIXES else source
    )
    try:
        with Image.open(image_source) as image:
            image.thumbnail((THUMB_MAX_SIDE, THUMB_MAX_SIDE))
            image.convert("RGB").save(output, "JPEG", quality=80)
    except Exception as error:  # 壊れた画像・巨大画像などPILの例外をまとめて扱う
        raise ExplorerError(f"画像のサムネイルを作れません: {error}", 500) from error


def _video_frame(source: Path, position: float, side: int):
    """動画の指定位置（秒）の1コマを長辺side以下のPIL画像で取り出す。"""
    from PIL import Image

    scale = f"scale={side}:{side}:force_original_aspect_ratio=decrease"
    completed = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{position:.3f}",
         "-i", str(source), "-frames:v", "1", "-vf", scale, "-q:v", "4",
         "-f", "image2pipe", "-vcodec", "mjpeg", "-"],
        capture_output=True, timeout=THUMB_COMMAND_TIMEOUT, check=False,
    )
    if completed.returncode != 0 or not completed.stdout:
        message = completed.stderr.decode("utf-8", "replace").strip()[-200:]
        raise ExplorerError(f"動画のコマを取り出せません: {message}", 500)
    image = Image.open(io.BytesIO(completed.stdout))
    image.load()
    return image


def _tile_images(images: list, columns: int, side: int):
    """画像をcolumns×columnsに並べた1枚（長辺side・マスの縦横比は1枚目に合わせる・空きは黒）を作る。"""
    from PIL import Image

    first_width, first_height = images[0].size
    if first_width >= first_height:
        cell_width = side // columns
        cell_height = max(1, round(cell_width * first_height / first_width))
    else:
        cell_height = side // columns
        cell_width = max(1, round(cell_height * first_width / first_height))
    canvas = Image.new("RGB", (cell_width * columns, cell_height * columns), (0, 0, 0))
    for index, image in enumerate(images[: columns * columns]):
        piece = image.convert("RGB")
        piece.thumbnail((cell_width, cell_height))
        left = (index % columns) * cell_width + (cell_width - piece.width) // 2
        top = (index // columns) * cell_height + (cell_height - piece.height) // 2
        canvas.paste(piece, (left, top))
    return canvas


def _write_grid_thumb(source: Path, output: Path, duration: float, variant: str) -> None:
    """グリッド表示用サムネイルを書き出す。動画・書庫は等間隔のコマ・ページをタイルにし、単体画像は大きめの1枚にする。"""
    from PIL import Image

    columns, side = THUMB_GRID_VARIANTS[variant]
    count = columns * columns
    suffix = source.suffix.casefold()
    try:
        if suffix in THUMB_VIDEO_SUFFIXES:
            # 例: 2x2は20/40/60/80%、3x3は10%〜90%の位置（再生時間不明なら先頭1コマ）。
            positions = (
                [duration * (index + 1) / (count + 1) for index in range(count)] if duration > 0 else [0.0]
            )
            image = _tile_images([_video_frame(source, position, side // columns) for position in positions], columns, side)
        elif suffix in THUMB_ARCHIVE_SUFFIXES:
            pages = []
            for data in archive_images(source, count):
                page = Image.open(io.BytesIO(data))
                page.draft("RGB", (side // columns, side // columns))  # JPEGは縮小して読み、メモリを抑える
                page.load()
                pages.append(page)
            image = _tile_images(pages, columns, side)
        else:
            with Image.open(source) as opened:
                opened.draft("RGB", (side, side))
                image = opened.convert("RGB")
                image.thumbnail((side, side))
        image.convert("RGB").save(output, "JPEG", quality=THUMB_GRID_QUALITY)
    except ExplorerError:
        raise
    except Exception as error:  # 壊れた画像・巨大画像などPILの例外をまとめて扱う
        raise ExplorerError(f"グリッド用サムネイルを作れません: {error}", 500) from error


def file_icon_path(name: str, is_dir: bool = False) -> Path:
    """項目の種類アイコン（拡張子別のSVG、なければ汎用）の場所を返す。フォルダーはフォルダーのアイコン。"""
    directory = UI_DIRECTORY / FILE_ICON_DIR_NAME
    if is_dir:
        return directory / "folder.svg"
    extension = Path(name).suffix.casefold().lstrip(".")
    candidate = directory / f"{extension}.svg"
    if extension and FILE_ICON_NAME_PATTERN.fullmatch(candidate.name) and candidate.is_file():
        return candidate
    return directory / "blank.svg"


def _render_icon(icon: Path, width: int, height: int):
    """SVGアイコンをマスの大きさ（の一定割合）に収めたPIL画像（透過あり）で描く。"""
    import cairosvg
    from PIL import Image

    side = max(1, round(min(width, height) * THUMB_FOLDER_ICON_SCALE))
    png = cairosvg.svg2png(url=str(icon), output_height=side)
    image = Image.open(io.BytesIO(png))
    image.load()
    if image.width > width:  # 横長のアイコンは幅に合わせて縮める
        image.thumbnail((width, height))
    return image.convert("RGBA")


def _icon_shadow(icon):
    """アイコンの形をぼかした黒い影（周りにぼかし半径の2倍の余白付き）を返す。"""
    from PIL import Image, ImageFilter

    margin = THUMB_FOLDER_SHADOW_BLUR * 2
    alpha = Image.new("L", (icon.width + margin * 2, icon.height + margin * 2), 0)
    alpha.paste(icon.getchannel("A").point(lambda value: round(value * THUMB_FOLDER_SHADOW_OPACITY)), (margin, margin))
    shadow = Image.new("RGBA", alpha.size, (0, 0, 0, 0))
    shadow.putalpha(alpha.filter(ImageFilter.GaussianBlur(THUMB_FOLDER_SHADOW_BLUR)))
    return shadow


def _folder_background(width: int, height: int):
    """背景のフォルダー（タブ付きの奥の面＋手前の面、外側は透過）を描いたPIL画像と、手前の面の上端を返す。"""
    from PIL import Image, ImageDraw

    scale = THUMB_FOLDER_SUPERSAMPLE
    big_width, big_height = width * scale, height * scale
    radius = round(min(big_width, big_height) * THUMB_FOLDER_RADIUS)
    image = Image.new("RGBA", (big_width, big_height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    front_top = round(big_height * THUMB_FOLDER_FRONT_TOP)
    # タブ（左上）と奥の面。
    draw.rounded_rectangle((0, 0, round(big_width * THUMB_FOLDER_TAB_WIDTH), front_top), radius, THUMB_FOLDER_BACK_COLOR)
    draw.rounded_rectangle((0, round(big_height * THUMB_FOLDER_BACK_TOP), big_width - 1, big_height - 1), radius,
                           THUMB_FOLDER_BACK_COLOR)
    # 手前の面（中身を並べる面）。
    draw.rounded_rectangle((0, front_top, big_width - 1, big_height - 1), radius, THUMB_FOLDER_FRONT_COLOR)
    return image.resize((width, height), Image.LANCZOS), front_top // scale


def ensure_folder_thumb(
    roots: list[Path], virtual_path: str, connection: sqlite3.Connection | None, variant: str
) -> Path:
    """フォルダーのグリッド用サムネイル（フォルダー型の背景の上に中身の先頭4・9件を並べた1枚）を返す。

    中身はフォルダーを先にした名前順。画像・動画・書庫は通常のサムネイルをマスいっぱいに切り抜き、
    それ以外とフォルダーは種類アイコン。どちらも地色を敷かず、隙間からフォルダーが見える。
    フォルダーの外側を透過させるため、親の.thumbに「フォルダー名.grid2.png」などのPNGで保存し、
    フォルダーの更新日時が新しくなったら作り直す。空のフォルダーは作れない扱い（画面では大きいフォルダーアイコン＋名前）。
    """
    from PIL import Image, ImageOps

    entry, _, is_root = resolve_entry(roots, virtual_path)
    if is_root:
        raise ExplorerError("共有フォルダーのサムネイルは作りません", 404)
    if connection is None:
        raise ExplorerError("台帳を開けないためフォルダーの中身が分かりません", 500)
    source = resolve_target(roots, virtual_path)
    thumb = thumb_path(entry, variant, "png")
    source_stat = source.stat()
    # 中身のサムネイルが後からできた・作り直されたとき（中の.thumbが新しい）も作り直す。
    try:
        inner_stat = (source / THUMB_DIR_NAME).stat()
    except OSError:
        inner_stat = None
    newest = source_stat if inner_stat is None or inner_stat.st_mtime_ns <= source_stat.st_mtime_ns else inner_stat
    if _thumb_is_fresh(thumb, newest):
        return thumb
    columns, width = THUMB_GRID_VARIANTS[variant]
    count = columns * columns
    listing = list_directory(roots, connection, virtual_path)["entries"]
    children = sorted(listing, key=lambda item: (not item["is_dir"], natural_key(item["name"])))[:count]
    if not children:
        raise ExplorerError("空のフォルダーです", 404)
    height = round(width * THUMB_FOLDER_RATIO)
    canvas, front_top = _folder_background(width, height)
    # 手前の面の内側に、同じ幅の余白と隙間でマスを並べる。
    gap = max(4, width // 64)
    cell_width = (width - gap * (columns + 1)) // columns
    cell_height = (height - front_top - gap * (columns + 1)) // columns
    for index, child in enumerate(children):
        left = gap + (index % columns) * (cell_width + gap)
        top = front_top + gap + (index // columns) * (cell_height + gap)
        picture = None
        suffix = Path(child["name"]).suffix.casefold()
        if not child["is_dir"] and suffix in THUMB_VIDEO_SUFFIXES | THUMB_IMAGE_SUFFIXES | THUMB_ARCHIVE_SUFFIXES:
            try:
                # 子の通常サムネイルは子ごとに作る（セマフォは子の作成の中で取る）。
                with Image.open(ensure_thumb(roots, child["path"], connection)) as opened:
                    # マスいっぱいに中央で切り抜く（黒い余白を出さない）。
                    picture = ImageOps.fit(opened.convert("RGB"), (cell_width, cell_height), Image.LANCZOS)
            except (ExplorerError, OSError, ValueError):
                picture = None  # 作れないものは種類アイコンで代わりに出す
        if picture is not None:
            canvas.paste(picture, (left, top))
            continue
        try:
            icon = _render_icon(file_icon_path(child["name"], child["is_dir"]), cell_width, cell_height)
        except Exception:  # SVGが描けない環境・壊れたアイコンは空きマスにする
            LOGGER.exception("種類アイコンを描けませんでした: %s", child["name"])
            continue
        # アイコンは透過のまま、薄い影を付けてフォルダーの上に直接重ねる。
        x, y = left + (cell_width - icon.width) // 2, top + (cell_height - icon.height) // 2
        canvas.alpha_composite(_icon_shadow(icon), (x - THUMB_FOLDER_SHADOW_BLUR * 2 + THUMB_FOLDER_SHADOW_OFFSET,
                                                    y - THUMB_FOLDER_SHADOW_BLUR * 2 + THUMB_FOLDER_SHADOW_OFFSET))
        canvas.alpha_composite(icon, (x, y))
    thumb.parent.mkdir(exist_ok=True)
    temporary = thumb.with_name(f"{thumb.name}.{uuid.uuid4().hex}.tmp.png")
    try:
        canvas.save(temporary, "PNG", optimize=True)
        temporary.replace(thumb)
    except OSError as error:
        raise ExplorerError(f"フォルダーのサムネイルを保存できません: {_message(error)}", 500) from error
    finally:
        temporary.unlink(missing_ok=True)
    return thumb


def natural_key(name: str) -> list[tuple]:
    """名前順の並べ替えキー（数字は数の大きさ順、英字は大文字小文字を区別しない）。"""
    return [
        (0, int(part), "") if part.isdigit() else (1, 0, part.casefold())
        for part in re.split(r"(\d+)", name) if part
    ]


def _is_image_name(name: str) -> bool:
    """書庫内の名前が画像ファイルかを判定する。"""
    return Path(name).suffix.casefold() in THUMB_IMAGE_SUFFIXES


def _bsdtar_pattern(name: str) -> str:
    """bsdtarの名前指定で記号として扱われる文字をエスケープする。"""
    return re.sub(r"([\\*?\[\]])", r"\\\1", name)


def _spread_indexes(total: int, count: int) -> list[int]:
    """total件から先頭を含めて等間隔にcount件選んだ位置を返す（足りなければ全件）。"""
    if total <= count:
        return list(range(total))
    return [index * total // count for index in range(count)]


def archive_first_image(source: Path) -> bytes:
    """ZIP・RAR・7zの中を名前順に並べた最初の画像を、ディスクへ展開せずに読み出す。"""
    return archive_images(source, 1)[0]


def archive_images(source: Path, count: int) -> list[bytes]:
    """ZIP・RAR・7zの中を名前順に並べた画像から等間隔にcount枚を、ディスクへ展開せずに読み出す。"""
    if source.suffix.casefold() == ".zip":
        with zipfile.ZipFile(source) as archive:
            members = sorted(
                (
                    info for info in archive.infolist()
                    if not info.is_dir() and _is_image_name(info.filename)
                ),
                key=lambda info: natural_key(info.filename),
            )
            if not members:
                raise ExplorerError("書庫に画像がありません", 404)
            images = []
            for index in _spread_indexes(len(members), count):
                member = members[index]
                if member.flag_bits & 0x1:
                    raise ExplorerError("パスワード付きの書庫です", 404)
                if member.file_size > THUMB_ARCHIVE_MEMBER_LIMIT:
                    raise ExplorerError("書庫内の画像が大きすぎます", 404)
                images.append(archive.read(member))
            return images
    names = [name for name in _archive_file_names(source) if _is_image_name(name)]
    if not names:
        raise ExplorerError("書庫に画像がありません", 404)
    names.sort(key=natural_key)
    images = []
    for index in _spread_indexes(len(names), count):
        extracted = subprocess.run(
            ["bsdtar", "-xOf", str(source), _bsdtar_pattern(names[index])],
            capture_output=True, env=BSDTAR_ENV, timeout=THUMB_COMMAND_TIMEOUT, check=False,
        )
        if extracted.returncode != 0 or not extracted.stdout:
            raise ExplorerError("書庫から画像を取り出せません（パスワード付きなど）", 404)
        if len(extracted.stdout) > THUMB_ARCHIVE_MEMBER_LIMIT:
            raise ExplorerError("書庫内の画像が大きすぎます", 404)
        images.append(extracted.stdout)
    return images


def ensure_thumb(
    roots: list[Path], virtual_path: str, connection: sqlite3.Connection | None = None, variant: str = ""
) -> Path:
    """サムネイルを返す。ないか元ファイルと日時が違えば作り直す（一時ファイル経由で置き換え）。

    variantにgrid2・grid3を指定するとグリッド表示用（2x2・3x3のタイルなど）を返す。
    """
    if variant and variant not in THUMB_GRID_VARIANTS:
        raise ExplorerError("サムネイルの種類が不正です")
    source = resolve_target(roots, virtual_path)
    # フォルダーはグリッド表示のときだけ、中身を並べた1枚を作る。
    if variant and source.is_dir():
        return ensure_folder_thumb(roots, virtual_path, connection, variant)
    suffix = source.suffix.casefold()
    if (
        suffix not in THUMB_VIDEO_SUFFIXES | THUMB_IMAGE_SUFFIXES | THUMB_ARCHIVE_SUFFIXES
        or not source.is_file()
    ):
        raise ExplorerError("サムネイルを作れない項目です", 404)
    entry, _, _ = resolve_entry(roots, virtual_path)
    thumb = thumb_path(entry, variant)
    source_stat = source.stat()
    if _thumb_is_fresh(thumb, source_stat):
        return thumb
    with THUMB_SEMAPHORE:
        # 待っている間に他の要求が作った場合はそれを使う。
        if _thumb_is_fresh(thumb, source_stat):
            return thumb
        duration = (
            _video_duration(connection, ledger_key(roots, virtual_path), source)
            if suffix in THUMB_VIDEO_SUFFIXES else 0.0
        )
        thumb.parent.mkdir(exist_ok=True)
        temporary = thumb.with_name(f"{thumb.name}.{uuid.uuid4().hex}.tmp.jpg")
        try:
            if variant:
                _write_grid_thumb(source, temporary, duration, variant)
            else:
                _write_thumb(source, temporary, duration)
            temporary.replace(thumb)
        except (
            OSError, ValueError, RuntimeError, NotImplementedError,
            zipfile.BadZipFile, subprocess.TimeoutExpired,
        ) as error:
            # 壊れた書庫・未対応の圧縮形式・暗号化なども含めて、サムネイルなしとして返す。
            raise ExplorerError(f"サムネイルを作れません: {_message(error)}", 500) from error
        finally:
            temporary.unlink(missing_ok=True)
    return thumb

def comic_cache_key(source: Path, source_stat: os.stat_result) -> str:
    """書庫のファイル番号（inode）・大きさ・更新日時から展開フォルダー名を決める（書庫が変われば別名になる）。

    ファイル番号を使うのでリネームしても同じ展開を使い続ける。番号が取れない環境では場所で区別する。
    """
    identity = (
        f"{source_stat.st_dev}:{source_stat.st_ino}" if source_stat.st_ino else str(source)
    )
    text = f"{identity}\0{source_stat.st_size}\0{source_stat.st_mtime_ns}"
    return hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()[:32]


def _read_comic_manifest(directory: Path) -> list[str] | None:
    """展開済みのページ一覧を読む。未展開・壊れている場合はNone。"""
    try:
        pages = json.loads((directory / COMIC_MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(pages, list) or not all(isinstance(page, str) for page in pages):
        return None
    return pages


def _zip_member_name(info: zipfile.ZipInfo) -> str:
    """ZIP内の名前を返す。UTF-8指定のない名前は日本語Windowsの文字コード（cp932）として読み直す。"""
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("cp932")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return info.filename


def _extract_comic(source: Path, output: Path) -> list[str]:
    """書庫の画像を名前の自然順に連番（0000.jpgなど）で展開し、ページ一覧を書いて返す。"""
    output.mkdir(parents=True)
    pages: list[str] = []
    if source.suffix.casefold() == ".zip":
        with zipfile.ZipFile(source) as archive:
            members = sorted(
                (
                    info for info in archive.infolist()
                    if not info.is_dir() and _is_image_name(info.filename)
                ),
                key=lambda info: natural_key(_zip_member_name(info)),
            )
            if any(info.flag_bits & 0x1 for info in members):
                raise ExplorerError("パスワード付きの書庫です", 404)
            for index, info in enumerate(members):
                page = f"{index:04d}{Path(info.filename).suffix.casefold()}"
                with archive.open(info) as reader, (output / page).open("wb") as writer:
                    shutil.copyfileobj(reader, writer, CHUNK_SIZE)
                pages.append(page)
    else:
        # bsdtarは「..」や絶対パスの名前を展開しないので、展開先の外へは書き出されない。
        raw = output / "raw"
        raw.mkdir()
        result = subprocess.run(
            ["bsdtar", "-xf", str(source), "-C", str(raw)],
            capture_output=True, env=BSDTAR_ENV, timeout=COMIC_EXTRACT_TIMEOUT, check=False,
        )
        if result.returncode != 0:
            raise ExplorerError("書庫を展開できません（パスワード付きなど）", 500)
        found: list[Path] = []
        for directory, _, names in os.walk(raw):
            for name in names:
                path = Path(directory) / name
                if _is_image_name(name) and path.is_file() and not path.is_symlink():
                    found.append(path)
        found.sort(key=lambda path: natural_key(path.relative_to(raw).as_posix()))
        for index, path in enumerate(found):
            page = f"{index:04d}{path.suffix.casefold()}"
            path.replace(output / page)
            pages.append(page)
        shutil.rmtree(raw)
    if not pages:
        raise ExplorerError("書庫に画像がありません", 404)
    (output / COMIC_MANIFEST_NAME).write_text(json.dumps(pages), encoding="utf-8")
    return pages


def _evict_comics(cache_dir: Path, keep: int) -> None:
    """展開を新しい順にkeep冊だけ残して消す。中断で残った作業中フォルダーも消す（ロック内で呼ぶ）。"""
    try:
        directories = [path for path in cache_dir.iterdir() if path.is_dir()]
    except OSError:
        LOGGER.exception("展開フォルダーを一覧できませんでした: %s", cache_dir)
        return
    for path in directories:
        if path.name.startswith("."):
            shutil.rmtree(path, ignore_errors=True)
    finished = sorted(
        (path for path in directories if not path.name.startswith(".")),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for path in finished[keep:]:
        shutil.rmtree(path, ignore_errors=True)


def ensure_comic(
    roots: list[Path], virtual_path: str, cache_dir: Path = DEFAULT_COMIC_CACHE_PATH,
    keep: int = COMIC_CACHE_KEEP,
) -> tuple[Path, list[str]]:
    """書庫を一時フォルダーへ全展開して（展開済みならそのまま）展開先とページ一覧を返す。"""
    source = resolve_target(roots, virtual_path)
    if source.suffix.casefold() not in COMIC_ARCHIVE_SUFFIXES or not source.is_file():
        raise ExplorerError("コミックとして開けない項目です", 404)
    if THUMB_SPLIT_RAR_PATTERN.search(source.name):
        raise ExplorerError("分割RARは開けません", 404)
    directory = cache_dir / comic_cache_key(source, source.stat())
    pages = _read_comic_manifest(directory)
    if pages is None:
        with COMIC_LOCK:
            # 待っている間に他の要求が展開した場合はそれを使う。
            pages = _read_comic_manifest(directory)
            if pages is None:
                temporary = cache_dir / f".{directory.name}.{uuid.uuid4().hex}.tmp"
                try:
                    pages = _extract_comic(source, temporary)
                    if directory.exists():
                        shutil.rmtree(directory)  # 一覧のない壊れた展開は作り直す
                    temporary.rename(directory)
                except (
                    OSError, RuntimeError, NotImplementedError,
                    zipfile.BadZipFile, subprocess.TimeoutExpired,
                ) as error:
                    raise ExplorerError(f"書庫を展開できません: {_message(error)}", 500) from error
                finally:
                    shutil.rmtree(temporary, ignore_errors=True)
                _evict_comics(cache_dir, keep)
    try:
        os.utime(directory)  # 最近読んだ順に残すため、開くたびに日時を更新する
    except OSError:
        pass
    return directory, pages


def comic_screen_page(
    page_path: Path, max_side: int = COMIC_SCREEN_MAX_SIDE, dir_name: str = COMIC_SCREEN_DIR_NAME
) -> Path:
    """ページ画像の縮小版（表示用は長辺COMIC_SCREEN_MAX_SIDE、ページ選択用は指定の長辺のJPEG）を返す。
    初回だけ作って展開フォルダーのdir_nameに保存する。

    元が十分小さい・GIF・縮小に失敗した場合は元の画像を返す。
    """
    output = page_path.parent / dir_name / f"{page_path.stem}.jpg"
    if output.is_file():
        return output
    if page_path.suffix.casefold() == ".gif":
        return page_path
    from PIL import Image

    with COMIC_SCREEN_SEMAPHORE:
        # 待っている間に他の要求が作った場合はそれを使う。
        if output.is_file():
            return output
        temporary = output.with_name(f".{output.stem}.{uuid.uuid4().hex}.tmp.jpg")
        try:
            with Image.open(page_path) as image:
                if max(image.size) <= max_side:
                    return page_path
                # JPEGは縮小しながら読み込み、全画素の展開を省いて速くする。
                image.draft("RGB", (max_side, max_side))
                image.thumbnail((max_side, max_side))
                output.parent.mkdir(exist_ok=True)
                image.convert("RGB").save(temporary, "JPEG", quality=COMIC_SCREEN_QUALITY)
            temporary.replace(output)
        except Exception:  # 壊れた画像・展開が消えた等は元の画像で表示する
            LOGGER.exception("表示用の縮小画像を作れませんでした: %s", page_path)
            return page_path
        finally:
            temporary.unlink(missing_ok=True)
    return output


def list_sibling_images(
    roots: list[Path], connection: sqlite3.Connection, virtual_path: str, starred: dict[str, int] | None = None
) -> list[dict]:
    """画像と同じフォルダー直下の画像（フォルダー・画像以外は除く）を、書庫のページと同じ名前の自然順で返す。"""
    parent, separator, _ = virtual_path.rpartition("/")
    if not separator or not parent:
        raise ExplorerError("画像のパスが不正です")
    if Path(virtual_path).suffix.casefold() not in THUMB_IMAGE_SUFFIXES:
        raise ExplorerError("画像ではありません")
    entries = list_directory(roots, connection, parent, starred)["entries"]
    images = [
        entry for entry in entries
        if not entry["is_dir"] and Path(entry["name"]).suffix.casefold() in THUMB_IMAGE_SUFFIXES
    ]
    return sorted(images, key=lambda entry: natural_key(entry["name"]))


def _prune_image_screens(cache_dir: Path, keep: int = IMAGE_SCREEN_CACHE_KEEP) -> None:
    """画像の縮小版を新しい順にkeep枚だけ残して消す（作業中の一時ファイルも古ければ消える）。"""
    try:
        files = sorted(
            (item for item in cache_dir.iterdir() if item.is_file()), key=lambda item: item.stat().st_mtime, reverse=True
        )
    except OSError:
        LOGGER.exception("画像の縮小版を一覧できませんでした: %s", cache_dir)
        return
    for item in files[keep:]:
        item.unlink(missing_ok=True)


def image_screen(roots: list[Path], virtual_path: str, size: str, cache_dir: Path) -> Path:
    """フォルダー内の画像の縮小版（表示用は長辺COMIC_SCREEN_MAX_SIDE、ページ選択用はCOMIC_THUMB_MAX_SIDE）を返す。

    ローカルの一時フォルダーに「パス・更新日時・大きさ」で名前を付けて保存し、NASには作らない。
    元が十分小さい・GIF・縮小に失敗した場合は元の画像を返す。
    """
    source = resolve_target(roots, virtual_path)
    if not source.is_file() or source.suffix.casefold() not in THUMB_IMAGE_SUFFIXES:
        raise ExplorerError("画像ではありません")
    if source.suffix.casefold() == ".gif":
        return source
    max_side = COMIC_SCREEN_MAX_SIDE if size == "screen" else COMIC_THUMB_MAX_SIDE
    digest = hashlib.sha1(f"{source}|{source.stat().st_mtime_ns}|{max_side}".encode("utf-8")).hexdigest()
    output = cache_dir / f"{digest}.jpg"
    if output.is_file():
        return output
    from PIL import Image

    with COMIC_SCREEN_SEMAPHORE:
        # 待っている間に他の要求が作った場合はそれを使う。
        if output.is_file():
            return output
        temporary = cache_dir / f".{digest}.{uuid.uuid4().hex}.tmp.jpg"
        try:
            with Image.open(source) as image:
                if max(image.size) <= max_side:
                    return source
                # JPEGは縮小しながら読み込み、全画素の展開を省いて速くする。
                image.draft("RGB", (max_side, max_side))
                image.thumbnail((max_side, max_side))
                cache_dir.mkdir(parents=True, exist_ok=True)
                image.convert("RGB").save(temporary, "JPEG", quality=COMIC_SCREEN_QUALITY)
            temporary.replace(output)
        except Exception:  # 壊れた画像などは元の画像で表示する
            LOGGER.exception("画像の縮小版を作れませんでした: %s", source)
            return source
        finally:
            temporary.unlink(missing_ok=True)
        _prune_image_screens(cache_dir)
    return output


def comic_page_by_key(cache_dir: Path, key: str, page: int) -> Path | None:
    """展開フォルダーのキーで指定ページの画像を返す（NASに触らない）。展開が消えていればNone。"""
    if not COMIC_KEY_PATTERN.fullmatch(key):
        raise ExplorerError("展開のキーが不正です")
    directory = cache_dir / key
    pages = _read_comic_manifest(directory)
    if pages is None:
        return None
    if not 0 <= page < len(pages):
        raise ExplorerError("ページがありません", 404)
    name = pages[page]
    # 一覧はこのサーバーが書くが、念のため連番の画像名以外は返さない。
    if not COMIC_PAGE_NAME_PATTERN.fullmatch(name) or not _is_image_name(name):
        raise ExplorerError("ページの名前が不正です", 500)
    return directory / name


def comic_page(
    roots: list[Path], virtual_path: str, page: int, cache_dir: Path = DEFAULT_COMIC_CACHE_PATH
) -> Path:
    """書庫の指定ページ（0始まり）の展開済み画像を返す。"""
    directory, pages = ensure_comic(roots, virtual_path, cache_dir)
    if not 0 <= page < len(pages):
        raise ExplorerError("ページがありません", 404)
    return directory / pages[page]


def _remove_thumb(entry: Path) -> None:
    """ファイルの全種類のサムネイルを消す（失敗しても操作自体は成功扱い）。"""
    try:
        for thumb in thumb_paths(entry):
            thumb.unlink(missing_ok=True)
    except OSError:
        LOGGER.exception("サムネイルを削除できませんでした: %s", entry)


def _rename_thumb(entry: Path, target: Path) -> None:
    """ファイルのリネームに合わせてサムネイルも改名する（失敗しても操作自体は成功扱い）。"""
    try:
        for old_thumb, new_thumb in zip(thumb_paths(entry), thumb_paths(target)):
            if old_thumb.is_file():
                old_thumb.replace(new_thumb)
            else:
                # 新しい名前に別の項目の古いサムネイルが残っていれば消して取り違えを防ぐ。
                new_thumb.unlink(missing_ok=True)
    except OSError:
        LOGGER.exception("サムネイルを改名できませんでした: %s", entry)


def _remove(path: Path) -> None:
    """ファイル・リンク・フォルダー（中身ごと）を削除する。"""
    if path.is_symlink() or not path.is_dir():
        path.unlink()
    else:
        shutil.rmtree(path)


def rag_follow(rag_state_path: Path | None, update) -> None:
    """操作をファイルマネージャーRAGの登録状態へ反映する（未指定なら何もしない）。

    失敗しても操作自体は成功のままにする。登録状態は次のRAG登録で台帳との差分から直る。
    """
    if rag_state_path is None:
        return
    try:
        connection = rag_state.connect(rag_state_path)
        try:
            update(connection)
            connection.commit()
        finally:
            connection.close()
    except (OSError, sqlite3.Error):
        LOGGER.exception("RAGの登録状態を更新できませんでした")


def delete_entries(
    roots: list[Path],
    connection: sqlite3.Connection,
    virtual_paths: list[str],
    stars_path: Path | None = None,
    rag_state_path: Path | None = None,
    *,
    remove_entry=None,
) -> list[dict]:
    """指定項目を完全に削除して台帳と★（とRAGの登録状態）からも消し、1件ごとの結果を返す。"""
    results = []
    for virtual_path in virtual_paths:
        try:
            entry, _, is_root = resolve_entry(roots, virtual_path)
            if is_root:
                raise ExplorerError("共有フォルダー自体は削除できません", 403)
            key = ledger_key(roots, virtual_path)
            try:
                # 実体が既にない場合は、台帳に残った行だけを消す。
                if remove_entry is not None or entry.exists() or entry.is_symlink():
                    if remove_entry is None:
                        _remove(entry)
                    else:
                        remove_entry(entry, virtual_path)
                    # 中の.thumbはフォルダーごと消える。親の.thumbにある自分のサムネイル（フォルダーはグリッド用）を消す。
                    _remove_thumb(entry)
            except OSError:
                # 途中まで消えた場合も、消えた分は台帳と★から外して実ファイルと一致させる。
                ledger_sync_removed(connection, key, entry)
                connection.commit()
                rag_follow(rag_state_path, lambda rag: rag_state.sync_removed(rag, key, entry))
                if stars_path is not None:
                    try:
                        stars_remove_under(
                            stars_path, key,
                            lambda path: not os.path.lexists(str(entry) + path[len(key):]),
                        )
                    except (OSError, RuntimeError):
                        LOGGER.exception("途中まで削除した項目の★を更新できませんでした: %s", key)
                raise
            ledger_delete(connection, key)
            connection.commit()
            rag_follow(rag_state_path, lambda rag: rag_state.delete_under(rag, key))
            if stars_path is not None:
                try:
                    stars_remove_under(stars_path, key)
                except (OSError, RuntimeError) as error:
                    raise ExplorerError(f"削除しましたが、★を更新できませんでした: {error}", 500) from error
            results.append({"path": virtual_path, "ok": True})
        except (ExplorerError, OSError, RuntimeError, sqlite3.Error) as error:
            connection.rollback()
            results.append({"path": virtual_path, "ok": False, "error": _message(error)})
    return results


def available_name(directory: Path, name: str) -> str:
    """同名がある場合に「名前 (2)」形式の空き名を返す。"""
    if not (directory / name).exists() and not (directory / name).is_symlink():
        return name
    candidate_path = Path(name)
    # フォルダー名や拡張子なしはそのまま、ファイルは拡張子の前に番号を付ける。
    if (directory / name).is_dir() or not candidate_path.suffix:
        stem, suffix = name, ""
    else:
        stem, suffix = candidate_path.stem, candidate_path.suffix
    number = 2
    while True:
        candidate = f"{stem} ({number}){suffix}"
        if not (directory / candidate).exists() and not (directory / candidate).is_symlink():
            return candidate
        number += 1


def paste_entries(
    roots: list[Path], connection: sqlite3.Connection, sources: list[str], destination: str,
    rag_state_path: Path | None = None,
) -> list[dict]:
    """コピー元を宛先フォルダーへ複製して台帳（とRAGの登録状態）へ追加し、1件ごとの結果を返す。"""
    if not destination:
        raise ExplorerError("ルートにはコピーできません", 403)
    destination_dir = resolve_target(roots, destination)
    if not destination_dir.is_dir():
        raise ExplorerError("宛先フォルダーが見つかりません", 404)
    results = []
    for virtual_path in sources:
        try:
            source, _, _ = resolve_entry(roots, virtual_path)
            if not source.exists() and not source.is_symlink():
                raise ExplorerError("コピー元が見つかりません", 404)
            if source.is_dir() and not source.is_symlink():
                source_real = source.resolve()
                if _is_within(destination_dir, source_real):
                    raise ExplorerError("フォルダーを自分自身の中へはコピーできません")
            name = available_name(destination_dir, source.name)
            target = destination_dir / name
            source_key = ledger_key(roots, virtual_path)
            target_key = ledger_key(roots, f"{destination}/{name}")
            try:
                if source.is_dir() and not source.is_symlink():
                    shutil.copytree(source, target, symlinks=True)
                else:
                    shutil.copy2(source, target, follow_symlinks=False)
            except (OSError, shutil.Error):
                # 途中まで複製された場合も、できた分は台帳へ登録して実ファイルと一致させる。
                if target.exists() or target.is_symlink():
                    ledger_add_copy(connection, source_key, target, target_key)
                    connection.commit()
                    rag_follow(rag_state_path, lambda rag: rag_state.copy_prefix(rag, source_key, target_key, connection))
                raise
            ledger_add_copy(connection, source_key, target, target_key)
            connection.commit()
            rag_follow(rag_state_path, lambda rag: rag_state.copy_prefix(rag, source_key, target_key, connection))
            # 複製先の名前に別の項目の古いサムネイルが残っていれば消して取り違えを防ぐ（フォルダーも同様）。
            _remove_thumb(target)
            results.append({"path": virtual_path, "ok": True, "name": name})
        except (ExplorerError, OSError, shutil.Error, sqlite3.Error) as error:
            connection.rollback()
            results.append({"path": virtual_path, "ok": False, "error": _message(error)})
    return results


def _move_thumb(entry: Path, target: Path) -> None:
    """ファイルの移動に合わせてサムネイルも移動先の.thumbへ移す（失敗しても操作自体は成功扱い）。"""
    try:
        for old_thumb, new_thumb in zip(thumb_paths(entry), thumb_paths(target)):
            if old_thumb.is_file():
                new_thumb.parent.mkdir(exist_ok=True)
                shutil.move(str(old_thumb), str(new_thumb))
            else:
                # 移動先の名前に別ファイルの古いサムネイルが残っていれば消して取り違えを防ぐ。
                new_thumb.unlink(missing_ok=True)
    except OSError:
        LOGGER.exception("サムネイルを移動できませんでした: %s", entry)


def _copy_file_lenient(src: str, dst: str, *, follow_symlinks: bool = True) -> str:
    """ファイルの中身をコピーし、日時・属性は付けられれば付ける（共有フォルダーでは付けられずEPERMになるため無視）。"""
    shutil.copyfile(src, dst, follow_symlinks=follow_symlinks)
    try:
        shutil.copystat(src, dst, follow_symlinks=follow_symlinks)
    except OSError:
        pass
    return dst


def _copy_tree_lenient(src: str, dst: str) -> None:
    """フォルダーを丸ごとコピーする。日時・属性の失敗は無視し、中身のコピー失敗だけを例外にする。"""
    os.mkdir(dst)
    with os.scandir(src) as entries:
        for entry in entries:
            target = os.path.join(dst, entry.name)
            if entry.is_symlink():
                os.symlink(os.readlink(entry.path), target)
            elif entry.is_dir():
                _copy_tree_lenient(entry.path, target)
            else:
                _copy_file_lenient(entry.path, target)
    try:
        shutil.copystat(src, dst)
    except OSError:
        pass


def _same_device(source: Path, destination_dir: Path) -> bool:
    """移動元の親フォルダーと宛先の実パスが同じドライブ（同じマウント）にあるか。"""
    return os.stat(source.parent).st_dev == os.stat(destination_dir).st_dev


def _move_path(source: Path, target: Path) -> None:
    """先に実パスのドライブを確かめ、同じなら名前の付け替え、違う（共有をまたぐ）ならコピーしてから元を削除する。

    同じドライブで付け替えに失敗した場合はコピーへ切り替えず、そのまま例外にする。
    shutil.moveは日時・属性のコピー失敗（共有フォルダーのEPERM）でも止まり、元を残したまま複製ができてしまうため自前で行う。
    """
    if _same_device(source, target.parent):
        os.rename(source, target)
        return
    if source.is_symlink() or not source.is_dir():
        _copy_file_lenient(str(source), str(target), follow_symlinks=False)
        os.unlink(source)
    else:
        _copy_tree_lenient(str(source), str(target))
        shutil.rmtree(source)


def move_entries(
    roots: list[Path],
    connection: sqlite3.Connection,
    sources: list[str],
    destination: str,
    stars_path: Path | None = None,
    rag_state_path: Path | None = None,
) -> list[dict]:
    """項目を宛先フォルダーへ移動して台帳・★・サムネイル（とRAGの登録状態）も引き継ぎ、1件ごとの結果を返す。

    同じ共有内は名前の付け替え、共有をまたぐ場合はコピーしてから元を削除する（shutil.move）。
    """
    if not destination:
        raise ExplorerError("ルートには移動できません", 403)
    destination_dir = resolve_target(roots, destination)
    if not destination_dir.is_dir():
        raise ExplorerError("宛先フォルダーが見つかりません", 404)
    results = []
    for virtual_path in sources:
        try:
            source, _, is_root = resolve_entry(roots, virtual_path)
            if is_root:
                raise ExplorerError("共有フォルダー自体は移動できません", 403)
            if not source.exists() and not source.is_symlink():
                raise ExplorerError("移動元が見つかりません", 404)
            if source.parent.resolve() == destination_dir:
                raise ExplorerError("宛先と同じフォルダーにあります")
            is_file = source.is_symlink() or not source.is_dir()
            if not is_file and _is_within(destination_dir, source.resolve()):
                raise ExplorerError("フォルダーを自分自身の中へは移動できません")
            name = available_name(destination_dir, source.name)
            target = destination_dir / name
            new_virtual = f"{destination}/{name}"
            source_key = ledger_key(roots, virtual_path)
            target_key = ledger_key(roots, new_virtual)
            try:
                _move_path(source, target)
            except (OSError, shutil.Error):
                # 途中で失敗した場合も、できた分・消えた分を台帳へ反映して実ファイルと一致させる。
                if target.exists() or target.is_symlink():
                    ledger_add_copy(connection, source_key, target, target_key)
                ledger_sync_removed(connection, source_key, source)
                connection.commit()

                def follow_partial(rag, source_key=source_key, target_key=target_key, source=source):
                    """できた分は複製として、消えた分は外して登録状態を実ファイルに合わせる。"""
                    rag_state.copy_prefix(rag, source_key, target_key, connection)
                    rag_state.sync_removed(rag, source_key, source)

                rag_follow(rag_state_path, follow_partial)
                raise
            ledger_rename(connection, source_key, target_key)
            connection.commit()
            rag_follow(rag_state_path, lambda rag: rag_state.rename_prefix(rag, source_key, target_key))
            # 親の.thumbにある自分のサムネイル（フォルダーはグリッド用）も移す。
            _move_thumb(source, target)
            if stars_path is not None:
                try:
                    stars_rename(stars_path, source_key, target_key)
                except (OSError, RuntimeError) as error:
                    raise ExplorerError(f"移動しましたが、★を更新できませんでした: {error}", 500) from error
            results.append({"path": virtual_path, "ok": True, "name": name, "new_path": new_virtual})
        except (ExplorerError, OSError, shutil.Error, sqlite3.Error) as error:
            connection.rollback()
            results.append({"path": virtual_path, "ok": False, "error": _message(error)})
    return results


def _check_new_name(name: str) -> str:
    """作成・変更する名前を検証する（前後の空白は除く）。"""
    name = name.strip()
    if name in {"", ".", "..", THUMB_DIR_NAME} or "/" in name or "\\" in name or "\0" in name:
        raise ExplorerError("使用できない名前です")
    return name


def _resolve_folder(roots: list[Path], virtual_path: str) -> Path:
    """仮想パスのフォルダー（共有フォルダー自体も可）を実パスで返す。フォルダーでなければエラー。"""
    entry, root_real, _ = resolve_entry(roots, virtual_path)
    folder = entry.resolve()
    if not _is_within(folder, root_real) or not folder.is_dir():
        raise ExplorerError("フォルダーが見つかりません", 404)
    return folder


# 状態: 削除確認を待っている検索結果。キャンセルされた結果も件数を制限して保持する。
_DUPLICATE_PREVIEWS: dict = {}
_DUPLICATE_PREVIEW_LOCK = threading.Lock()
# 定数: 同時に保持する削除プレビューの上限。
_DUPLICATE_PREVIEW_LIMIT = 8
# 定数: 同一ファイルの比較と削除から除外するmacOSの管理ファイル名（小文字）。
_DS_STORE_NAME = ".ds_store"
# 定数: 同一ファイルのSHA-256を計算する際の読み込み単位。
_DUPLICATE_HASH_BLOCK_SIZE = 1024 * 1024
# 定数: 発行済みでも開始されていない検索IDの有効秒数。
_COMPARISON_RESERVATION_SECONDS = 90


class _ComparisonCancelled(Exception):
    """検索や削除が中止された。削除では中止までに確定した結果も返す。"""

    def __init__(self, results: list[dict] | None = None) -> None:
        """中止までに確定した削除結果を保持する。"""
        super().__init__()
        self.results = results


@dataclass(slots=True)
class _ComparisonTicket:
    """検索ごとの中止状態。開始した検索の有効期限はNone。"""

    cancelled: threading.Event
    reserved_until: float | None
    progress: tuple[str, int, int] | None = None

    def report_progress(self, stage: str, done: int, total: int) -> None:
        """画面に返す進捗をひとまとまりで更新する。"""
        self.progress = (stage, done, total)


# 状態: タブごとの検索IDを保持し、中止要求を該当する検索だけへ伝える。
_COMPARISON_TICKETS: dict[str, _ComparisonTicket] = {}
_COMPARISON_LOCK = threading.Lock()


def _new_comparison() -> str:
    """検索より先にIDを払い出し、検索開始前に届く中止要求も受け付ける。"""
    ticket_id = uuid.uuid4().hex
    now = time.monotonic()
    with _COMPARISON_LOCK:
        expired = [key for key, ticket in _COMPARISON_TICKETS.items()
                   if ticket.reserved_until is not None and ticket.reserved_until <= now]
        for key in expired:
            del _COMPARISON_TICKETS[key]
        _COMPARISON_TICKETS[ticket_id] = _ComparisonTicket(threading.Event(), now + _COMPARISON_RESERVATION_SECONDS)
    return ticket_id


def _cancel_comparison(ticket_id: str) -> bool:
    """指定の検索に中止を通知する。すでに終わっていればFalseを返す。"""
    with _COMPARISON_LOCK:
        ticket = _COMPARISON_TICKETS.get(ticket_id)
        if ticket is None:
            return False
        ticket.cancelled.set()
        return True


def _ignore_comparison_cancellation() -> None:
    """中止操作のない既存の呼び出しでは、そのまま処理を続ける。"""


def _ignore_comparison_progress(stage: str, done: int, total: int) -> None:
    """進捗表示を使わない呼び出しでは更新を受け流す。"""


def _comparison_reporter(ticket_id: str | None) -> Callable[[str, int, int], None]:
    """処理中のIDに対応する進捗の更新先を返す。"""
    with _COMPARISON_LOCK:
        ticket = _COMPARISON_TICKETS.get(ticket_id)
    return ticket.report_progress if ticket is not None else _ignore_comparison_progress


def _comparison_progress(ticket_id: str) -> dict | None:
    """画面の問い合わせに、指定IDの最新の進捗を返す。"""
    with _COMPARISON_LOCK:
        ticket = _COMPARISON_TICKETS.get(ticket_id)
        progress = ticket.progress if ticket is not None else None
    if progress is None:
        return None
    stage, done, total = progress
    return {"stage": stage, "done": done, "total": total}


@contextmanager
def _comparison_checkpoint(ticket_id, *, check_after: bool = True):
    """検索を開始し、中止を検知する関数を渡す。終了後はIDを破棄する。"""
    if ticket_id is None:
        yield _ignore_comparison_cancellation
        return
    if not isinstance(ticket_id, str):
        raise ExplorerError("検索IDが不正です")
    with _COMPARISON_LOCK:
        ticket = _COMPARISON_TICKETS.get(ticket_id)
        if ticket is None or ticket.reserved_until is None or ticket.reserved_until <= time.monotonic():
            raise ExplorerError("検索IDが無効です。検索をやり直してください", 409)
        ticket.reserved_until = None

    def check_cancelled() -> None:
        """中止要求を受け取っていれば、比較を打ち切る。"""
        if ticket.cancelled.is_set():
            raise _ComparisonCancelled()

    try:
        check_cancelled()
        yield check_cancelled
        if check_after:
            check_cancelled()
    finally:
        with _COMPARISON_LOCK:
            del _COMPARISON_TICKETS[ticket_id]


@dataclass(frozen=True, slots=True)
class _DuplicateFile:
    """削除前に照合する仮想パス、実パス、検索時のファイル情報。"""

    virtual_path: str
    path: Path
    info: os.stat_result


def _duplicate_file_signature(info: os.stat_result) -> tuple[int, ...]:
    """読み込みや削除の前後で、ファイルの差し替えや更新を判定する。"""
    return (info.st_mode, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _check_duplicate_file(path: Path, expected: os.stat_result, *, check_ctime: bool = True) -> None:
    """検索時と状態が異なるファイルは削除させない。"""
    try:
        actual = _duplicate_file_signature(path.lstat())
    except FileNotFoundError as error:
        raise ExplorerError(f"ファイルが見つかりません: {path.name}。再検索してください", 409) from error
    signature = _duplicate_file_signature(expected)
    if (actual if check_ctime else actual[:-1]) != (signature if check_ctime else signature[:-1]):
        raise ExplorerError(f"ファイルが変更されました: {path.name}。再検索してください", 409)


def _open_duplicate_file(path: Path, expected: os.stat_result):
    """検索した通常ファイルを開く。別のファイルに差し替わっていた場合は読まない。"""
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    stream = os.fdopen(os.open(path, flags), "rb")
    try:
        # Windowsではfstatとlstatのctimeが異なることがあるため、ctimeは同じ取得方法で比較する。
        if _duplicate_file_signature(os.fstat(stream.fileno()))[:-1] != _duplicate_file_signature(expected)[:-1]:
            raise ExplorerError(f"ファイルが変更されました: {path.name}。再検索してください", 409)
        _check_duplicate_file(path, expected)
    except (ExplorerError, OSError):
        stream.close()
        raise
    return stream


def _duplicate_file_digest(file: _DuplicateFile, check_cancelled: Callable[[], None]) -> bytes:
    """チャンクの間で中止要求を確認しながらSHA-256を計算する。"""
    digest = hashlib.sha256()
    with _open_duplicate_file(file.path, file.info) as stream:
        while True:
            check_cancelled()
            block = stream.read(_DUPLICATE_HASH_BLOCK_SIZE)
            if not block:
                return digest.digest()
            digest.update(block)


def _same_duplicate_bytes(left: _DuplicateFile, right: _DuplicateFile, check_cancelled: Callable[[], None]) -> bool:
    """SHA-256が一致した2ファイルを一定量ずつ読んで完全一致を確認する。"""
    with _open_duplicate_file(left.path, left.info) as a, _open_duplicate_file(right.path, right.info) as b:
        while True:
            check_cancelled()
            block = a.read(CHUNK_SIZE)
            if block != b.read(CHUNK_SIZE):
                return False
            if not block:
                return True


def _duplicate_ledger_paths(
    roots: list[Path], connection: sqlite3.Connection, scopes: list[str], *, folders_only: bool,
    check_cancelled: Callable[[], None],
):
    """台帳から範囲内の仮想パスと記録済みサイズを取り、重複する範囲をまとめる。"""
    covered: set[Path] = set()
    seen: set[str] = set()
    for scope in sorted(set(scopes), key=lambda item: (item.count("/"), item)):
        check_cancelled()
        parts = split_virtual_path(scope)
        root = Path(roots[_virtual_root_index(roots, parts)])
        scope_path = root.joinpath(*parts[1:])
        if not _is_within(scope_path, root):
            raise ExplorerError("共有フォルダーの外は検索できません", 403)
        if THUMB_DIR_NAME in parts[1:]:
            continue
        if scope_path in covered or covered.intersection(scope_path.parents):
            continue
        if folders_only or len(parts) == 1:
            _resolve_folder(roots, scope)
        covered.add(scope_path)
        key = str(scope_path)
        rows = connection.execute(
            f"SELECT path, size FROM files WHERE {_under_condition()}", _under_params(key),
        )
        for row_path, size in rows:
            check_cancelled()
            if row_path in seen:
                continue
            virtual_path = scope + row_path[len(key):].replace(os.sep, "/")
            parts = virtual_path.split("/")
            if "\\" in virtual_path or THUMB_DIR_NAME in parts[1:] or parts[-1].casefold() == _DS_STORE_NAME:
                continue
            seen.add(row_path)
            yield virtual_path, size


def _duplicate_candidate_files(
    roots: list[Path], paths_by_size: dict[int, list[str]], check_cancelled: Callable[[], None],
    report_progress: Callable[[str, int, int], None], total: int,
):
    """台帳上で同じサイズの候補だけ、通常ファイルか・実サイズはいくつかを確認する。"""
    seen: set[Path] = set()
    checked = 0
    for paths in paths_by_size.values():
        if len(paths) < 2:
            continue
        for virtual_path in paths:
            check_cancelled()
            try:
                path, root, _ = resolve_entry(roots, virtual_path)
                # 台帳の更新後に配下のフォルダーがリンクに変わった場合はたどらない。
                if path != root.joinpath(*split_virtual_path(virtual_path)[1:]) or path in seen:
                    continue
                info = path.lstat()
            except (FileNotFoundError, NotADirectoryError):
                continue
            except ExplorerError as error:
                if error.status != 403:
                    raise
                continue
            finally:
                checked += 1
                report_progress("sizes", checked, total)
            if stat.S_ISREG(info.st_mode):
                seen.add(path)
                yield _DuplicateFile(virtual_path, path, info)


def _check_duplicate_location(roots: list[Path], file: _DuplicateFile) -> None:
    """仮想パスが検索時と同じ実パスを指していることを確認する。"""
    if resolve_entry(roots, file.virtual_path)[0] != file.path:
        raise ExplorerError("対象ファイルの場所が変更されました。再検索してください", 409)


def _comparison_scope_paths(roots: list[Path], folder_path: str, selected_paths: list[str] | None) -> list[str]:
    """比較対象を、選択・現在のフォルダー・全共有フォルダーの順で決める。"""
    if selected_paths:
        return selected_paths
    if folder_path:
        return [folder_path]
    return [str(index) for index in range(len(roots))]


def preview_duplicate_files(
    roots: list[Path], connection: sqlite3.Connection, folder_path: str, selected_paths: list[str] | None = None,
    *, check_cancelled: Callable[[], None] = _ignore_comparison_cancellation,
    report_progress: Callable[[str, int, int], None] = _ignore_comparison_progress,
) -> dict:
    """台帳のサイズで候補を絞り、候補の実サイズと内容を比較する。"""
    report_progress("collect", 0, 0)
    scopes = _comparison_scope_paths(roots, folder_path, selected_paths)
    paths_by_size: dict[int, list[str]] = {}
    for path, size in _duplicate_ledger_paths(
        roots, connection, scopes, folders_only=not selected_paths, check_cancelled=check_cancelled,
    ):
        paths_by_size.setdefault(size, []).append(path)

    total = sum(len(paths) for paths in paths_by_size.values() if len(paths) >= 2)
    report_progress("sizes", 0, total)
    by_size: dict[int, list[_DuplicateFile]] = {}
    for file in _duplicate_candidate_files(roots, paths_by_size, check_cancelled, report_progress, total):
        by_size.setdefault(file.info.st_size, []).append(file)

    # 見つからない候補や実サイズが一意だった候補は、確認済みとして数える。
    done = total - sum(len(files) for files in by_size.values() if len(files) >= 2)
    report_progress("compare", done, total)
    groups = []
    for files in by_size.values():
        if len(files) < 2:
            continue
        by_hash = {}
        # 更新日時、ファイル名、仮想パスの順に並べ、各組の先頭を保持する。
        files.sort(key=lambda file: (file.info.st_mtime_ns, file.path.name, file.virtual_path))
        for file in files:
            check_cancelled()
            digest = _duplicate_file_digest(file, check_cancelled)
            matches = by_hash.setdefault(digest, [])
            for group in matches:
                if _same_duplicate_bytes(group[0], file, check_cancelled):
                    group.append(file)
                    break
            else:
                matches.append([file])
            done += 1
            report_progress("compare", done, total)
        groups.extend(group for matches in by_hash.values() for group in matches if len(group) > 1)

    report_progress("finish", done, total)
    for group in groups:
        for file in group:
            check_cancelled()
            _check_duplicate_location(roots, file)
            _check_duplicate_file(file.path, file.info)
    token = ""
    check_cancelled()
    if groups:
        token = uuid.uuid4().hex
        with _DUPLICATE_PREVIEW_LOCK:
            if len(_DUPLICATE_PREVIEWS) >= _DUPLICATE_PREVIEW_LIMIT:
                _DUPLICATE_PREVIEWS.pop(next(iter(_DUPLICATE_PREVIEWS)))
            _DUPLICATE_PREVIEWS[token] = groups
    prefix = f"{folder_path}/" if folder_path and not selected_paths else ""
    return {"token": token, "groups": [[file.virtual_path.removeprefix(prefix) for file in group] for group in groups]}


def _delete_duplicate_group(
    roots: list[Path], connection: sqlite3.Connection, group: list[_DuplicateFile],
    stars_path: Path | None, rag_state_path: Path | None, check_cancelled: Callable[[], None],
):
    """検索後に変化した組は処理せず、削除を確定するたびに結果を返す。"""
    keeper, *candidates = group
    targets = [file.virtual_path for file in candidates]
    try:
        for file in group:
            check_cancelled()
            if file.path.name.casefold() == _DS_STORE_NAME:
                raise ExplorerError(".DS_Storeは削除対象外です。再検索してください", 409)
            _check_duplicate_location(roots, file)
            _check_duplicate_file(file.path, file.info)
    except (ExplorerError, OSError) as error:
        for target in targets:
            check_cancelled()
            yield {"path": target, "ok": False, "error": _message(error)}
        return

    expected = {file.virtual_path: file for file in candidates}
    removed_links = set()

    def remove_duplicate(entry: Path, virtual_path: str) -> None:
        """削除直前も同じファイルか確認し、通常ファイルを1件ずつ消す。"""
        file = expected[virtual_path]
        if entry != file.path:
            raise ExplorerError("対象ファイルの場所が変更されました。再検索してください", 409)
        _check_duplicate_location(roots, keeper)
        keeper_info = keeper.info
        info = file.info
        identity = (info.st_dev, info.st_ino)
        # 自分で消したハードリンクと同じ実体では、削除に伴うctimeの更新を許容する。
        _check_duplicate_file(keeper.path, keeper_info, check_ctime=(keeper_info.st_dev, keeper_info.st_ino) not in removed_links)
        _check_duplicate_file(entry, info, check_ctime=identity not in removed_links)
        check_cancelled()
        entry.unlink()
        if info.st_nlink > 1:
            removed_links.add(identity)

    for target in targets:
        check_cancelled()
        yield from delete_entries(roots, connection, [target], stars_path, rag_state_path, remove_entry=remove_duplicate)


def delete_duplicate_files(
    roots: list[Path], connection: sqlite3.Connection, token: str,
    stars_path: Path | None = None, rag_state_path: Path | None = None,
    *, check_cancelled: Callable[[], None] = _ignore_comparison_cancellation,
    report_progress: Callable[[str, int, int], None] = _ignore_comparison_progress,
) -> list[dict]:
    """確認済みの候補を削除し、中止時は確定済みの結果を呼び出し元に返す。"""
    with _DUPLICATE_PREVIEW_LOCK:
        preview = _DUPLICATE_PREVIEWS.pop(token, None)
    if preview is None:
        raise ExplorerError("削除候補を確認できません。再検索してください", 409)
    total = sum(len(group) - 1 for group in preview)
    report_progress("delete", 0, total)
    results = []
    try:
        for group in preview:
            for result in _delete_duplicate_group(roots, connection, group, stars_path, rag_state_path, check_cancelled):
                results.append(result)
                report_progress("delete", len(results), total)
    except _ComparisonCancelled as error:
        raise _ComparisonCancelled(results) from error
    return results


def create_folder(roots: list[Path], connection: sqlite3.Connection, parent_virtual: str, name: str) -> str:
    """フォルダーの中に空のフォルダーを作って台帳のフォルダー一覧（dirs）にも記録し、その仮想パスを返す。"""
    folder = _resolve_folder(roots, parent_virtual)
    name = _check_new_name(name)
    target = folder / name
    if target.exists() or target.is_symlink():
        raise ExplorerError("同じ名前の項目が既にあります", 409)
    target.mkdir()
    new_virtual = f"{parent_virtual}/{name}"
    # 一覧・サイドバーは台帳から作るので、空のフォルダーも同期を待たずに出るよう記録する。
    try:
        connection.execute(
            "INSERT OR REPLACE INTO dirs (path, mtime_ns) VALUES (?, ?)",
            (ledger_key(roots, new_virtual), target.stat().st_mtime_ns),
        )
        connection.commit()
    except sqlite3.Error as error:
        connection.rollback()
        raise ExplorerError(f"フォルダーは作りましたが、台帳を更新できませんでした: {error}", 500) from error
    return new_virtual


# 定数: WindowsのエクスプローラーとWSLのパス変換コマンド、WSLからWindowsのプログラムを動かす接続の置き場所。
WINDOWS_EXPLORER = "/mnt/c/Windows/explorer.exe"
WSLPATH = "wslpath"
WSL_INTEROP_DIR = Path("/run/WSL")


def _interop_env() -> dict:
    """Windowsのプログラムを動かす環境変数を返す。起動時の接続が消えていれば残っている接続を使う。"""
    env = dict(os.environ)
    current = env.get("WSL_INTEROP", "")
    if current and Path(current).exists():
        return env
    sockets = sorted(WSL_INTEROP_DIR.glob("*_interop"), key=lambda item: item.stat().st_mtime, reverse=True)
    if sockets:
        env["WSL_INTEROP"] = str(sockets[0])
    return env


def open_in_windows(roots: list[Path], virtual_path: str, runner=subprocess.run) -> str:
    """フォルダーをPCのWindowsエクスプローラーで開き、開いたWindowsのパスを返す。

    ファイルなら、所在フォルダーをそのファイルを選んだ状態で開く。
    """
    entry, root_real, _ = resolve_entry(roots, virtual_path)
    target = entry.resolve()
    if not _is_within(target, root_real) or not (target.is_dir() or target.is_file()):
        raise ExplorerError("項目が見つかりません", 404)
    env = _interop_env()
    try:
        converted = runner(
            [WSLPATH, "-w", str(target)], capture_output=True, text=True, timeout=10, env=env, check=False
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ExplorerError(f"Windowsのパスに変換できません: {error}", 500) from error
    windows_path = (converted.stdout or "").strip()
    if converted.returncode != 0 or not windows_path:
        raise ExplorerError(f"Windowsのパスに変換できません: {(converted.stderr or '').strip()}", 500)
    try:
        # explorer.exeは開けても終了コードが0にならないので、起動できたかだけを見る。
        # ファイルは「/select,」の後にパスを渡すと、所在フォルダーを開いてそのファイルを選ぶ。
        command = [WINDOWS_EXPLORER, windows_path] if target.is_dir() else [WINDOWS_EXPLORER, "/select,", windows_path]
        runner(command, capture_output=True, timeout=15, env=env, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        raise ExplorerError(f"Windowsのエクスプローラーを起動できません: {error}", 500) from error
    return windows_path


def rename_entry(
    roots: list[Path],
    connection: sqlite3.Connection,
    virtual_path: str,
    new_name: str,
    stars_path: Path | None = None,
    rag_state_path: Path | None = None,
) -> str:
    """項目の名前を変更して台帳と★（とRAGの登録状態）にも反映し、新しい仮想パスを返す。"""
    entry, _, is_root = resolve_entry(roots, virtual_path)
    if is_root:
        raise ExplorerError("共有フォルダー自体はリネームできません", 403)
    new_name = new_name.strip()
    if new_name in {"", ".", ".."} or "/" in new_name or "\\" in new_name or "\0" in new_name:
        raise ExplorerError("使用できない名前です")
    if not entry.exists() and not entry.is_symlink():
        raise ExplorerError("項目が見つかりません", 404)
    parent_virtual = virtual_path.rsplit("/", 1)[0]
    if new_name == entry.name:
        return virtual_path
    target = entry.parent / new_name
    if target.exists() or target.is_symlink():
        raise ExplorerError("同じ名前の項目が既にあります", 409)
    entry.rename(target)
    # 中の.thumbはフォルダーごと移る。親の.thumbにある自分のサムネイル（フォルダーはグリッド用）を改名する。
    _rename_thumb(entry, target)
    new_virtual = f"{parent_virtual}/{new_name}"
    old_key, new_key = ledger_key(roots, virtual_path), ledger_key(roots, new_virtual)
    try:
        ledger_rename(connection, old_key, new_key)
        connection.commit()
    except sqlite3.Error as error:
        connection.rollback()
        raise ExplorerError(f"名前は変更しましたが、台帳を更新できませんでした: {error}", 500) from error
    rag_follow(rag_state_path, lambda rag: rag_state.rename_prefix(rag, old_key, new_key))
    if stars_path is not None:
        try:
            stars_rename(stars_path, old_key, new_key)
        except (OSError, RuntimeError) as error:
            raise ExplorerError(f"名前は変更しましたが、★を更新できませんでした: {error}", 500) from error
    return new_virtual


# 定数: 中身がMPEG-TSなら修復できる動画の拡張子（ブラウザはmp4として読もうとして再生できない）。
REPAIR_VIDEO_SUFFIXES = {".mp4", ".m4v", ".mov"}
# 定数: 修復（詰め替え）の待ち時間の上限（秒）。再エンコードしないのでNASの読み書き時間がほとんど。
REPAIR_COMMAND_TIMEOUT = 1800
# 定数: 修復前後の長さの違いの許容（秒と割合の大きい方）。
REPAIR_DURATION_TOLERANCE = (2.0, 0.01)
# 定数: 修復で中身を調べる量。先頭に映像の情報がないTSでも大きさなどを見つけられるよう、既定より多く読む。
REPAIR_PROBE_OPTIONS = ["-analyzeduration", "200M", "-probesize", "200M"]
# 状態: 同時に修復する動画を1本に絞るロック（NAS・同じファイルの二重修復の対策）。
REPAIR_LOCK = threading.Lock()


def _probe_format(path: Path, options: list[str] | None = None) -> tuple[str, float]:
    """ffprobeで入れ物の形式名と長さ（秒）を返す（optionsは読む量などの追加指定）。調べられなければ("", 0)。"""
    try:
        completed = subprocess.run(
            ["ffprobe", "-v", "error", *(options or []), "-show_entries", "format=format_name,duration", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=THUMB_COMMAND_TIMEOUT, check=False,
        )
        data = json.loads(completed.stdout or "{}").get("format", {})
        return str(data.get("format_name", "")), float(data.get("duration") or 0)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return "", 0.0


# 定数: ブラウザ（Chrome・Edge・Safari）がmp4の中で再生できる映像の形式。これ以外はH.264へ変換して修復する。
BROWSER_VIDEO_CODECS = {"h264", "hevc", "vp8", "vp9", "av1"}
# 定数: 変換するとき、そのまま使える音声の形式（これ以外はAACへ変換する）。
BROWSER_AUDIO_CODECS = {"aac", "mp3"}
# 定数: 変換（再エンコード）の待ち時間の上限（秒）。長い動画でも終わるよう詰め替えより長くする。
REPAIR_TRANSCODE_TIMEOUT = 4 * 3600
# 定数: 変換の画質（H.264のCRF。小さいほど高画質）と速さ。
REPAIR_TRANSCODE_CRF = "20"
REPAIR_TRANSCODE_PRESET = "medium"


def _probe_codecs(path: Path, options: list[str] | None = None) -> tuple[str, list[str]]:
    """ffprobeで最初の映像の形式名と、音声の形式名の並びを返す。調べられなければ("", [])。"""
    try:
        completed = subprocess.run(
            ["ffprobe", "-v", "error", *(options or []), "-show_entries", "stream=codec_type,codec_name",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=THUMB_COMMAND_TIMEOUT, check=False,
        )
        streams = json.loads(completed.stdout or "{}").get("streams", [])
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return "", []
    videos = [str(stream.get("codec_name", "")) for stream in streams if stream.get("codec_type") == "video"]
    audios = [str(stream.get("codec_name", "")) for stream in streams if stream.get("codec_type") == "audio"]
    return (videos[0] if videos else ""), audios


def _repair_plan(target: Path) -> tuple[str, str, list[str]]:
    """修復のしかたを返す（"remux"＝MPEG-TSをmp4へ詰め替え、"transcode"＝映像をH.264へ変換、""＝対象外）。

    あわせて映像の形式名と音声の形式名の並びを返す。拡張子がmp4・m4v・movのファイルだけが対象。
    """
    if target.suffix.casefold() not in REPAIR_VIDEO_SUFFIXES or not target.is_file():
        return "", "", []
    format_name = _probe_format(target)[0]
    # TSは先頭に映像の情報がないことがあるので多めに読んで調べる。
    options = REPAIR_PROBE_OPTIONS if format_name == "mpegts" else None
    video_codec, audio_codecs = _probe_codecs(target, options)
    if video_codec and video_codec not in BROWSER_VIDEO_CODECS:
        return "transcode", video_codec, audio_codecs
    if format_name == "mpegts":
        return "remux", video_codec, audio_codecs
    return "", video_codec, audio_codecs


# ===== ファイルの詳細（プレビューの情報ボタン） =====


def _human_size(size: int) -> str:
    """バイト数を読みやすい単位（KB・MB・GB）とバイト数で表す。"""
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            text = f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
            return f"{text}（{size:,} バイト）"
        value /= 1024
    return f"{size:,} バイト"


def _duration_text(seconds: float) -> str:
    """秒数を h:mm:ss（1時間未満は m:ss）にする。"""
    total = int(round(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _frame_rate(value: str) -> str:
    """ffprobeのフレームレート（30000/1001など）を小数にする。"""
    try:
        numerator, _, denominator = str(value).partition("/")
        rate = float(numerator) / float(denominator or 1)
    except (ValueError, ZeroDivisionError):
        return ""
    return f"{rate:.3f}".rstrip("0").rstrip(".") + " fps" if rate > 0 else ""


def _codec_text(stream: dict) -> str:
    """コーデックを「長い名前（短い名前）」で表す。"""
    name = str(stream.get("codec_name") or "")
    long_name = str(stream.get("codec_long_name") or "")
    return f"{long_name}（{name}）" if long_name and name else long_name or name


def _bitrate_text(value) -> str:
    """ビットレート（bps）を kbps・Mbps で表す。"""
    try:
        rate = float(value)
    except (TypeError, ValueError):
        return ""
    return f"{rate / 1_000_000:.2f} Mbps" if rate >= 1_000_000 else f"{rate / 1000:.0f} kbps"


def _items(*pairs) -> list[list[str]]:
    """値が空でない項目だけを [項目名, 値] の並びにする。"""
    return [[label, str(value)] for label, value in pairs if value not in (None, "")]


def _video_sections(target: Path) -> list[dict]:
    """ffprobeで動画の入れ物・映像・音声の詳細を調べる。調べられなければ理由を1項目で返す。"""
    try:
        completed = subprocess.run(
            ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(target)],
            capture_output=True, text=True, timeout=THUMB_COMMAND_TIMEOUT, check=False,
        )
        data = json.loads(completed.stdout or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        return [{"title": "動画", "items": [["エラー", _message(error)]]}]
    if completed.returncode != 0 and not data:
        return [{"title": "動画", "items": [["エラー", completed.stderr.strip()[-300:] or "調べられません"]]}]
    form = data.get("format", {})
    sections = [{"title": "動画", "items": _items(
        ("入れ物", f"{form.get('format_long_name', '')}（{form.get('format_name', '')}）"
         if form.get("format_long_name") else form.get("format_name")),
        ("長さ", _duration_text(float(form["duration"])) if form.get("duration") else ""),
        ("ビットレート", _bitrate_text(form.get("bit_rate"))),
    )}]
    streams = data.get("streams", [])
    videos = [stream for stream in streams if stream.get("codec_type") == "video"]
    audios = [stream for stream in streams if stream.get("codec_type") == "audio"]
    for index, stream in enumerate(videos, 1):
        size = f"{stream.get('width')} × {stream.get('height')}" if stream.get("width") else ""
        sections.append({"title": "映像" if len(videos) == 1 else f"映像 {index}", "items": _items(
            ("コーデック", _codec_text(stream)),
            ("プロファイル", stream.get("profile")),
            ("解像度", size),
            ("フレームレート", _frame_rate(stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "")),
            ("画素形式", stream.get("pix_fmt")),
            ("ビットレート", _bitrate_text(stream.get("bit_rate"))),
        )})
    for index, stream in enumerate(audios, 1):
        channels = stream.get("channels")
        layout = stream.get("channel_layout")
        sections.append({"title": "音声" if len(audios) == 1 else f"音声 {index}", "items": _items(
            ("コーデック", _codec_text(stream)),
            ("プロファイル", stream.get("profile")),
            ("サンプルレート", f"{stream['sample_rate']} Hz" if stream.get("sample_rate") else ""),
            ("チャンネル", f"{channels}（{layout}）" if channels and layout else channels),
            ("ビットレート", _bitrate_text(stream.get("bit_rate"))),
            ("言語", (stream.get("tags") or {}).get("language")),
        )})
    return sections


def _image_sections(target: Path) -> list[dict]:
    """画像の形式・縦横サイズ・色の形式を調べる。"""
    from PIL import Image

    try:
        with Image.open(target) as image:
            return [{"title": "画像", "items": _items(
                ("形式", image.format),
                ("サイズ", f"{image.width} × {image.height}"),
                ("色の形式", image.mode),
                ("コマ数", getattr(image, "n_frames", 1) if getattr(image, "n_frames", 1) > 1 else ""),
            )}]
    except (OSError, ValueError) as error:
        return [{"title": "画像", "items": [["エラー", _message(error)]]}]


def _archive_file_names(target: Path) -> list[str]:
    """書庫を展開せず、全階層のファイル名を取得する。"""
    if target.suffix.casefold() == ".zip":
        with zipfile.ZipFile(target) as archive:
            return [info.filename for info in archive.infolist() if not info.is_dir()]
    if THUMB_SPLIT_RAR_PATTERN.search(target.name):
        raise ExplorerError("分割RARは扱えません", 404)
    listing = subprocess.run(
        ["bsdtar", "-tf", str(target)],
        capture_output=True, env=BSDTAR_ENV, timeout=THUMB_COMMAND_TIMEOUT, check=False,
    )
    if listing.returncode != 0:
        raise ExplorerError("書庫の一覧を読めません", 500)
    return [name for name in listing.stdout.decode("utf-8", "replace").splitlines() if name and not name.endswith("/")]


def _archive_sections(target: Path) -> list[dict]:
    """書庫のページ数（画像の数）と中のファイル数を調べる。"""
    try:
        names = _archive_file_names(target)
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.TimeoutExpired, ExplorerError) as error:
        return [{"title": "書庫", "items": [["エラー", _message(error)]]}]
    pages = sum(1 for name in names if _is_image_name(name))
    return [{"title": "書庫", "items": _items(("ページ数", f"{pages} ページ"), ("ファイル数", f"{len(names)} 個"))}]


def file_info(roots: list[Path], connection: sqlite3.Connection, stars: dict[str, int], virtual_path: str) -> dict:
    """プレビュー中のファイルの詳細（共通・動画・画像・書庫）、またはフォルダーの詳細を、見出しと項目の並びで返す。"""
    target = resolve_target(roots, virtual_path)
    key = ledger_key(roots, virtual_path)
    parts = split_virtual_path(virtual_path)
    root = roots[int(parts[0])]
    shown = "/".join([root.name or str(root), *parts[1:]])
    if target.is_dir():
        return {"path": virtual_path, "sections": _folder_sections(connection, target, key, shown, len(parts) == 1)}
    if not target.is_file():
        raise ExplorerError("ファイルが見つかりません", 404)
    stat = target.stat()
    level = stars.get(key)
    star_text = "なし" if level is None else "★" if level == 0 else f"★{level}"
    sections = [{"title": "ファイル", "items": _items(
        ("名前", target.name),
        ("場所", shown),
        ("実パス", str(target)),
        ("種類", _kind_label(target.name, False)),
        ("サイズ", _human_size(stat.st_size)),
        ("更新日時", datetime.fromtimestamp(stat.st_mtime).strftime("%Y/%m/%d %H:%M:%S")),
        ("★", star_text),
    )}]
    suffix = target.suffix.casefold()
    if suffix in THUMB_VIDEO_SUFFIXES:
        sections += _video_sections(target)
    elif suffix in THUMB_IMAGE_SUFFIXES:
        sections += _image_sections(target)
    elif suffix in COMIC_ARCHIVE_SUFFIXES:
        sections += _archive_sections(target)
    return {"path": virtual_path, "sections": sections}


def _folder_sections(connection: sqlite3.Connection, target: Path, key: str, shown: str, is_root: bool) -> list[dict]:
    """フォルダーの詳細（名前・場所・実パス・種類・更新日時と、台帳から数えた配下のファイル数・フォルダー数・合計サイズ）を返す。"""
    # サムネイル置き場（.thumb）とその中身は数えない。
    thumb_inner = f"%{os.sep}{THUMB_DIR_NAME}{os.sep}%"
    files, total = connection.execute(
        f"SELECT COUNT(*), COALESCE(SUM(size), 0) FROM files WHERE {_under_condition()} AND path NOT LIKE ?",
        (*_under_params(key), thumb_inner),
    ).fetchone()
    folders = connection.execute(
        f"SELECT COUNT(*) FROM dirs WHERE {_under_condition()} AND path <> ? AND path NOT LIKE ? AND path NOT LIKE ?",
        (*_under_params(key), key, thumb_inner, f"%{os.sep}{THUMB_DIR_NAME}"),
    ).fetchone()[0]
    stat = target.stat()
    return [{"title": "フォルダー", "items": _items(
        ("名前", target.name or str(target)),
        ("場所", shown),
        ("実パス", str(target)),
        ("種類", "共有フォルダー" if is_root else _kind_label(target.name, True)),
        ("更新日時", datetime.fromtimestamp(stat.st_mtime).strftime("%Y/%m/%d %H:%M:%S")),
        ("ファイル数", f"{files:,}"),
        ("フォルダー数", f"{folders:,}"),
        ("合計サイズ", _human_size(total)),
    )}]


def video_repair_info(roots: list[Path], virtual_path: str) -> dict:
    """修復できる動画か（中身がMPEG-TS、または映像がブラウザで再生できない形式か）と、そのしかた・映像の形式を返す。"""
    target = resolve_target(roots, virtual_path)
    kind, video_codec, _ = _repair_plan(target)
    return {"repairable": bool(kind), "kind": kind, "video_codec": video_codec}


def video_repairable(roots: list[Path], virtual_path: str) -> bool:
    """修復（MPEG-TSの詰め替え、またはH.264への変換）で再生できるようになる動画か判定する。"""
    return video_repair_info(roots, virtual_path)["repairable"]


def _repair_command(kind: str, source: Path, temporary: Path, audio_codecs: list[str]) -> list[str]:
    """修復のffmpegコマンドを作る（詰め替えは再エンコードなし、変換は映像をH.264にする）。"""
    head = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *REPAIR_PROBE_OPTIONS, "-i", str(source)]
    tail = ["-movflags", "+faststart", "-f", "mp4", str(temporary)]
    if kind == "remux":
        return [*head, "-map", "0:v", "-map", "0:a?", "-c", "copy", *tail]
    # 音声はAAC・MP3ならそのまま、それ以外（なし以外）はAACへ変換する。
    audio = ["-c:a", "copy"] if all(codec in BROWSER_AUDIO_CODECS for codec in audio_codecs) else ["-c:a", "aac", "-b:a", "160k"]
    # H.264（yuv420p）は縦横が偶数でないと作れないので、奇数なら1px削って偶数にする。
    return [
        *head, "-map", "0:v:0", "-map", "0:a?",
        "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-c:v", "libx264", "-preset", REPAIR_TRANSCODE_PRESET, "-crf", REPAIR_TRANSCODE_CRF, "-pix_fmt", "yuv420p",
        *audio, *tail,
    ]


def repair_video(roots: list[Path], connection: sqlite3.Connection, virtual_path: str) -> None:
    """再生できない動画を直し、同じ名前で置き換えて台帳も更新する。

    中身がMPEG-TSなら再エンコードせずmp4へ詰め替え、映像がブラウザで再生できない形式ならH.264へ変換する。
    同じフォルダーの.thumb（台帳に入らない）へ一時ファイルを作り、長さが元と合うことを確かめてから置き換える。
    失敗したときは元のファイルに触らない。
    """
    target = resolve_target(roots, virtual_path)
    if not REPAIR_LOCK.acquire(blocking=False):
        raise ExplorerError(BUSY_MESSAGE, 409)
    try:
        if target.suffix.casefold() not in REPAIR_VIDEO_SUFFIXES or not target.is_file():
            raise ExplorerError("修復できない種類のファイルです")
        kind, _, audio_codecs = _repair_plan(target)
        if not kind:
            raise ExplorerError("この動画は修復の対象ではありません（中身がMPEG-TSでなく、映像もブラウザで再生できる形式です）")
        _repair_target(target, kind, audio_codecs)
    finally:
        REPAIR_LOCK.release()
    _update_repaired_ledger(roots, connection, virtual_path, target)


def _run_repair_ffmpeg(command: list[str], timeout: float, duration: float, progress=None) -> tuple[int, str]:
    """修復のffmpegを動かし、終了コードとエラー出力を返す。

    progressがあれば、処理した時間÷長さ（0〜1）を随時渡す。時間内に終わらなければ止めてエラーにする。
    """
    command = [command[0], "-progress", "pipe:1", "-nostats", *command[1:]]
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as error_output:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=error_output, text=True, errors="replace")
        timed_out = threading.Event()

        def stop() -> None:
            timed_out.set()
            process.kill()

        watchdog = threading.Timer(timeout, stop)
        watchdog.daemon = True
        watchdog.start()
        try:
            for line in process.stdout:
                # out_time_usは処理済みの時間（マイクロ秒）。値が無い（N/A）ときは飛ばす。
                key, _, value = line.strip().partition("=")
                if progress and duration > 0 and key in {"out_time_us", "out_time_ms"} and value.isdigit():
                    progress(min(1.0, int(value) / 1_000_000 / duration))
            process.wait()
        finally:
            watchdog.cancel()
            process.stdout.close()
        if timed_out.is_set():
            raise ExplorerError("修復が時間内に終わりませんでした", 500)
        error_output.seek(0)
        return process.returncode, error_output.read()


def _repair_target(target: Path, kind: str, audio_codecs: list[str], progress=None) -> None:
    """動画を修復（詰め替え・変換）して同じ名前で置き換える。長さが元と合わなければ元のファイルに触らない。"""
    # 壊れ気味のTSは読む量で長さの見積もりが大きく狂うことがあるので、既定の量と多めの量の両方で調べる。
    durations = [_probe_format(target)[1], _probe_format(target, REPAIR_PROBE_OPTIONS)[1]]
    source_stat = target.stat()
    work_dir = target.parent / THUMB_DIR_NAME
    work_dir.mkdir(exist_ok=True)
    temporary = work_dir / f".repair-{uuid.uuid4().hex}.mp4"
    timeout = REPAIR_COMMAND_TIMEOUT if kind == "remux" else REPAIR_TRANSCODE_TIMEOUT
    try:
        returncode, stderr = _run_repair_ffmpeg(
            _repair_command(kind, target, temporary, audio_codecs), timeout, max(durations), progress
        )
        if returncode != 0:
            raise ExplorerError(f"修復できませんでした: {stderr.strip()[-300:]}", 500)
        new_format, new_duration = _probe_format(temporary)
        # どちらかの見積もりと合えば、中身を取りこぼしていないとみなす。
        matched = any(
            duration > 0
            and abs(new_duration - duration)
            <= max(REPAIR_DURATION_TOLERANCE[0], duration * REPAIR_DURATION_TOLERANCE[1])
            for duration in durations
        )
        if "mp4" not in new_format or not matched:
            estimates = "・".join(f"{duration:.1f}" for duration in durations)
            raise ExplorerError(
                f"修復後の長さが元と合わないため置き換えませんでした（元 {estimates}秒・修復後 {new_duration:.1f}秒）",
                500,
            )
        # 並び順が変わらないよう更新日時を元に合わせる（共有フォルダーで書き換えられなければそのまま）。
        try:
            os.utime(temporary, ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns))
        except OSError:
            pass
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _update_repaired_ledger(roots: list[Path], connection: sqlite3.Connection, virtual_path: str, target: Path) -> None:
    """修復した動画に合わせて台帳のサイズ・更新日時と動画の情報を更新し、サムネイルを作り直させる。"""
    # 場面検出の結果は作り直させる。
    key = ledger_key(roots, virtual_path)
    stat = target.stat()
    info = file_ledger.probe_video(target)
    try:
        connection.execute("UPDATE files SET size = ?, mtime_ns = ? WHERE path = ?", (stat.st_size, stat.st_mtime_ns, key))
        connection.execute("DELETE FROM scenes WHERE path = ?", (key,))
        connection.execute(
            "INSERT OR REPLACE INTO videos (path, size, mtime_ns, duration, fps, width, height, codec, error)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (key, stat.st_size, stat.st_mtime_ns, info.get("duration"), info.get("fps"), info.get("width"),
             info.get("height"), info.get("codec"), info.get("error")),
        )
        connection.commit()
    except sqlite3.Error as error:
        connection.rollback()
        raise ExplorerError(f"修復しましたが、台帳を更新できませんでした: {error}", 500) from error
    # サムネイルは新しいファイルから作り直させる。
    _remove_thumb(target)


# ===== 一括修復（上部の⋮メニュー。選んだ項目・フォルダー配下の直せる動画を裏で並列に修復する） =====

# 定数: 一括修復で同時に修復する本数（RAG登録もCPUを使うので控えめにする）。
REPAIR_BATCH_WORKERS = 3
# 定数: 結果に残す失敗の件数の上限。
REPAIR_BATCH_ERROR_LIMIT = 20
# 状態: 一括修復の実行状態（同時に1回だけ）。activeは修復中のファイル（パス→名前・進み具合）。
_REPAIR_BATCH_LOCK = threading.Lock()
_REPAIR_BATCH_STATE: dict = {
    "running": False, "scanning": False, "total": 0, "done": 0, "repaired": 0, "skipped": 0, "failed": 0,
    "active": {}, "errors": [], "error": "",
}


def repair_batch_state() -> dict:
    """一括修復の実行状態を返す（修復中のファイルは並びにする）。"""
    with _REPAIR_BATCH_LOCK:
        state = dict(_REPAIR_BATCH_STATE)
        state["active"] = [{"path": path, **item} for path, item in _REPAIR_BATCH_STATE["active"].items()]
        state["errors"] = list(_REPAIR_BATCH_STATE["errors"])
        return state


def _update_batch(**changes) -> None:
    """一括修復の状態を書き換える。"""
    with _REPAIR_BATCH_LOCK:
        _REPAIR_BATCH_STATE.update(changes)


def _count_batch(key: str, error: dict | None = None) -> None:
    """一括修復の1件の結果（repaired・skipped・failed）を数える。"""
    with _REPAIR_BATCH_LOCK:
        _REPAIR_BATCH_STATE[key] += 1
        _REPAIR_BATCH_STATE["done"] += 1
        if error and len(_REPAIR_BATCH_STATE["errors"]) < REPAIR_BATCH_ERROR_LIMIT:
            _REPAIR_BATCH_STATE["errors"].append(error)


def _batch_files(roots: list[Path], virtual_paths: list[str]) -> list[str]:
    """選んだ項目を、ファイルの仮想パスの並びにする（フォルダーは配下すべて。.thumbは除き、重複は1つにする）。"""
    found: dict[str, None] = {}
    for virtual_path in virtual_paths:
        try:
            entry, root_real, _ = resolve_entry(roots, virtual_path)
        except ExplorerError:
            continue
        real = entry.resolve()
        if not _is_within(real, root_real):
            continue
        if real.is_file():
            found[virtual_path] = None
            continue
        if not real.is_dir():
            continue
        base = virtual_path.rstrip("/")
        for folder, directory_names, file_names in os.walk(real):
            directory_names[:] = sorted(name for name in directory_names if name != THUMB_DIR_NAME)
            relative = Path(folder).relative_to(real).as_posix()
            prefix = base if relative == "." else f"{base}/{relative}"
            for name in sorted(file_names):
                found[f"{prefix}/{name}"] = None
    return list(found)


def _repair_batch_file(roots: list[Path], ledger_path: Path, virtual_path: str) -> None:
    """一括修復の1件。直せない（問題のない動画・動画以外）ならスキップし、直せるなら修復して台帳を更新する。"""
    try:
        target = resolve_target(roots, virtual_path)
        kind, _, audio_codecs = _repair_plan(target)
    except (ExplorerError, OSError):
        _count_batch("skipped")
        return
    if not kind:
        _count_batch("skipped")
        return

    def progress(value: float) -> None:
        with _REPAIR_BATCH_LOCK:
            item = _REPAIR_BATCH_STATE["active"].get(virtual_path)
            if item:
                item["progress"] = round(value, 3)

    with _REPAIR_BATCH_LOCK:
        _REPAIR_BATCH_STATE["active"][virtual_path] = {"name": target.name, "progress": 0.0}
    try:
        _repair_target(target, kind, audio_codecs, progress)
        connection = open_ledger(ledger_path)
        try:
            with ledger_operation():
                _update_repaired_ledger(roots, connection, virtual_path, target)
        finally:
            connection.close()
        _count_batch("repaired")
    except (ExplorerError, OSError, sqlite3.Error, subprocess.SubprocessError) as error:
        LOGGER.warning("一括修復で修復できませんでした: %s: %s", virtual_path, error)
        _count_batch("failed", {"path": virtual_path, "error": _message(error)})
    finally:
        with _REPAIR_BATCH_LOCK:
            _REPAIR_BATCH_STATE["active"].pop(virtual_path, None)


def run_repair_batch(roots: list[Path], ledger_path: Path, virtual_paths: list[str]) -> dict:
    """選んだ項目（フォルダーは配下すべて）の直せる動画を、同時にREPAIR_BATCH_WORKERS本ずつ修復して状態を返す。"""
    from concurrent.futures import ThreadPoolExecutor

    _update_batch(
        running=True, scanning=True, total=0, done=0, repaired=0, skipped=0, failed=0, active={}, errors=[], error=""
    )
    try:
        files = _batch_files(roots, virtual_paths)
        _update_batch(scanning=False, total=len(files))
        with ThreadPoolExecutor(max_workers=REPAIR_BATCH_WORKERS, thread_name_prefix="repair") as executor:
            for future in [executor.submit(_repair_batch_file, roots, ledger_path, path) for path in files]:
                future.result()
    except Exception as error:  # noqa: BLE001  想定外でも状態を終わらせて画面に知らせる
        LOGGER.exception("一括修復が止まりました")
        _update_batch(error=_message(error))
    finally:
        _update_batch(running=False, scanning=False, active={})
    LOGGER.info("一括修復完了: %s", repair_batch_state())
    return repair_batch_state()


def start_repair_batch(roots: list[Path], ledger_path: Path, virtual_paths: list[str]) -> dict:
    """一括修復を裏で始めて状態を返す。修復中（一括・1件とも）なら断る。"""
    if not virtual_paths:
        raise ExplorerError("修復する項目を選んでください")
    # 1件の修復と同時に動かさないよう、終わるまで修復のロックを持ち続ける。
    if not REPAIR_LOCK.acquire(blocking=False):
        raise ExplorerError(BUSY_MESSAGE, 409)

    def run() -> None:
        try:
            run_repair_batch(roots, ledger_path, virtual_paths)
        finally:
            REPAIR_LOCK.release()

    # 画面がすぐ実行中と分かるよう、スレッドを始める前に実行中にしておく。
    _update_batch(
        running=True, scanning=True, total=0, done=0, repaired=0, skipped=0, failed=0, active={}, errors=[], error=""
    )
    threading.Thread(target=run, name="repair-batch", daemon=True).start()
    return repair_batch_state()


# ===== 一括分割（上部の⋮メニュー。10分以上の動画を場面ごとに分割し、元動画を削除する） =====

# 定数: 一括分割で同時に処理する本数（RAG登録もCPUを使うので控えめにする）。
SPLIT_BATCH_WORKERS = 3
# 定数: 分割の対象にする動画の拡張子。
SPLIT_VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}
# 定数: 修復・分割の処理中に断るときの文言。
BUSY_MESSAGE = "処理中です（修復・分割）。終わってからやり直してください"


class _BatchState:
    """裏で動かす一括処理の実行状態（同時に1回だけ）。activeは処理中のファイル（パス→名前・進み具合）。"""

    def __init__(self, counters: tuple[str, ...]):
        self._lock = threading.Lock()
        self._counters = counters
        self._state: dict = {}
        self.reset(running=False, scanning=False)

    def reset(self, **changes) -> None:
        """件数・処理中・失敗を空にして、changesを当てる。"""
        with self._lock:
            self._state = {
                "running": False, "scanning": False, "total": 0, "done": 0,
                **{name: 0 for name in self._counters}, "active": {}, "errors": [], "error": "",
            }
            self._state.update(changes)

    def update(self, **changes) -> None:
        """状態を書き換える。"""
        with self._lock:
            self._state.update(changes)

    def count(self, key: str, error: dict | None = None) -> None:
        """1件の結果を数える（errorは結果に残す失敗）。"""
        with self._lock:
            self._state[key] += 1
            self._state["done"] += 1
            if error and len(self._state["errors"]) < REPAIR_BATCH_ERROR_LIMIT:
                self._state["errors"].append(error)

    def begin(self, path: str, name: str) -> None:
        """処理中のファイルに加える。"""
        with self._lock:
            self._state["active"][path] = {"name": name, "progress": 0.0}

    def progress(self, path: str, value: float) -> None:
        """処理中のファイルの進み具合（0〜1）を書き換える。"""
        with self._lock:
            item = self._state["active"].get(path)
            if item:
                item["progress"] = round(value, 3)

    def end(self, path: str) -> None:
        """処理中のファイルから外す。"""
        with self._lock:
            self._state["active"].pop(path, None)

    def snapshot(self) -> dict:
        """画面へ返す形（処理中のファイルは並び）にした写しを返す。"""
        with self._lock:
            state = dict(self._state)
            state["active"] = [{"path": path, **item} for path, item in self._state["active"].items()]
            state["errors"] = list(self._state["errors"])
            return state


# 状態: 一括分割の実行状態（splitは分割した本数、skippedは対象外・分割不要、failedは失敗）。
_SPLIT_BATCH = _BatchState(("split", "skipped", "failed"))


def split_batch_state() -> dict:
    """一括分割の実行状態を返す。"""
    return _SPLIT_BATCH.snapshot()


def _ledger_duration(connection: sqlite3.Connection, key: str, stat: os.stat_result) -> float | None:
    """台帳に記録した動画の長さ（記録が今のファイルと同じときだけ）を返す。なければNone。"""
    row = connection.execute(
        "SELECT duration, error FROM videos WHERE path = ? AND size = ? AND mtime_ns = ?",
        (key, stat.st_size, stat.st_mtime_ns),
    ).fetchone()
    if not row or row[1] is not None or row[0] is None:
        return None
    return float(row[0])


def thumbnail_detail(roots: list[Path], ledger_path: Path, virtual_path: str) -> dict:
    """小サムネイルに表示する動画の秒数、または書庫内のファイル数を返す。"""
    target = resolve_target(roots, virtual_path)
    suffix = target.suffix.casefold()
    try:
        source_stat = target.stat()
    except FileNotFoundError as error:
        raise ExplorerError("ファイルが見つかりません", 404) from error
    if not stat.S_ISREG(source_stat.st_mode):
        return {}
    if suffix in THUMB_ARCHIVE_SUFFIXES:
        with THUMB_SEMAPHORE:
            try:
                return {"file_count": len(_archive_file_names(target))}
            except (ValueError, zipfile.BadZipFile, subprocess.TimeoutExpired) as error:
                raise ExplorerError("書庫の一覧を読めません", 422) from error
    if suffix not in THUMB_VIDEO_SUFFIXES:
        return {}
    try:
        with closing(open_ledger(ledger_path)) as connection:
            duration = _ledger_duration(connection, ledger_key(roots, virtual_path), source_stat)
    except (ExplorerError, sqlite3.Error):
        duration = None
    if duration is None or not math.isfinite(duration) or duration <= 0:
        with THUMB_SEMAPHORE:
            duration = _video_duration(None, "", target)
    return {"duration": duration} if math.isfinite(duration) and duration > 0 else {}


def _split_batch_file(
    roots: list[Path], ledger_path: Path, stars_path: Path | None, rag_state_path: Path | None, virtual_path: str
) -> None:
    """一括分割の1件。10分以上の動画なら場面で分割して元動画を削除し、台帳・RAG・★へ反映する。

    動画以外・10分未満・リンク・切れ目がない・同名フォルダーがあるものはスキップする。
    """
    try:
        key = ledger_key(roots, virtual_path)
        target = resolve_target(roots, virtual_path)
        source = Path(key)
        # リンク（実体が別の場所）は、元動画の削除でリンクだけ消えることになるので対象外にする。
        if target.suffix.casefold() not in SPLIT_VIDEO_SUFFIXES or source.is_symlink() or not target.is_file():
            _SPLIT_BATCH.count("skipped")
            return
        stat = target.stat()
        connection = open_ledger(ledger_path)
        try:
            duration = _ledger_duration(connection, key, stat)
            if duration is None:
                duration = float(file_ledger.probe_video(target).get("duration") or 0)
            video = file_ledger.VideoInfo(source, stat.st_size, stat.st_mtime_ns, duration)
            raw_scenes = file_ledger.load_scenes(connection, video, video_split.SPLIT_THRESHOLD)
        finally:
            connection.close()
    except (ExplorerError, OSError, sqlite3.Error, ValueError):
        _SPLIT_BATCH.count("skipped")
        return
    if duration < video_split.MIN_VIDEO_SECONDS:
        _SPLIT_BATCH.count("skipped")
        return

    _SPLIT_BATCH.begin(virtual_path, target.name)
    try:
        plan = video_split.VideoPlan(source, duration, stat.st_size, stat.st_mtime_ns, raw_scenes=raw_scenes)
        plan = video_split.plan_video(plan, lambda value: _SPLIT_BATCH.progress(virtual_path, value))
        if plan.status == "分割予定":
            plan = video_split.split_video(plan)
        connection = open_ledger(ledger_path)
        try:
            with ledger_operation():
                # 検出した場面は保存してスクリプトと使い回す（分割した場合は元動画の行ごと消える）。
                if plan.detected and plan.raw_scenes is not None:
                    file_ledger.save_scenes(connection, video, video_split.SPLIT_THRESHOLD, plan.raw_scenes)
                if plan.status == "完了":
                    file_ledger.record_split(connection, source, plan.segments)
        finally:
            connection.close()
        if plan.status == "完了":
            rag_follow(rag_state_path, lambda rag: rag_state.delete_under(rag, key))
            if stars_path is not None:
                try:
                    stars_remove_under(stars_path, key)
                except (OSError, RuntimeError):
                    LOGGER.exception("分割した元動画の★を外せませんでした: %s", key)
            _remove_thumb(target)
            _SPLIT_BATCH.count("split")
        elif plan.status in {"分割不要", "飛ばし"}:
            _SPLIT_BATCH.count("skipped")
        else:
            _SPLIT_BATCH.count("failed", {"path": virtual_path, "error": plan.message})
    except Exception as error:  # noqa: BLE001  1本の失敗で全体を止めない（場面検出の失敗・時間切れを含む）
        LOGGER.warning("一括分割で分割できませんでした: %s: %s", virtual_path, error)
        _SPLIT_BATCH.count("failed", {"path": virtual_path, "error": _message(error)})
    finally:
        _SPLIT_BATCH.end(virtual_path)


def run_split_batch(
    roots: list[Path], ledger_path: Path, stars_path: Path | None, rag_state_path: Path | None,
    virtual_paths: list[str],
) -> dict:
    """選んだ項目（フォルダーは配下すべて）の10分以上の動画を、同時にSPLIT_BATCH_WORKERS本ずつ分割して状態を返す。"""
    from concurrent.futures import ThreadPoolExecutor

    _SPLIT_BATCH.reset(running=True, scanning=True)
    try:
        files = [path for path in _batch_files(roots, virtual_paths)
                 if Path(path).suffix.casefold() in SPLIT_VIDEO_SUFFIXES]
        _SPLIT_BATCH.update(scanning=False, total=len(files))
        with ThreadPoolExecutor(max_workers=SPLIT_BATCH_WORKERS, thread_name_prefix="split") as executor:
            for future in [
                executor.submit(_split_batch_file, roots, ledger_path, stars_path, rag_state_path, path)
                for path in files
            ]:
                future.result()
    except Exception as error:  # noqa: BLE001  想定外でも状態を終わらせて画面に知らせる
        LOGGER.exception("一括分割が止まりました")
        _SPLIT_BATCH.update(error=_message(error))
    finally:
        _SPLIT_BATCH.update(running=False, scanning=False, active={})
    LOGGER.info("一括分割完了: %s", split_batch_state())
    return split_batch_state()


def start_split_batch(
    roots: list[Path], ledger_path: Path, stars_path: Path | None, rag_state_path: Path | None,
    virtual_paths: list[str], all_roots: bool = False,
) -> dict:
    """一括分割を裏で始めて状態を返す。all_rootsならすべての共有フォルダーが対象。修復・分割の処理中なら断る。"""
    if all_roots:
        virtual_paths = [str(index) for index in range(len(roots))]
    if not virtual_paths:
        raise ExplorerError("分割する項目を選んでください")
    # 修復（1件・一括）と同時に動かさないよう、終わるまで修復のロックを持ち続ける。
    if not REPAIR_LOCK.acquire(blocking=False):
        raise ExplorerError(BUSY_MESSAGE, 409)

    def run() -> None:
        try:
            run_split_batch(roots, ledger_path, stars_path, rag_state_path, virtual_paths)
        finally:
            REPAIR_LOCK.release()

    # 画面がすぐ実行中と分かるよう、スレッドを始める前に実行中にしておく。
    _SPLIT_BATCH.reset(running=True, scanning=True)
    threading.Thread(target=run, name="split-batch", daemon=True).start()
    return split_batch_state()


# 定数: ★の保存先（RAG検索のui_server.pyと共有する）。
DEFAULT_STARS_PATH = Path("/home/argonaut/runtime/ui_stars.json")
# 状態: このサーバー内での★の読み書きを直列化するロック。
STARS_LOCK = threading.Lock()
# 定数: ★の記録に入れる種類（RAG検索の結果typeと同じ値）。
STAR_TYPE_BY_SUFFIX = {
    **{suffix: "video" for suffix in (".mp4", ".mov", ".mkv", ".avi", ".webm")},
    **{suffix: "image" for suffix in (".jpg", ".jpeg", ".png")},
    **{suffix: "zip" for suffix in (".zip", ".rar")},
    ".pdf": "pdf",
    ".txt": "text",
}


def load_stars(stars_path: Path) -> list[dict]:
    """★の一覧を読む。未作成なら空、壊れていればエラーにして上書きを防ぐ（RAGと同じ規則）。"""
    if not stars_path.is_file():
        return []
    try:
        data = json.loads(stars_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"★の保存ファイルを読み込めません: {error}") from error
    stars = data.get("stars") if isinstance(data, dict) else None
    if not isinstance(stars, list):
        raise RuntimeError("★の保存ファイルの形式が正しくありません")
    return stars


def save_stars(stars_path: Path, stars: list[dict]) -> None:
    """★の一覧を一時ファイル経由で置き換え保存する（RAGと同じ形式）。"""
    stars_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = stars_path.with_name(f"{stars_path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary_path.write_text(
            json.dumps({"version": 1, "stars": stars}, ensure_ascii=False), encoding="utf-8"
        )
        temporary_path.replace(stars_path)
    finally:
        temporary_path.unlink(missing_ok=True)


def _star_result(star: dict) -> dict:
    """★の記録から結果部分を取り出す（形式が違う場合は空）。"""
    result = star.get("result") if isinstance(star, dict) else None
    return result if isinstance(result, dict) else {}


# 定数: ★の数字の上限と、排他的に選ぶ検索見本のカギ。
MAX_STAR_LEVEL = 10
SEARCH_KEY_LEVEL = MAX_STAR_LEVEL + 1


def star_level_of(star: dict) -> int:
    """★の記録の段階を返す（段階のない古い記録や不正な値は★＝0）。"""
    level = star.get("level") if isinstance(star, dict) else None
    if isinstance(level, int) and not isinstance(level, bool) and 0 <= level <= SEARCH_KEY_LEVEL:
        return level
    return 0


def starred_paths(stars: list[dict]) -> dict[str, int]:
    """ZIP内を除く★付きファイルの台帳パスから★の段階への対応を返す（同じパスは新しい記録を優先）。"""
    levels: dict[str, int] = {}
    for star in stars:
        result = _star_result(star)
        path = result.get("path")
        if isinstance(path, str) and not result.get("archive_member") and path not in levels:
            levels[path] = star_level_of(star)
    return levels


def virtual_from_key(roots: list[Path], key: str) -> str | None:
    """台帳パスを仮想パスへ戻す。どの共有フォルダーにも入らなければNone。"""
    for index, root in enumerate(roots):
        root_key = str(Path(root))
        if key.startswith(root_key + os.sep):
            return f"{index}/" + key[len(root_key) + 1:].replace(os.sep, "/")
    return None


def list_stars(
    roots: list[Path], connection: sqlite3.Connection, stars: list[dict], level: int | None = None
) -> dict:
    """共有フォルダー内で台帳にある★付きファイルを、★を付けた新しい順に返す。levelを指定するとその段階だけ。"""
    entries = []
    seen: set[str] = set()
    for star in stars:
        result = _star_result(star)
        key = result.get("path")
        if not isinstance(key, str) or result.get("archive_member") or key in seen:
            continue
        # 同じパスの古い記録は見ない（段階の絞り込みで古い段階が出ないように）。
        seen.add(key)
        if level is not None and star_level_of(star) != level:
            continue
        virtual_path = virtual_from_key(roots, key)
        if virtual_path is None:
            continue
        row = connection.execute(
            "SELECT size, mtime_ns FROM files WHERE path = ?", (key,)
        ).fetchone()
        if row is None:
            continue
        info = _entry_info(Path(key).name, virtual_path, False, row[1], row[0], star_level_of(star))
        info["starred_at"] = str(star.get("starred_at") or "")
        info["location"] = virtual_path.rsplit("/", 1)[0]
        entries.append(info)
    return {"path": "", "entries": entries}


def list_all_files(roots: list[Path], connection: sqlite3.Connection, starred: dict[str, int]) -> dict:
    """共有フォルダー内の全ファイル（サムネイル置き場を除く）を、フォルダーを挟まず1階層で返す。"""
    entries = []
    for index, root in enumerate(roots):
        key = str(Path(root))
        prefix = key + os.sep
        rows = connection.execute(
            "SELECT path, size, mtime_ns FROM files WHERE path >= ? AND path < ?", (prefix, key + _AFTER_SEP)
        )
        for path, size, mtime_ns in rows:
            parts = path[len(prefix):].split(os.sep)
            if THUMB_DIR_NAME in parts:
                continue
            virtual_path = f"{index}/" + "/".join(parts)
            info = _entry_info(parts[-1], virtual_path, False, mtime_ns, size, starred.get(path))
            info["location"] = virtual_path.rsplit("/", 1)[0]
            entries.append(info)
    return {"path": "", "entries": entries}


def _star_level_query(value: str) -> int | None:
    """★一覧の段階の指定（空は全段階）を数値にする。"""
    if not value:
        return None
    if not value.isdigit() or not 0 <= int(value) <= SEARCH_KEY_LEVEL:
        raise ExplorerError("★の段階が不正です")
    return int(value)


def update_star(
    roots: list[Path], connection: sqlite3.Connection, stars_path: Path, action: str, virtual_path: str,
    level=None,
) -> None:
    """ファイルの★を付け外しする。付けるのは台帳にあるファイルだけ。

    setの段階はNoneが解除、0が★、1〜10が数字、11が検索見本のカギ。
    """
    _, _, is_root = resolve_entry(roots, virtual_path)
    if is_root:
        raise ExplorerError("★はファイルにだけ付けられます")
    key = ledger_key(roots, virtual_path)
    if action not in {"add", "remove", "set"}:
        raise ExplorerError("未対応の★操作です")
    if action == "set":
        if level is not None and (
            not isinstance(level, int) or isinstance(level, bool) or not 0 <= level <= SEARCH_KEY_LEVEL
        ):
            raise ExplorerError("★の段階が不正です")
        action, level = ("remove", None) if level is None else ("add", level)
    else:
        level = 0
    if action == "add" and connection.execute(
        "SELECT 1 FROM files WHERE path = ?", (key,)
    ).fetchone() is None:
        raise ExplorerError("★はファイルにだけ付けられます", 404)
    star_key = f"{key}\n"
    with STARS_LOCK:
        stars = [star for star in load_stars(stars_path) if star.get("key") != star_key]
        if action == "add":
            name = Path(key).name
            stars.insert(0, {
                "key": star_key,
                "starred_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "level": level,
                "result": {
                    "path": key,
                    "name": name,
                    "type": STAR_TYPE_BY_SUFFIX.get(Path(name).suffix.casefold(), "file"),
                },
            })
        save_stars(stars_path, stars)


def _is_under(path: str, key: str) -> bool:
    """台帳パスがkey自身またはその配下かを判定する。"""
    return path == key or path.startswith(key + os.sep)


def stars_remove_under(stars_path: Path, key: str, should_remove=lambda path: True) -> None:
    """指定パス自身とその配下の★を外す（ZIP内の★も含む）。should_removeで対象を絞れる。"""
    with STARS_LOCK:
        stars = load_stars(stars_path)
        kept = [
            star for star in stars
            if not (
                isinstance(_star_result(star).get("path"), str)
                and _is_under(_star_result(star)["path"], key)
                and should_remove(_star_result(star)["path"])
            )
        ]
        if len(kept) != len(stars):
            save_stars(stars_path, kept)


def stars_rename(stars_path: Path, old_key: str, new_key: str) -> None:
    """リネームに合わせて★のパス・名前・キーを新しいパスへ移す。"""
    with STARS_LOCK:
        stars = load_stars(stars_path)
        changed = False
        for index, star in enumerate(stars):
            result = _star_result(star)
            path = result.get("path")
            if not isinstance(path, str) or not _is_under(path, old_key):
                continue
            new_path = new_key + path[len(old_key):]
            new_result = {**result, "path": new_path}
            if path == old_key:
                new_result["name"] = Path(new_path).name
            stars[index] = {
                **star,
                "key": f"{new_path}\n{result.get('archive_member') or ''}",
                "result": new_result,
            }
            changed = True
        if changed:
            save_stars(stars_path, stars)


def _message(error: Exception) -> str:
    """例外を画面表示用の文言にする。"""
    if isinstance(error, OSError) and error.strerror:
        return error.strerror
    return str(error)


# 状態: 実行中のファイルマネージャーの操作（削除・コピー・移動・改名・★）の数。同期はこれが0になるまで書き込みを待つ。
_OPERATION_CONDITION = threading.Condition()
_OPERATION_COUNT = 0
# 定数: 同期が台帳の書き込みのロックを待つ上限（ミリ秒）。操作の書き込み中に同期が失敗しないよう長めにする。
SYNC_BUSY_TIMEOUT_MS = 600_000


class ledger_operation:
    """ファイルマネージャーの操作の実行中を数える（操作同士は待たせない）。"""

    def __enter__(self) -> None:
        global _OPERATION_COUNT
        with _OPERATION_CONDITION:
            _OPERATION_COUNT += 1

    def __exit__(self, *exc_info) -> None:
        global _OPERATION_COUNT
        with _OPERATION_CONDITION:
            _OPERATION_COUNT -= 1
            _OPERATION_CONDITION.notify_all()


def _wait_operations() -> None:
    """実行中のファイルマネージャーの操作が終わるまで待つ（同期が書き込みを確定した合間に呼ぶ）。"""
    with _OPERATION_CONDITION:
        _OPERATION_CONDITION.wait_for(lambda: _OPERATION_COUNT == 0)


# 状態: 台帳の同期の実行状態（同時に1本だけ動かす）。
_SYNC_LOCK = threading.Lock()
_SYNC_STATE: dict = {"running": False, "registering": False, "result": None, "error": ""}


def sync_state() -> dict:
    """台帳の同期の実行状態（実行中か・直近の集計・失敗理由）を返す。"""
    with _SYNC_LOCK:
        return dict(_SYNC_STATE)


def start_sync(roots: list[Path], ledger_path: Path, rag_state_path: Path | None = None) -> dict:
    """台帳の同期を裏で始めて状態を返す。実行中なら新たに始めない。

    共有フォルダーが見つからないときは、消えたと誤判定しないよう同期せずエラーにする。
    """
    missing = [str(root) for root in roots if not root.is_dir()]
    if missing:
        raise ExplorerError("フォルダーが見つかりません: " + ", ".join(missing), 500)
    with _SYNC_LOCK:
        if not _SYNC_STATE["running"]:
            _SYNC_STATE.update(running=True, registering=False, result=None, error="")
            threading.Thread(
                target=_run_sync, args=(list(roots), ledger_path, rag_state_path), name="ledger-sync", daemon=True
            ).start()
        return dict(_SYNC_STATE)


def _run_sync(roots: list[Path], ledger_path: Path, rag_state_path: Path | None = None) -> None:
    """台帳を差分更新し、同期で変わったファイルのRAG登録結果まで状態へ残す。"""
    result, error = None, ""
    try:
        connection = file_ledger.connect(ledger_path)
        connection.execute(f"PRAGMA busy_timeout={SYNC_BUSY_TIMEOUT_MS}")
        try:
            check_modified = None
            if rag_state_path is not None:
                from file_manager.content_search import indexer as rag_indexer

                file_ledger.track_rag_changes(connection)
                check_modified = lambda name: rag_indexer.file_kind(name) is not None
            # 書き込みを確定するたびに、実行中の操作が終わるのを待って譲る。
            result = file_ledger.update_ledger(
                connection, roots, progress=lambda text: LOGGER.info("同期: %s", text), pause=_wait_operations,
                check_modified=check_modified,
            )
            pending = rag_state_path is not None and connection.execute("SELECT 1 FROM rag_pending LIMIT 1").fetchone()
        finally:
            connection.close()
        LOGGER.info("台帳の同期完了: %s", result)
        if pending:
            with _SYNC_LOCK:
                _SYNC_STATE.update(registering=True)
            try:
                result["rag"] = rag_job.start(roots, ledger_path, rag_state_path, RAG_WORKER_PATH, pending_only=True)
            except Exception as exception:  # noqa: BLE001  台帳は確定済みなので登録の失敗として返す
                LOGGER.exception("同期後のRAG登録に失敗しました")
                result["rag"] = {"error": _message(exception)}
    except Exception as exception:  # noqa: BLE001  失敗理由を画面へ返すため全例外を受ける
        LOGGER.exception("同期に失敗しました")
        error = _message(exception)
    with _SYNC_LOCK:
        _SYNC_STATE.update(running=False, registering=False, result=result, error=error)


# ===== 検索（ファイル名・内容）とRAG登録 =====

# 定数: RAGの登録状態DBの既定の場所。
DEFAULT_RAG_STATE_PATH = rag_state.DEFAULT_STATE_PATH
# 定数: 検索語の長さの上限。
MAX_QUERY_LENGTH = 200
# 定数: RAG登録プロセスのスクリプト（ファイルマネージャーを再起動しても登録が続くよう別プロセスで動かす）。
RAG_WORKER_PATH = MODULE_DIRECTORY / "rag_worker.py"


def search_scope_keys(roots: list[Path], scope: str) -> list[str]:
    """検索範囲（仮想パス、空なら全共有フォルダー）を台帳パスの一覧にする。"""
    if not scope:
        return [str(Path(root)) for root in roots]
    resolve_entry(roots, scope)  # 仮想パスの検証（ルート番号・共有フォルダー外の拒否）
    return [ledger_key(roots, scope)]


def _search_query(query: str) -> str:
    """検索語を検証する。"""
    query = query.strip()
    if not query:
        raise ExplorerError("検索語を入力してください")
    if len(query) > MAX_QUERY_LENGTH:
        raise ExplorerError(f"検索語は{MAX_QUERY_LENGTH}文字以内にしてください")
    return query


def _result_entry(roots: list[Path], key: str, is_dir: bool, mtime_ns, size, starred: dict[str, int]) -> dict | None:
    """検索結果の1行（一覧と同じ形に所在フォルダーを足したもの）を作る。共有フォルダー外ならNone。"""
    virtual_path = virtual_from_key(roots, key)
    if virtual_path is None:
        return None
    info = _entry_info(Path(key).name, virtual_path, is_dir, mtime_ns, size, None if is_dir else starred.get(key))
    info["location"] = virtual_path.rsplit("/", 1)[0]
    return info


def search_names(
    roots: list[Path], connection: sqlite3.Connection, query: str, scope: str, starred: dict[str, int]
) -> dict:
    """台帳からファイル名・フォルダー名で探し、一致範囲付きの一覧を返す。"""
    hits, truncated = rag_names.search_names(connection, search_scope_keys(roots, scope), _search_query(query))
    entries = []
    for hit in hits:
        info = _result_entry(roots, hit.path, hit.is_dir, hit.mtime_ns, hit.size, starred)
        if info is not None:
            info.update(match="name", ranges=hit.ranges)
            entries.append(info)
    return {"entries": entries, "truncated": truncated}


def content_entries(
    roots: list[Path], connection: sqlite3.Connection, results: list[dict], starred: dict[str, int]
) -> list[dict]:
    """内容検索の結果から、削除済み・登録時から変更されたファイルを除く。"""
    entries = []
    for result in results:
        row = connection.execute(
            "SELECT size, mtime_ns FROM files WHERE path = ?", (result["path"],)
        ).fetchone()
        if row != (result["size"], result["mtime_ns"]):
            continue
        info = _result_entry(roots, result["path"], False, row[1], row[0], starred)
        if info is not None:
            info.update(match="content", score=result["score"], hit=result["hit"])
            entries.append(info)
    return entries


def search_contents(
    roots: list[Path], connection: sqlite3.Connection, query: str, scope: str,
    starred: dict[str, int], rag_state_path: Path,
) -> dict:
    """文章で内容を検索する（初回はモデル・Qdrantを起動する）。"""
    from file_manager.content_search import search as rag_search

    results = rag_search.search_text(_search_query(query), search_scope_keys(roots, scope), rag_state_path)
    return {"entries": content_entries(roots, connection, results, starred)}


def search_similar(
    roots: list[Path], connection: sqlite3.Connection, virtual_path: str, scope: str,
    starred: dict[str, int], rag_state_path: Path,
) -> dict:
    """ファイルに似た内容を検索する。"""
    from file_manager.content_search import search as rag_search

    source = resolve_target(roots, virtual_path)
    if not source.is_file():
        raise ExplorerError("ファイルが見つかりません", 404)
    results = rag_search.search_similar(
        source, search_scope_keys(roots, scope), rag_state_path, _extract_comic
    )
    return {"entries": content_entries(roots, connection, results, starred)}


# 定数: 1回の見本アップロードで読み取る本文の上限（256 MiB）。
MAX_REFERENCE_BODY = 256 * 1024 * 1024


def search_by_references(
    roots: list[Path], connection: sqlite3.Connection, options: dict, uploads: list[tuple[str, bytes]],
    starred: dict[str, int], rag_state_path: Path,
) -> dict:
    """カギ・共有内・一時アップロードの見本を組み合わせて類似ファイルを検索する。"""
    from file_manager.content_search import search as rag_search
    from file_manager.content_search.indexer import file_kind

    query = options.get("q", "")
    scope = options.get("scope", "")
    reference = options.get("path", "")
    use_keys = options.get("use_keys", False)
    threshold = options.get("threshold")
    if not all(isinstance(value, str) for value in (query, scope, reference)) or not isinstance(use_keys, bool):
        raise ExplorerError("見本検索の指定が不正です")
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not 0 <= threshold <= 1:
        raise ExplorerError("しきい値は0以上1以下の数値で指定してください")
    scope_keys = search_scope_keys(roots, scope)
    query = _search_query(query) if query.strip() else ""
    sources: dict[str, Path] = {}
    for key, level in starred.items():
        if not use_keys or level != SEARCH_KEY_LEVEL or file_kind(key) is None:
            continue
        virtual = virtual_from_key(roots, key)
        if virtual is not None:
            try:
                source = resolve_target(roots, virtual)
                if source.is_file():
                    sources[key] = source
            except (ExplorerError, OSError):
                continue
    if reference:
        source = resolve_target(roots, reference)
        if not source.is_file():
            raise ExplorerError("見本ファイルが見つかりません", 404)
        if file_kind(source.name) is None:
            raise ExplorerError("見本に使えない種類のファイルです")
        sources[ledger_key(roots, reference)] = source
    if not sources and not uploads:
        raise ExplorerError("検索に使える見本ファイルがありません")

    content_matches = set()
    if query:
        content_matches = {
            ledger_key(roots, entry["path"])
            for entry in search_contents(roots, connection, query, scope, starred, rag_state_path)["entries"]
        }
    terms = rag_names.split_terms(query)

    def allow_path(path: str) -> bool:
        """見本自身を除き、検索語があれば名前か内容の一致も要求する。"""
        if path in sources:
            return False
        if not terms or path in content_matches:
            return True
        name = rag_names.quick_fold(Path(path).name)
        return all(term in name for term in terms)

    with tempfile.TemporaryDirectory(prefix="delver-reference-") as temporary:
        references = list(sources.values())
        for index, (name, data) in enumerate(uploads):
            if file_kind(name) is None:
                raise ExplorerError(f"見本に使えないファイルです: {name}")
            destination = Path(temporary) / f"{index}{Path(name).suffix.casefold()}"
            destination.write_bytes(data)
            references.append(destination)
        results = rag_search.search_references(
            references, scope_keys, rag_state_path, _extract_comic, threshold=threshold, allow_path=allow_path,
        )
    return {"entries": content_entries(roots, connection, results, starred), "references": len(references)}


def search_similar_groups(
    roots: list[Path], connection: sqlite3.Connection, folder_path: str, rag_state_path: Path,
) -> dict:
    """現在のフォルダー直下の類似グループと、一覧の照合に使うファイル情報を返す。"""
    from file_manager.content_search.grouping import registered_groups

    _resolve_folder(roots, folder_path)
    folder = ledger_key(roots, folder_path)
    prefix, upper = _under_params(folder)[1:]
    files = {
        path: (size, mtime_ns)
        for path, size, mtime_ns in connection.execute(
            "SELECT path, size, mtime_ns FROM files "
            "WHERE path >= ? AND path < ? AND instr(substr(path, ?), ?) = 0",
            (prefix, upper, len(prefix) + 1, os.sep),
        )
    }
    groups = [
        [{"path": f"{folder_path}/{Path(path).name}", "size": files[path][0], "mtime": files[path][1] / 1e9}
         for path in group]
        for group in registered_groups(files, rag_state_path)
    ]
    return {"groups": groups}


def _similar_scope_files(
    roots: list[Path], connection: sqlite3.Connection, folder_path: str, selected_paths: list[str],
    check_cancelled: Callable[[], None],
) -> dict[str, tuple[int, int]]:
    """選択範囲と配下のファイル情報を台帳から読み、重複する範囲は一度だけ検索する。"""
    from file_manager.content_search.indexer import file_kind

    files = {}
    folders: set[str] = set()
    scopes = _comparison_scope_paths(roots, folder_path, selected_paths)
    for scope in sorted(set(scopes), key=lambda item: (item.count("/"), item)):
        check_cancelled()
        entry, root, is_root = resolve_entry(roots, scope)
        if not _is_within(entry, root):
            raise ExplorerError("共有フォルダーの外は検索できません", 403)
        key = ledger_key(roots, scope)
        if any(str(parent) in folders for parent in (Path(key), *Path(key).parents)):
            continue
        if not selected_paths or is_root or entry.is_dir():
            _resolve_folder(roots, scope)
            folders.add(key)
            prefix, upper = _under_params(key)[1:]
            rows = connection.execute("SELECT path, size, mtime_ns FROM files WHERE path >= ? AND path < ?", (prefix, upper))
        else:
            rows = connection.execute("SELECT path, size, mtime_ns FROM files WHERE path = ?", (key,))
        for name, size, mtime_ns in rows:
            check_cancelled()
            if file_kind(name) in {"image", "video"} and THUMB_DIR_NAME not in Path(name).parts:
                files[name] = (size, mtime_ns)
    return files


def search_scoped_similar_groups(
    roots: list[Path], connection: sqlite3.Connection, path: str, paths: list[str],
    starred: dict[str, int], rag_state_path: Path,
    *, check_cancelled: Callable[[], None] = _ignore_comparison_cancellation,
    report_progress: Callable[[str, int, int], None] = _ignore_comparison_progress,
    threshold: float = DUPLICATE_SIMILARITY_THRESHOLD,
) -> dict:
    """共有フォルダーを横断して類似グループを比較し、最新の台帳にある行を返す。"""
    from file_manager.content_search.grouping import registered_groups

    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not 0 <= threshold <= 1:
        raise ExplorerError("しきい値は0以上1以下の数値で指定してください")
    report_progress("collect", 0, 0)
    files = _similar_scope_files(roots, connection, path, paths, check_cancelled)
    groups = []
    for group in registered_groups(
        files, rag_state_path, check_cancelled=check_cancelled, report_progress=report_progress, threshold=threshold,
    ):
        entries = []
        for key in group:
            check_cancelled()
            row = connection.execute("SELECT size, mtime_ns FROM files WHERE path = ?", (key,)).fetchone()
            if row == files[key]:
                info = _result_entry(roots, key, False, row[1], row[0], starred)
                if info is not None:
                    entries.append(info)
        if len(entries) >= 2:
            groups.append(entries)
    return {"groups": groups, "threshold": threshold}


def similar_group_entries(
    roots: list[Path], connection: sqlite3.Connection, paths: list[str], starred: dict[str, int],
) -> dict:
    """比較をやり直さず、グループ表示に残っているファイル行を台帳から更新する。"""
    entries = []
    for path in dict.fromkeys(paths):
        try:
            entry, root, is_root = resolve_entry(roots, path)
        except (ExplorerError, OSError):
            continue
        if is_root or not _is_within(entry, root):
            continue
        key = ledger_key(roots, path)
        row = connection.execute("SELECT size, mtime_ns FROM files WHERE path = ?", (key,)).fetchone()
        if row is not None:
            info = _entry_info(entry.name, path, False, row[1], row[0], starred.get(key))
            info["location"] = path.rsplit("/", 1)[0]
            entries.append(info)
    return {"entries": entries}


def rag_index_state(rag_state_path: Path) -> dict:
    """RAG登録の実行状態を返す（登録プロセスが書いた状態JSONを読む）。"""
    return rag_job.read_status(rag_state_path)


def start_rag_index(roots: list[Path], ledger_path: Path, rag_state_path: Path) -> dict:
    """RAG登録プロセスを起動して状態を返す。実行中なら新たに起動しない。"""
    if not ledger_path.is_file():
        raise ExplorerError(f"ファイル台帳が見つかりません: {ledger_path}", 500)
    return rag_job.start(list(roots), ledger_path, rag_state_path, RAG_WORKER_PATH)


# 定数: JSON応答をgzipで縮める大きさの下限（バイト）。
GZIP_MIN_BYTES = 1024 * 1024


class ExplorerRequestHandler(BaseHTTPRequestHandler):
    """ファイルマネージャー画面のHTTP要求を処理する。"""

    roots: list[Path] = []
    ledger_path: Path = DEFAULT_LEDGER_PATH
    stars_path: Path = DEFAULT_STARS_PATH
    comic_cache_path: Path = DEFAULT_COMIC_CACHE_PATH
    rag_state_path: Path | None = DEFAULT_RAG_STATE_PATH

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        """アクセスログを標準のloggingへ流す。"""
        LOGGER.info("%s %s", self.address_string(), format % args)

    def do_GET(self) -> None:
        """静的ファイル・一覧・ファイル配信を返す。"""
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        if url.path == "/api/comparisons/status":
            self._send_json(200, {"progress": _comparison_progress(_query_value(query, "id"))})
            return
        if url.path in STATIC_FILES:
            file_name, content_type = STATIC_FILES[url.path]
            body = read_ui_asset(file_name)
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if url.path.startswith(FILE_ICON_URL_PREFIX):
            name = url.path[len(FILE_ICON_URL_PREFIX):]
            icon = UI_DIRECTORY / FILE_ICON_DIR_NAME / name
            if not FILE_ICON_NAME_PATTERN.fullmatch(name) or not icon.is_file():
                self.send_error(404)
                return
            body = icon.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "private, max-age=86400")
            self.end_headers()
            self.wfile.write(body)
            return
        if url.path == "/api/sync":
            self._send_json(200, sync_state())
            return
        if url.path == "/api/rag/index":
            self._send_json(200, rag_index_state(self.rag_state_path))
            return
        if url.path == "/api/repair/batch":
            # 一括修復の進み具合（修復中のファイルごとの進み具合も含む）。
            self._send_json(200, repair_batch_state())
            return
        if url.path == "/api/split/batch":
            # 一括分割の進み具合（場面検出中のファイルごとの進み具合も含む）。
            self._send_json(200, split_batch_state())
            return
        if url.path in {"/api/search/name", "/api/search/content", "/api/search/similar", "/api/search/groups"}:
            self._handle_search(url.path, query)
            return
        try:
            if url.path in {"/api/list", "/api/stars", "/api/all"}:
                # ★の保存ファイルが読めなくても一覧は表示し、理由を添える。
                star_error = ""
                try:
                    stars = load_stars(self.stars_path)
                except RuntimeError as error:
                    stars, star_error = [], str(error)
                connection = open_ledger(self.ledger_path)
                try:
                    if url.path == "/api/list":
                        data = list_directory(
                            self.roots, connection, _query_value(query, "path"), starred_paths(stars)
                        )
                    elif url.path == "/api/all":
                        data = list_all_files(self.roots, connection, starred_paths(stars))
                    else:
                        data = list_stars(
                            self.roots, connection, stars, _star_level_query(_query_value(query, "level"))
                        )
                finally:
                    connection.close()
                if star_error:
                    data["star_error"] = star_error
                self._send_json(200, data)
                return
            if url.path == "/api/file":
                self._serve_file(resolve_target(self.roots, _query_value(query, "path")))
                return
            if url.path == "/api/thumb":
                self._serve_thumb(_query_value(query, "path"), _query_value(query, "variant"))
                return
            if url.path == "/api/thumb/detail":
                data = thumbnail_detail(self.roots, self.ledger_path, _query_value(query, "path"))
                cache_control = f"private, max-age={THUMB_CACHE_SECONDS}" if data and _query_value(query, "v") else "no-store"
                self._send_json(200, data, cache_control=cache_control)
                return
            if url.path == "/api/comic":
                directory, pages = ensure_comic(
                    self.roots, _query_value(query, "path"), self.comic_cache_path
                )
                self._send_json(200, {"pages": len(pages), "key": directory.name})
                return
            if url.path == "/api/comic/images":
                # 画像と同じフォルダーの画像の並び（★付きの情報込み）。★が読めなくても並びは返す。
                try:
                    stars = load_stars(self.stars_path)
                except RuntimeError:
                    stars = []
                connection = open_ledger(self.ledger_path)
                try:
                    images = list_sibling_images(
                        self.roots, connection, _query_value(query, "path"), starred_paths(stars)
                    )
                finally:
                    connection.close()
                self._send_json(200, {"entries": images})
                return
            if url.path == "/api/comic/image":
                self._serve_image_screen(query)
                return
            if url.path == "/api/locate":
                self._send_json(200, locate_path(self.roots, _query_value(query, "path")))
                return
            if url.path == "/api/info":
                # プレビューの情報ボタン。★の段階も添える（★を読めなければ「なし」）。
                try:
                    stars = starred_paths(load_stars(self.stars_path))
                except RuntimeError:
                    stars = {}
                connection = open_ledger(self.ledger_path)
                try:
                    data = file_info(self.roots, connection, stars, _query_value(query, "path"))
                finally:
                    connection.close()
                self._send_json(200, data)
                return
            if url.path == "/api/video/repairable":
                # 再生できなかった動画が修復で直せるか（中身がMPEG-TSか、映像がブラウザ非対応か）と、そのしかた。
                self._send_json(200, video_repair_info(self.roots, _query_value(query, "path")))
                return
            if url.path == "/api/comic/page":
                try:
                    page = int(_query_value(query, "page"))
                except ValueError as error:
                    raise ExplorerError("ページ番号が不正です") from error
                self._serve_comic_page(query, page)
                return
        except ExplorerError as error:
            self._send_json(error.status, {"error": str(error)})
            return
        except (OSError, sqlite3.Error) as error:
            self._send_json(500, {"error": _message(error)})
            return
        self.send_error(404)

    def do_POST(self) -> None:
        """削除・コピー・移動・リネーム・台帳の同期を実行する。"""
        if self.path == "/api/search/references":
            self._handle_reference_search()
            return
        if self.path in {"/api/comparisons/start", "/api/comparisons/start-with-progress", "/api/comparisons/cancel"}:
            try:
                body = self._read_json()
                if self.path != "/api/comparisons/cancel":
                    self._send_json(200, {"id": _new_comparison()})
                else:
                    ticket_id = body.get("id")
                    if not isinstance(ticket_id, str):
                        raise ExplorerError("検索IDが不正です")
                    self._send_json(200, {"accepted": _cancel_comparison(ticket_id)})
            except ExplorerError as error:
                self._send_json(error.status, {"error": str(error)})
            return
        if self.path in {"/api/search/scope-groups", "/api/search/group-entries"}:
            self._handle_group_search(refresh=self.path == "/api/search/group-entries")
            return
        if self.path == "/api/sync":
            try:
                self._send_json(200, start_sync(self.roots, self.ledger_path, self.rag_state_path))
            except ExplorerError as error:
                self._send_json(error.status, {"error": str(error)})
            return
        if self.path == "/api/rag/index":
            try:
                self._send_json(200, start_rag_index(self.roots, self.ledger_path, self.rag_state_path))
            except ExplorerError as error:
                self._send_json(error.status, {"error": str(error)})
            return
        if self.path == "/api/repair/batch":
            try:
                paths = _string_list(self._read_json().get("paths"))
                self._send_json(200, start_repair_batch(self.roots, self.ledger_path, paths))
            except ExplorerError as error:
                self._send_json(error.status, {"error": str(error)})
            return
        if self.path == "/api/split/batch":
            # pathsは選んだ項目、allなら（何も選んでいないとき）すべての共有フォルダーが対象。
            try:
                body = self._read_json()
                self._send_json(200, start_split_batch(
                    self.roots, self.ledger_path, self.stars_path, self.rag_state_path,
                    _string_list(body.get("paths")), all_roots=body.get("all") is True,
                ))
            except ExplorerError as error:
                self._send_json(error.status, {"error": str(error)})
            return
        if self.path in {"/api/duplicates/preview", "/api/duplicates/scope-preview"}:
            try:
                body = self._read_json()
                folder_path = str(body.get("path", ""))
                if self.path == "/api/duplicates/scope-preview":
                    paths = _string_list(body.get("paths"))
                elif folder_path:
                    paths = []
                else:
                    raise ExplorerError("検索対象のフォルダーを開いてください")
                ticket_id = body.get("comparison_id")
                with _comparison_checkpoint(ticket_id) as check_cancelled:
                    with closing(open_ledger(self.ledger_path)) as connection:
                        data = preview_duplicate_files(
                            self.roots, connection, folder_path, paths, check_cancelled=check_cancelled,
                            report_progress=_comparison_reporter(ticket_id),
                        )
                self._send_json(200, data)
            except _ComparisonCancelled:
                self._send_json(200, {"cancelled": True})
            except ExplorerError as error:
                self._send_json(error.status, {"error": str(error)})
            except (OSError, RuntimeError, sqlite3.Error) as error:
                self._send_json(500, {"error": _message(error)})
            return
        if self.path == "/api/open-windows":
            try:
                windows_path = open_in_windows(self.roots, str(self._read_json().get("path", "")))
                self._send_json(200, {"windows_path": windows_path})
            except ExplorerError as error:
                self._send_json(error.status, {"error": str(error)})
            except OSError as error:
                self._send_json(500, {"error": _message(error)})
            return
        if self.path not in {
            "/api/delete", "/api/duplicates/delete", "/api/paste", "/api/move", "/api/rename",
            "/api/stars", "/api/video/repair", "/api/mkdir",
        }:
            self.send_error(404)
            return
        # 操作中は同期が書き込みを待つ（同期は約0.5秒ごとに確定するので、操作の書き込みもすぐ通る）。
        with ledger_operation():
            connection = None
            try:
                body = self._read_json()
                connection = open_ledger(self.ledger_path)
                if self.path == "/api/delete":
                    results = delete_entries(
                        self.roots, connection, _string_list(body.get("paths")), self.stars_path,
                        self.rag_state_path,
                    )
                    self._send_json(200, {"results": results})
                elif self.path == "/api/duplicates/delete":
                    ticket_id = body.get("comparison_id")
                    try:
                        with _comparison_checkpoint(ticket_id, check_after=False) as check_cancelled:
                            results = delete_duplicate_files(
                                self.roots, connection, str(body.get("token", "")), self.stars_path, self.rag_state_path,
                                check_cancelled=check_cancelled, report_progress=_comparison_reporter(ticket_id),
                            )
                    except _ComparisonCancelled as error:
                        self._send_json(200, {"cancelled": True, "results": error.results or []})
                    else:
                        self._send_json(200, {"results": results})
                elif self.path == "/api/paste":
                    results = paste_entries(
                        self.roots,
                        connection,
                        _string_list(body.get("sources")),
                        str(body.get("destination", "")),
                        self.rag_state_path,
                    )
                    self._send_json(200, {"results": results})
                elif self.path == "/api/move":
                    results = move_entries(
                        self.roots,
                        connection,
                        _string_list(body.get("sources")),
                        str(body.get("destination", "")),
                        self.stars_path,
                        self.rag_state_path,
                    )
                    self._send_json(200, {"results": results})
                elif self.path == "/api/stars":
                    update_star(
                        self.roots, connection, self.stars_path,
                        str(body.get("action", "")), str(body.get("path", "")), body.get("level"),
                    )
                    self._send_json(200, {"ok": True})
                elif self.path == "/api/mkdir":
                    new_path = create_folder(
                        self.roots, connection, str(body.get("path", "")), str(body.get("name", ""))
                    )
                    self._send_json(200, {"path": new_path})
                elif self.path == "/api/video/repair":
                    repair_video(self.roots, connection, str(body.get("path", "")))
                    self._send_json(200, {"ok": True})
                else:
                    new_path = rename_entry(
                        self.roots, connection, str(body.get("path", "")), str(body.get("name", "")),
                        self.stars_path, self.rag_state_path,
                    )
                    self._send_json(200, {"path": new_path})
            except ExplorerError as error:
                self._send_json(error.status, {"error": str(error)})
            except (OSError, RuntimeError, sqlite3.Error) as error:
                self._send_json(500, {"error": _message(error)})
            finally:
                if connection is not None:
                    connection.close()

    def _handle_group_search(self, *, refresh: bool) -> None:
        """類似グループを検索する。更新時は比較を行わず、指定のファイル行だけを返す。"""
        connection = None
        try:
            body = self._read_json()
            paths = _string_list(body.get("paths"))
            if not refresh and self.rag_state_path is None:
                raise ExplorerError("内容検索は無効です", 503)
            star_error = ""
            try:
                starred = starred_paths(load_stars(self.stars_path))
            except RuntimeError as error:
                starred, star_error = {}, str(error)
            ticket_id = None if refresh else body.get("comparison_id")
            with _comparison_checkpoint(ticket_id) as check_cancelled:
                connection = open_ledger(self.ledger_path)
                if refresh:
                    data = similar_group_entries(self.roots, connection, paths, starred)
                else:
                    data = search_scoped_similar_groups(
                        self.roots, connection, str(body.get("path", "")), paths, starred, self.rag_state_path,
                        check_cancelled=check_cancelled, report_progress=_comparison_reporter(ticket_id),
                        threshold=body.get("threshold", DUPLICATE_SIMILARITY_THRESHOLD),
                    )
            if star_error:
                data["star_error"] = star_error
            self._send_json(200, data)
        except _ComparisonCancelled:
            self._send_json(200, {"cancelled": True})
        except ExplorerError as error:
            self._send_json(error.status, {"error": str(error)})
        except (OSError, sqlite3.Error) as error:
            self._send_json(500, {"error": _message(error)})
        except Exception as error:  # noqa: BLE001  Qdrantなどの失敗理由を画面に返す。
            LOGGER.exception("類似グループの取得に失敗しました")
            self._send_json(503, {"error": f"類似グループを取得できません: {_message(error)}"})
        finally:
            if connection is not None:
                connection.close()

    def _handle_search(self, path: str, query: dict) -> None:
        """ファイル名・内容・類似の検索を返す。内容検索が使えないときは理由を503で返す。"""
        star_error = ""
        try:
            stars = load_stars(self.stars_path)
        except RuntimeError as error:
            stars, star_error = [], str(error)
        starred = starred_paths(stars)
        connection = None
        try:
            connection = open_ledger(self.ledger_path)
            scope = _query_value(query, "scope")
            if path == "/api/search/name":
                data = search_names(self.roots, connection, _query_value(query, "q"), scope, starred)
            elif self.rag_state_path is None:
                raise ExplorerError("内容検索は無効です", 503)
            elif path == "/api/search/content":
                data = search_contents(
                    self.roots, connection, _query_value(query, "q"), scope, starred, self.rag_state_path
                )
            elif path == "/api/search/groups":
                data = search_similar_groups(
                    self.roots, connection, _query_value(query, "path"), self.rag_state_path,
                )
            else:
                data = search_similar(
                    self.roots, connection, _query_value(query, "path"), scope, starred, self.rag_state_path
                )
            if star_error:
                data["star_error"] = star_error
            self._send_json(200, data)
        except ExplorerError as error:
            self._send_json(error.status, {"error": str(error)})
        except (OSError, sqlite3.Error) as error:
            self._send_json(500, {"error": _message(error)})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        except Exception as error:  # noqa: BLE001  モデル・Qdrantが使えない理由を画面へ返す
            LOGGER.exception("内容検索に失敗しました")
            self._send_json(503, {"error": f"内容検索を使えません: {_message(error)}"})
        finally:
            if connection is not None:
                connection.close()

    def _handle_reference_search(self) -> None:
        """検索オプションとブラウザーからの見本を受け取り、類似結果を返す。"""
        try:
            if self.rag_state_path is None:
                raise ExplorerError("内容検索は無効です", 503)
            length = int(self.headers.get("Content-Length", "0"))
            content_type = self.headers.get("Content-Type", "")
            if length > MAX_REFERENCE_BODY:
                raise ExplorerError("見本ファイルの合計が256 MiBを超えています", 413)
            if length < 1 or not content_type.casefold().startswith("multipart/form-data;"):
                raise ExplorerError("見本ファイルを読み取れません")
            header = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("ascii")
            message = BytesParser(policy=policy.default).parsebytes(header + self.rfile.read(length))
            if not message.is_multipart() or message.defects:
                raise ExplorerError("見本ファイルの形式が不正です")
            options = None
            uploads = []
            for part in message.iter_parts():
                field = part.get_param("name", header="content-disposition")
                name = part.get_filename()
                if field == "options" and options is None:
                    options = json.loads((part.get_payload(decode=True) or b"").decode("utf-8"))
                elif field == "files" and name:
                    uploads.append((name.replace("\\", "/").rsplit("/", 1)[-1], part.get_payload(decode=True) or b""))
            if not isinstance(options, dict):
                raise ExplorerError("見本検索の設定を読み取れません")
            with closing(open_ledger(self.ledger_path)) as connection:
                data = search_by_references(
                    self.roots, connection, options, uploads, starred_paths(load_stars(self.stars_path)), self.rag_state_path,
                )
            self._send_json(200, data)
        except ExplorerError as error:
            self._send_json(error.status, {"error": str(error)})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        except Exception as error:  # noqa: BLE001  モデルやQdrantを使えない理由も返す。
            LOGGER.exception("複数の見本を使う検索に失敗しました")
            self._send_json(503, {"error": f"見本を使って検索できません: {_message(error)}"})

    def _read_json(self) -> dict:
        """JSON本文を読む。"""
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY_SIZE:
            raise ExplorerError("リクエストが大きすぎます", 413)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError as error:
            raise ExplorerError("JSONを読み取れません") from error
        if not isinstance(data, dict):
            raise ExplorerError("JSONの形式が不正です")
        return data

    def _send_json(self, status: int, payload: dict, *, cache_control: str = "no-store") -> None:
        """JSON応答を返す。大きい応答（全ファイル一覧など）は、ブラウザが対応していればgzipで縮める。"""
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        compress = len(body) > GZIP_MIN_BYTES and "gzip" in self.headers.get("Accept-Encoding", "")
        if compress:
            body = gzip.compress(body, compresslevel=5)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if compress:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        self.end_headers()
        self.wfile.write(body)

    def _serve_thumb(self, virtual_path: str, variant: str = "") -> None:
        """サムネイルを（なければ作って）返す。URLに更新日時が入るのでブラウザにキャッシュさせる。"""
        connection = None
        try:
            try:
                connection = open_ledger(self.ledger_path)
            except (ExplorerError, sqlite3.Error):
                connection = None  # 台帳がなくてもffprobeで再生時間を調べて作る
            thumb = ensure_thumb(self.roots, virtual_path, connection, variant)
        finally:
            if connection is not None:
                connection.close()
        # フォルダーのサムネイルは中身の改名などでURLが変わらないことがあるため、毎回作り直しの有無を確かめさせる。
        is_folder = thumb.suffix == ".png"
        if is_folder:
            etag = f'"{thumb.stat().st_mtime_ns}"'
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "private, no-cache")
                self.end_headers()
                return
        body = thumb.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "image/png" if is_folder else "image/jpeg")
        self.send_header("Content-Length", str(len(body)))
        if is_folder:
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "private, no-cache")
        else:
            self.send_header("Cache-Control", f"private, max-age={THUMB_CACHE_SECONDS}")
        self.end_headers()
        self.wfile.write(body)

    def _serve_image_screen(self, query: dict) -> None:
        """フォルダー内の画像の縮小版（size=screen・thumb）を返す。URLに更新日時が入るのでブラウザにキャッシュさせる。"""
        size = _query_value(query, "size")
        if size not in ("screen", "thumb"):
            raise ExplorerError("大きさの指定が不正です")
        cache_dir = self.comic_cache_path.with_name(self.comic_cache_path.name + IMAGE_SCREEN_CACHE_SUFFIX)
        image_path = image_screen(self.roots, _query_value(query, "path"), size, cache_dir)
        try:
            body = image_path.read_bytes()
        except FileNotFoundError as error:
            raise ExplorerError("画像を読めませんでした", 404) from error
        content_type, _ = mimetypes.guess_type(image_path.name)
        self.send_response(200)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", f"private, max-age={THUMB_CACHE_SECONDS}")
        self.end_headers()
        self.wfile.write(body)

    def _serve_comic_page(self, query: dict, page: int) -> None:
        """展開済みのページ画像を返す。URLに書庫の更新日時が入るのでブラウザにキャッシュさせる。

        キーがあれば一時フォルダーから直接読む（NASに触らないので速い）。展開が消えていたときだけ
        書庫のパスからNASを確認して展開し直す。
        """
        body = None
        key = _query_value(query, "key")
        if key:
            page_path = comic_page_by_key(self.comic_cache_path, key, page)
            if page_path is not None:
                try:
                    body = page_path.read_bytes()
                except FileNotFoundError:
                    body = None  # 読む直前に古い展開として消された
        if body is None:
            page_path = comic_page(self.roots, _query_value(query, "path"), page, self.comic_cache_path)
            body = page_path.read_bytes()
        # 表示用（size=screen）・ページ選択用（size=thumb）は縮小版を返す（拡大時はブラウザが元画像を別に要求する）。
        size = _query_value(query, "size")
        if size in ("screen", "thumb"):
            screen_path = (
                comic_screen_page(page_path) if size == "screen"
                else comic_screen_page(page_path, COMIC_THUMB_MAX_SIDE, COMIC_THUMB_DIR_NAME)
            )
            if screen_path != page_path:
                try:
                    body, page_path = screen_path.read_bytes(), screen_path
                except FileNotFoundError:
                    pass  # 読む直前に古い展開として消された場合は元の画像を返す
        content_type, _ = mimetypes.guess_type(page_path.name)
        self.send_response(200)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", f"private, max-age={THUMB_CACHE_SECONDS}")
        self.end_headers()
        self.wfile.write(body)

    def _serve_file(self, file_path: Path) -> None:
        """ファイルをRange対応で配信する。表示可能な種類はinline、それ以外は添付にする。"""
        if not file_path.is_file():
            raise ExplorerError("ファイルが見つかりません", 404)
        file_size = file_path.stat().st_size
        start, end = 0, file_size - 1
        range_header = self.headers.get("Range")
        if range_header:
            try:
                start, end = _parse_range(range_header, file_size)
            except ValueError:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        content_type, _ = mimetypes.guess_type(file_path.name)
        content_type = content_type or "application/octet-stream"
        if content_type == "text/plain":
            content_type = "text/plain; charset=utf-8"
        inline = content_type in INLINE_MIME_TYPES or content_type.startswith(
            INLINE_MIME_PREFIXES
        )
        content_length = max(0, end - start + 1)
        self.send_response(206 if range_header else 200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(content_length))
        self.send_header(
            "Content-Disposition",
            f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(file_path.name)}",
        )
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        if range_header:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.end_headers()
        with file_path.open("rb") as stream:
            stream.seek(start)
            remaining = content_length
            while remaining > 0:
                chunk = stream.read(min(CHUNK_SIZE, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)


def _parse_range(range_header: str, file_size: int) -> tuple[int, int]:
    """単一のbytes Range指定を（開始, 終了）に変換する。"""
    unit, range_value = range_header.split("=", 1)
    if unit != "bytes" or "," in range_value:
        raise ValueError("未対応のRange指定です")
    first_byte, last_byte = range_value.split("-", 1)
    if first_byte:
        start = int(first_byte)
        end = int(last_byte) if last_byte else file_size - 1
    else:
        suffix_length = int(last_byte)
        if suffix_length < 1:
            raise ValueError("未対応のRange指定です")
        start, end = max(file_size - suffix_length, 0), file_size - 1
    if start < 0 or start >= file_size or end < start:
        raise ValueError("Rangeがファイル範囲外です")
    return start, min(end, file_size - 1)


def _query_value(query: dict, key: str) -> str:
    """クエリ文字列から1つの値を取り出す。"""
    values = query.get(key) or [""]
    return values[0]


def _string_list(value) -> list[str]:
    """JSONの値を文字列リストとして検証する。"""
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ExplorerError("パスの一覧が不正です")
    return value


def main() -> int:
    """ファイルマネージャー画面サーバーを起動する。"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    parser = argparse.ArgumentParser(description="共有フォルダーのファイルマネージャー")
    parser.add_argument("--host", default="127.0.0.1", help="待ち受けアドレス")
    parser.add_argument("--port", type=int, default=8766, help="待ち受けポート")
    parser.add_argument(
        "--roots", type=Path, default=ROOTS_CONFIG_PATH, help="共有フォルダーを書いた環境ごとの設定（.env）"
    )
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER_PATH, help="ファイル台帳の場所")
    parser.add_argument("--stars", type=Path, default=DEFAULT_STARS_PATH, help="★の保存先（RAG検索と共有）")
    parser.add_argument(
        "--comic-cache", type=Path, default=DEFAULT_COMIC_CACHE_PATH, help="書庫を展開する一時フォルダー"
    )
    parser.add_argument(
        "--rag-state", type=Path, default=DEFAULT_RAG_STATE_PATH, help="ファイルマネージャーRAGの登録状態DB"
    )
    arguments = parser.parse_args()

    ExplorerRequestHandler.roots = load_roots(arguments.roots)
    ExplorerRequestHandler.ledger_path = arguments.ledger
    ExplorerRequestHandler.stars_path = arguments.stars
    ExplorerRequestHandler.comic_cache_path = arguments.comic_cache
    ExplorerRequestHandler.rag_state_path = arguments.rag_state
    server = ThreadingHTTPServer((arguments.host, arguments.port), ExplorerRequestHandler)
    server.daemon_threads = True
    print(f"ファイルマネージャー: http://localhost:{arguments.port}/")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
