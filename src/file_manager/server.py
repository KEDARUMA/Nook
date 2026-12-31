"""共有フォルダーを閲覧・操作するローカルWebサーバー（RAG検索とは独立）。

一覧はファイル台帳（file_ledger.sqlite3）から作り、削除・コピー・リネームは実ファイルと台帳の両方へ反映する。
"""

import argparse
import errno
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
import unicodedata
import uuid
import zipfile
from datetime import datetime
from collections.abc import Callable
from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie, CookieError
from fractions import Fraction
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

# 定数: ファイルマネージャーの配置先とPythonソースのルート。
MODULE_DIRECTORY = Path(__file__).resolve().parent
SOURCE_DIRECTORY = MODULE_DIRECTORY.parent
if str(SOURCE_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SOURCE_DIRECTORY))

from rag import env_file  # noqa: E402  環境ごとの設定（.env）
from file_manager import ledger as file_ledger  # noqa: E402  台帳の同期（update-ledger.pyと同じ処理）
from file_manager import event_trimmer  # noqa: E402  Eventトリマーの設定と編集
from file_manager import storage_connections  # noqa: E402  ストレージの追加と接続管理
from file_manager import tag_store  # noqa: E402  ファイルマネージャーとRAGで共有するタグ
from file_manager import video_motion  # noqa: E402  映像の動きの補間
from file_manager import video_split  # noqa: E402  長い動画の分割（split-long-videos.pyと同じ処理）
from rag.duplicates import DUPLICATE_SIMILARITY_THRESHOLD  # noqa: E402
# ファイルマネージャーRAGの登録状態とファイル名検索（標準ライブラリのみ。モデル・Qdrantは検索・登録時に読む）。
from file_manager.content_search import job as rag_job  # noqa: E402
from file_manager.content_search import names as rag_names  # noqa: E402
from file_manager.content_search import state as rag_state  # noqa: E402
# 定数: ルート直下に並べる共有フォルダーを書いた環境ごとの設定ファイル（Gitに含めない）。
ROOTS_CONFIG_PATH = env_file.ENV_PATH
# 定数: 一覧の取得元となるファイル台帳（scripts/update-ledger.pyが作るSQLite）。
DEFAULT_LEDGER_PATH = Path("/home/nook/runtime/file_ledger.sqlite3")
# 定数: 台帳でパスを持つテーブル（操作時に同じ変更を反映する）。
LEDGER_TABLES = ("files", "videos", "scenes", "dirs")
# 定数: 台帳のkind列を拡張子から決める対応表（file_manager.ledgerと同じ規則）。
LEDGER_KIND_BY_SUFFIX = {
    **{suffix: "video" for suffix in (".mp4", ".mov", ".mkv", ".avi", ".webm")},
    **{suffix: "image" for suffix in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")},
    **{suffix: "archive" for suffix in (".zip", ".rar", ".cbz", ".cbr")},
    ".pdf": "pdf",
    **{suffix: "ebook" for suffix in (".epub", ".azw3", ".mobi")},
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
    "/tags.js": ("tags.js", "text/javascript; charset=utf-8"),
    "/i18n.js": ("i18n.js", "text/javascript; charset=utf-8"),
    "/favicon.ico": ("favicon.ico", "image/x-icon"),
    "/nook-icon.png": ("nook-icon.png", "image/png"),
    "/nook-app-icon-180.png": ("nook-app-icon-180.png", "image/png"),
    "/nook-app-icon-192.png": ("nook-app-icon-192.png", "image/png"),
    "/nook-app-icon-512.png": ("nook-app-icon-512.png", "image/png"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json; charset=utf-8"),
    "/vendor/anvaka-panzoom.min.js": ("vendor/anvaka-panzoom.min.js", "text/javascript; charset=utf-8"),
    "/ebook-reader.css": ("ebook-reader.css", "text/css; charset=utf-8"),
    "/ebook-reader.js": ("ebook-reader.js", "text/javascript; charset=utf-8"),
    "/vendor/foliate.min.js": ("vendor/foliate.min.js", "text/javascript; charset=utf-8"),
}

# 定数: 言語設定のCookie名と、翻訳ファイルを配信できる言語。
UI_LANGUAGE_COOKIE = "nook-language"
UI_LANGUAGES = ("ja", "en", "zh-Hans", "zh-Hant", "ko", "es", "pt-BR", "fr", "de", "ru", "hi", "ar")


def read_ui_language(cookie_header: str) -> bytes:
    """端末に保存した表示言語の辞書を返す。初期値と不正な設定は日本語にする。"""
    cookie = SimpleCookie()
    try:
        cookie.load(cookie_header)
    except CookieError:
        cookie.clear()
    choice = cookie.get(UI_LANGUAGE_COOKIE)
    language = choice.value if choice is not None and choice.value in UI_LANGUAGES else "ja"
    messages = (UI_DIRECTORY / "locales" / f"{language}.json").read_text(encoding="utf-8") if language != "ja" else "{}"
    return f'globalThis.NOOK_LOCALE = "{language}";\nglobalThis.NOOK_MESSAGES = {messages};\n'.encode("utf-8")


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
# 定数: 複数のグループをまとめて共有するリクエストの上限。
SHARED_RESULT_BODY_SIZE = 64 * 1024 * 1024

# 定数: サムネイルを置く各フォルダー内のフォルダー名（台帳・RAG索引・一覧から除外する）。
THUMB_DIR_NAME = ".thumb"
# 状態: 台帳と同じローカル領域に置くサムネイルキャッシュ。起動時に設定する。
LOCAL_THUMB_CACHE: Path | None = None
# 定数: サムネイルの長辺（px）。
THUMB_MAX_SIDE = 160
# 定数: サムネイルを作る動画・画像の拡張子。
THUMB_VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".avi", ".webm"}
THUMB_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}
# 定数: 中の最初の画像をサムネイルにする書庫の拡張子。
THUMB_ARCHIVE_SUFFIXES = {".zip", ".rar", ".7z", ".cbz", ".cbr"}
# 定数: 先頭ページや表紙をサムネイルにする文書形式。
THUMB_EBOOK_SUFFIXES = {".epub", ".azw3", ".mobi"}
THUMB_DOCUMENT_SUFFIXES = THUMB_EBOOK_SUFFIXES | {".pdf"}
THUMB_FILE_SUFFIXES = THUMB_VIDEO_SUFFIXES | THUMB_IMAGE_SUFFIXES | THUMB_ARCHIVE_SUFFIXES | THUMB_DOCUMENT_SUFFIXES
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
COMIC_ARCHIVE_SUFFIXES = THUMB_ARCHIVE_SUFFIXES
# 定数: ZIPとして直接読める書庫と、ページ拡大時のPDF画像の最大辺。
ZIP_COMIC_SUFFIXES = {".zip", ".cbz"}
PDF_VIEW_MAX_SIDE = 3200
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
    """設定ファイルからファイルマネージャーの共有ルートを読む。"""
    roots = env_file.explorer_roots(config_path)
    if not roots and not env_file.storage_entries(config_path):
        raise SystemExit(f"ストレージの接続先が設定されていません: {config_path}")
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
    return _resolve_inside_root(entry, root_real)


def _resolve_inside_root(entry: Path, root_real: Path) -> Path:
    """項目のシンボリックリンクが共有内を指していることを確認する。"""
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


def _trash_keys(connection: sqlite3.Connection) -> set[str]:
    """削除マークを読み出す。旧台帳ではゴミ箱は空。"""
    if not connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'trash'").fetchone():
        return set()
    return {row[0] for row in connection.execute("SELECT path FROM main.trash")}


def _in_trash(path: str, keys: set[str]) -> bool:
    """マークした項目と、マークしたフォルダーの配下を区別なく隠す。"""
    while keys and path:
        if path in keys:
            return True
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return False


def open_visible_ledger(ledger_path: Path, *, previewing: str = "") -> sqlite3.Connection:
    """表示・検索にだけ可視行のビューを使い、台帳の同期や登録は元の行を扱う。"""
    connection = open_ledger(ledger_path)
    try:
        keys = _trash_keys(connection)
        if previewing:
            keys = {key for key in keys if previewing != key and not previewing.startswith(key + os.sep)}
        if keys:
            connection.create_function("nook_visible", 1, lambda path: not _in_trash(path, keys), deterministic=True)
            for table in ("files", "dirs"):
                connection.execute(f"CREATE TEMP VIEW {table} AS SELECT * FROM main.{table} WHERE nook_visible(path)")
        return connection
    except (OSError, sqlite3.Error):
        connection.close()
        raise


def _require_visible(roots: list[Path], connection: sqlite3.Connection, path: str) -> None:
    """ゴミ箱にある項目を通常の操作や検索の見本として扱わない。"""
    if path and _in_trash(ledger_key(roots, path), _trash_keys(connection)):
        raise ExplorerError("項目はゴミ箱にあります", 404)


def _require_trash_preview(roots: list[Path], connection: sqlite3.Connection, path: str, identity: str) -> str:
    """一覧のマークIDと同じゴミ箱の項目だけを読み取り表示できるようにする。"""
    key = ledger_key(roots, path)
    if connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'trash'").fetchone() and connection.execute(
        "SELECT 1 FROM trash WHERE id = ? AND path = ? AND virtual_path = ?", (identity, key, path),
    ).fetchone():
        return key
    raise ExplorerError("ゴミ箱の項目が見つかりません", 404)


def _under_condition() -> str:
    """指定パス自身とその配下に絞るSQL条件（主キーの範囲検索になる）。"""
    # 区切り文字の次の文字を上限にすると、「key＋区切り」で始まるパスだけが範囲に入る。
    return "(path = ? OR (path >= ? AND path < ?))"


def _under_params(key: str) -> tuple[str, str, str]:
    """_under_conditionへ渡す値を作る。"""
    return key, key + os.sep, key + _AFTER_SEP


def _kind_label(name: str, is_dir: bool) -> str:
    """「拡張子」列の表示名（拡張子の大文字、フォルダーは「フォルダー」）を返す。"""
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


def _root_has_subfolders(connection: sqlite3.Connection, key: str) -> bool:
    """直下の可視フォルダーか、直下のフォルダーを示すファイル行があるか調べる。"""
    _, start, end = _under_params(key)
    thumb = start + THUMB_DIR_NAME
    if connection.execute(
        "SELECT 1 FROM dirs WHERE path >= ? AND path < ? AND path <> ? "
        "AND instr(substr(path, ?), ?) = 0 LIMIT 1",
        (start, end, thumb, len(start) + 1, os.sep),
    ).fetchone():
        return True
    return connection.execute(
        "SELECT 1 FROM files WHERE path >= ? AND path < ? "
        "AND (path < ? OR path >= ?) AND instr(substr(path, ?), ?) > 0 LIMIT 1",
        (start, end, thumb + os.sep, thumb + _AFTER_SEP, len(start) + 1, os.sep),
    ).fetchone() is not None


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
            try:
                info["available"] = root.is_dir()
            except OSError:
                info["available"] = False
            info["has_subfolders"] = info["available"] and _root_has_subfolders(connection, key)
            entries.append(info)
        return {"path": "", "entries": entries}

    parts = split_virtual_path(virtual_path)
    resolve_entry(roots, virtual_path)  # 仮想パスの検証（ルート番号・共有フォルダー外の拒否）
    key = ledger_key(roots, virtual_path)
    prefix = key + os.sep
    folders: dict[str, int] = {}
    expandable_folders: set[str] = set()
    files: list[dict] = []
    rows = connection.execute(
        "SELECT path, size, mtime_ns FROM files WHERE path >= ? AND path < ? ORDER BY path",
        (prefix, key + _AFTER_SEP),
    )
    for path, size, mtime_ns in rows:
        rest = path[len(prefix):]
        name, separator, remainder = rest.partition(os.sep)
        if name == THUMB_DIR_NAME:
            continue  # サムネイル置き場は表示しない
        if separator:
            # 配下にファイルがあるフォルダー。更新日時は配下の最新値。
            folders[name] = max(folders.get(name, 0), mtime_ns)
            child, nested, _ = remainder.partition(os.sep)
            if nested and child != THUMB_DIR_NAME:
                expandable_folders.add(name)
        else:
            files.append(
                _entry_info(name, f"{virtual_path}/{name}", False, mtime_ns, size, starred.get(path))
            )
    # 同期で記録したフォルダーのうち直下のもの。中にファイルがない（空の）フォルダーも出し、日時はフォルダー自身のもの。
    dir_rows = connection.execute(
        "SELECT path, mtime_ns FROM dirs WHERE path >= ? AND path < ?", (prefix, key + _AFTER_SEP)
    )
    for path, mtime_ns in dir_rows:
        name, separator, remainder = path[len(prefix):].partition(os.sep)
        if name == THUMB_DIR_NAME:
            continue
        if separator:
            if remainder != THUMB_DIR_NAME and os.sep not in remainder:
                expandable_folders.add(name)
            continue
        if name in folders:
            continue
        # 読めなかったフォルダーの印（負の値）は日時なしにする。
        folders[name] = mtime_ns if mtime_ns >= 0 else None
    known_dir = connection.execute("SELECT 1 FROM dirs WHERE path = ?", (key,)).fetchone() is not None
    if not folders and not files and len(parts) > 1 and not known_dir:
        raise ExplorerError("フォルダーが見つかりません", 404)
    entries = []
    for name, mtime_ns in folders.items():
        info = _entry_info(name, f"{virtual_path}/{name}", True, mtime_ns, None)
        info["has_subfolders"] = name in expandable_folders
        entries.append(info)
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
        if file_ledger.path_missing(str(real_path) + path[len(key):]):
            for table in LEDGER_TABLES:
                connection.execute(f"DELETE FROM {table} WHERE path = ?", (path,))
    dir_rows = connection.execute(
        f"SELECT path FROM dirs WHERE {_under_condition()}", _under_params(key)
    ).fetchall()
    for (path,) in dir_rows:
        if file_ledger.path_missing(str(real_path) + path[len(key):]):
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
    page_grids = [thumb_path(entry, f"{variant}-pages") for variant in THUMB_GRID_VARIANTS]
    return (
        paths + [thumb_path(entry, variant, "png") for variant in THUMB_GRID_VARIANTS]
        + [thumb_path(entry, variant, "svg") for variant in ("", *THUMB_GRID_VARIANTS)]
    ) + page_grids


def local_thumb_cache(config_path: Path, ledger_path: Path) -> Path | None:
    """ローカルキャッシュの置き場を返す。旧形式の設定も読み込む。"""
    enabled = env_file.load_env(config_path).get("LOCAL_THUMBNAIL_CACHE", True)
    if isinstance(enabled, str) and config_path.suffix.casefold() != ".json":
        enabled = {"true": True, "false": False}.get(enabled.casefold())
    if not isinstance(enabled, bool):
        raise ValueError("LOCAL_THUMBNAIL_CACHE には true または false を指定してください")
    return ledger_path.with_suffix(".thumbnails") if enabled else None


def _thumb_digest(value: str) -> str:
    """台帳パスや更新情報を、ファイル名に使える形に変える。"""
    return hashlib.sha256(value.encode("utf-8", "surrogateescape")).hexdigest()[:32]


def _local_thumb_dir(cache: Path, key: str) -> Path:
    """台帳パスの階層を保ち、フォルダーの改名・移動を配下の画像にも反映できるようにする。"""
    return cache.joinpath(*(_thumb_digest(part) for part in Path(key).parts))


def _local_thumb_prefix(variant: str, suffix: str, size: int, mtime_ns: int) -> str:
    """表示形式と元ファイルの更新情報で保存名を区別する。"""
    return f"{variant or 'single'}-{suffix[1:]}-{size}-{mtime_ns}"


def _follow_local_thumbs(key: str, new_key: str | None = None) -> None:
    """台帳の削除・改名・移動をローカルのキャッシュにも反映する。"""
    if LOCAL_THUMB_CACHE is None or key == new_key:
        return
    try:
        cache = LOCAL_THUMB_CACHE.resolve()
        old = _local_thumb_dir(cache, key)
        if not old.is_dir() or not old.resolve().is_relative_to(cache):
            return
        if new_key is not None:
            new = _local_thumb_dir(cache, new_key)
            if not new.exists() and new.resolve().is_relative_to(cache):
                new.parent.mkdir(parents=True, exist_ok=True)
                old.rename(new)
                return
        shutil.rmtree(old)
    except OSError:
        LOGGER.exception("ローカルのサムネイルを更新できませんでした: %s", key)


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


def _write_document_thumb(source: Path, output: Path, side: int, columns: int = 1) -> str:
    """PDFの先頭ページか電子書籍の表紙を描画する。表紙のない本は冒頭の文字を使う。"""
    from html import escape
    from textwrap import wrap
    from PIL import Image

    suffix = source.suffix.casefold()
    if suffix == ".pdf":
        from rag.pdf import PDF_RENDER_LOCK, open_pdf, pdf_page_jpeg

        with open_pdf(source) as document:
            with PDF_RENDER_LOCK:
                total = len(document)
            if not total:
                raise ExplorerError("PDFにページがありません", 404)
            if columns == 1:
                output.write_bytes(pdf_page_jpeg(document, 0, side))
            else:
                pages = []
                for index in _spread_indexes(total, columns * columns):
                    data = pdf_page_jpeg(document, index, side // columns)
                    with Image.open(io.BytesIO(data)) as page:
                        pages.append(page.copy())
                _tile_images(pages, columns, side).save(output, "JPEG", quality=THUMB_GRID_QUALITY)
        return "jpg"
    from rag.ebook import epub_preview, mobi_preview

    cover, title, excerpt = (epub_preview if suffix == ".epub" else mobi_preview)(source)
    if cover:
        with Image.open(io.BytesIO(cover)) as image:
            image.thumbnail((side, side))
            image.convert("RGB").save(output, "JPEG", quality=THUMB_GRID_QUALITY)
        return "jpg"
    headings = wrap(" ".join(title.split()), width=11)[:3]
    lines = wrap(" ".join(excerpt.split()), width=14)[:7]
    heading_rows = "".join(
        f'<text x="14" y="{29 + index * 16}" font-size="12" font-weight="bold">{escape(line)}</text>'
        for index, line in enumerate(headings)
    )
    body_rows = "".join(
        f'<text x="14" y="{91 + index * 14}" font-size="9">{escape(line)}</text>'
        for index, line in enumerate(lines)
    )
    output.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="160" height="210" viewBox="0 0 160 210">'
        '<rect width="160" height="210" fill="#f5eedc"/><path d="M14 76H146" stroke="#b2a28b"/>'
        f'<g font-family="serif" fill="#272018">{heading_rows}{body_rows}</g></svg>',
        encoding="utf-8",
    )
    return "svg"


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


def _local_folder_thumb(
    cache: Path, roots: list[Path], virtual_path: str, variant: str, children: list[dict]
) -> Path:
    """子の台帳情報と、後から生成された画像をフォルダー画像の保存名に反映する。"""
    versions = []
    directory = _local_thumb_dir(cache, ledger_key(roots, virtual_path))
    for child in children:
        cached_at = None
        if not child["is_dir"] and Path(child["name"]).suffix.casefold() in THUMB_FILE_SUFFIXES:
            child_cache = _local_thumb_dir(cache, ledger_key(roots, child["path"]))
            try:
                cached_at = child_cache.stat().st_mtime_ns
            except FileNotFoundError:
                pass
        versions.append((child["name"], child["is_dir"], child["mtime"], child["size"], cached_at))
    return directory / f"{variant}-{_thumb_digest(json.dumps(versions))}.png"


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
    if LOCAL_THUMB_CACHE is None:
        thumb = thumb_path(entry, variant, "png")
        source_stat = source.stat()
        # 中の.thumbが新しくなったときも作り直す。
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
    if LOCAL_THUMB_CACHE is not None:
        thumb = _local_folder_thumb(LOCAL_THUMB_CACHE, roots, virtual_path, variant, children)
        if thumb.is_file():
            return thumb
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
        if not child["is_dir"] and suffix in THUMB_FILE_SUFFIXES:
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
    if LOCAL_THUMB_CACHE is not None:
        # 合成の途中で生成した子の画像も保存名に反映する。
        thumb = _local_folder_thumb(LOCAL_THUMB_CACHE, roots, virtual_path, variant, children)
    thumb.parent.mkdir(parents=LOCAL_THUMB_CACHE is not None, exist_ok=True)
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
    if source.suffix.casefold() in ZIP_COMIC_SUFFIXES:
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
    entry, root, _ = resolve_entry(roots, virtual_path)
    source = _resolve_inside_root(entry, root)
    suffix = source.suffix.casefold()
    # PDFのグリッドは、以前の表紙1枚のキャッシュと別名で保存する。
    cache_variant = f"{variant}-pages" if suffix == ".pdf" and variant else variant
    key = ledger_key(roots, virtual_path)
    cache = LOCAL_THUMB_CACHE
    directory = _local_thumb_dir(cache, key) if cache is not None else None
    extensions = ("jpg", "svg") if suffix in THUMB_EBOOK_SUFFIXES else ("jpg",)
    if directory is not None and source == entry and suffix in THUMB_FILE_SUFFIXES and connection is not None:
        row = connection.execute("SELECT size, mtime_ns FROM files WHERE path = ?", (key,)).fetchone()
        if row is not None:
            prefix = _local_thumb_prefix(cache_variant, suffix, *row)
            for extension in extensions:
                cached = directory / f"{prefix}.{extension}"
                if cached.is_file():
                    return cached

    try:
        source_stat = source.stat()
    except (FileNotFoundError, NotADirectoryError) as error:
        raise ExplorerError("サムネイルを作れない項目です", 404) from error
    # フォルダーはグリッド表示のときだけ、中身を並べた1枚を作る。
    if variant and stat.S_ISDIR(source_stat.st_mode):
        return ensure_folder_thumb(roots, virtual_path, connection, variant)
    if suffix not in THUMB_FILE_SUFFIXES or not stat.S_ISREG(source_stat.st_mode):
        raise ExplorerError("サムネイルを作れない項目です", 404)
    if directory is not None:
        prefix = _local_thumb_prefix(cache_variant, suffix, source_stat.st_size, source_stat.st_mtime_ns)
        if source != entry:
            prefix += "-" + _thumb_digest(str(source))

    def output_path(extension: str) -> Path:
        """この元ファイルの表示形式に対応する保存先を返す。"""
        if directory is not None:
            return directory / f"{prefix}.{extension}"
        return thumb_path(entry, cache_variant, extension)

    def cached_thumb() -> Path | None:
        """生成済みの形式を探し、従来形式では画像の日時も照合する。"""
        for extension in extensions:
            candidate = output_path(extension)
            fresh = candidate.is_file() if directory is not None else _thumb_is_fresh(candidate, source_stat)
            if fresh:
                return candidate
        return None

    thumb = cached_thumb()
    if thumb is not None:
        return thumb
    with THUMB_SEMAPHORE:
        # 待っている間に他の要求が作った場合はそれを使う。
        thumb = cached_thumb()
        if thumb is not None:
            return thumb
        thumb = output_path("jpg")
        duration = (
            _video_duration(connection, key, source)
            if suffix in THUMB_VIDEO_SUFFIXES else 0.0
        )
        thumb.parent.mkdir(parents=directory is not None, exist_ok=True)
        temporary = thumb.with_name(f"{thumb.name}.{uuid.uuid4().hex}.tmp.jpg")
        try:
            if suffix in THUMB_DOCUMENT_SUFFIXES:
                columns, side = THUMB_GRID_VARIANTS.get(variant, (1, THUMB_MAX_SIDE))
                extension = _write_document_thumb(source, temporary, side, columns)
                thumb = output_path(extension)
            elif variant:
                _write_grid_thumb(source, temporary, duration, variant)
            else:
                _write_thumb(source, temporary, duration)
            if directory is not None and not _repair_source_unchanged(source, source_stat):
                raise ExplorerError("元ファイルが更新されたためサムネイルを作り直してください", 409)
            temporary.replace(thumb)
        except (
            OSError, ValueError, RuntimeError, NotImplementedError, SyntaxError,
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


def _zip_page_order(info: zipfile.ZipInfo):
    """ZIP内の画像をファイル名の自然順に並べるキーを返す。"""
    return natural_key(_zip_member_name(info))


def _extract_comic(source: Path, output: Path) -> list[str]:
    """書庫の画像を名前の自然順に連番（0000.jpgなど）で展開し、ページ一覧を書いて返す。"""
    output.mkdir(parents=True)
    pages: list[str] = []
    if source.suffix.casefold() in ZIP_COMIC_SUFFIXES:
        with zipfile.ZipFile(source) as archive:
            members = sorted(
                (
                    info for info in archive.infolist()
                    if not info.is_dir() and _is_image_name(info.filename)
                ),
                key=_zip_page_order,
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


def pdf_comic_info(source: Path) -> int:
    """PDFを展開せず、ページ数を返す。"""
    from rag.pdf import PDF_RENDER_LOCK, open_pdf

    if not source.is_file():
        raise ExplorerError("PDFが見つかりません", 404)
    try:
        with open_pdf(source) as document, PDF_RENDER_LOCK:
            count = len(document)
    except ValueError as error:
        raise ExplorerError(str(error), 422) from error
    if not count:
        raise ExplorerError("PDFにページがありません", 422)
    return count


def pdf_comic_page(source: Path, page: int, size: str, cache_dir: Path) -> bytes:
    """PDFの指定ページだけを描画し、原本の更新とサイズごとにキャッシュする。"""
    from rag.pdf import PDF_RENDER_LOCK, open_pdf, pdf_page_jpeg

    if not source.is_file():
        raise ExplorerError("PDFが見つかりません", 404)
    max_side = {"screen": COMIC_SCREEN_MAX_SIDE, "thumb": COMIC_THUMB_MAX_SIDE}.get(size, PDF_VIEW_MAX_SIDE)
    directory = cache_dir / comic_cache_key(source, source.stat())
    target = directory / f"pdf-{page}-{max_side}.jpg"
    with COMIC_LOCK:
        if target.is_file():
            os.utime(directory)
            return target.read_bytes()
    try:
        with open_pdf(source) as document, PDF_RENDER_LOCK:
            if not 0 <= page < len(document):
                raise ExplorerError("ページがありません", 404)
            body = pdf_page_jpeg(document, page, max_side)
    except ValueError as error:
        raise ExplorerError(str(error), 422) from error
    with COMIC_LOCK:
        directory.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        os.utime(directory)
        _evict_comics(cache_dir, COMIC_CACHE_KEEP)
    return body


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
    report_progress: Callable[[int], None] | None = None,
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
                            lambda path: file_ledger.path_missing(str(entry) + path[len(key):]),
                        )
                    except (OSError, RuntimeError):
                        LOGGER.exception("途中まで削除した項目の★を更新できませんでした: %s", key)
                raise
            ledger_delete(connection, key)
            connection.commit()
            _follow_local_thumbs(key)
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
        if report_progress is not None:
            report_progress(len(results))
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
    *, report_progress: Callable[[int], None] | None = None,
) -> list[dict]:
    """コピー元を宛先フォルダーへ複製して台帳（とRAGの登録状態）へ追加し、1件ごとの結果を返す。"""
    if not destination:
        raise ExplorerError("ルートにはコピーできません", 403)
    destination_dir = resolve_target(roots, destination)
    if not destination_dir.is_dir():
        raise ExplorerError("宛先フォルダーが見つかりません", 404)
    _require_visible(roots, connection, destination)
    trashed = _trash_keys(connection)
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
            if _in_trash(source_key, trashed):
                raise ExplorerError("項目はゴミ箱にあります", 404)

            def ignore_trash(directory: str, names: list[str]) -> list[str]:
                """フォルダーを複製するとき、ゴミ箱の項目が複製先で復活しないようにする。"""
                parent = Path(source_key) / Path(directory).relative_to(source)
                return [name for name in names if _in_trash(str(parent / name), trashed)]
            try:
                if source.is_dir() and not source.is_symlink():
                    _copy_tree_lenient(str(source), str(target), ignore=ignore_trash if trashed else None)
                else:
                    _copy_file_lenient(str(source), str(target), follow_symlinks=False)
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
            _follow_local_thumbs(target_key)
            results.append({"path": virtual_path, "ok": True, "name": name})
        except (ExplorerError, OSError, shutil.Error, sqlite3.Error) as error:
            connection.rollback()
            results.append({"path": virtual_path, "ok": False, "error": _message(error)})
        if report_progress is not None:
            report_progress(len(results))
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
    if _s3_path(Path(dst)):
        if not follow_symlinks and Path(src).is_symlink():
            raise OSError(errno.EOPNOTSUPP, "S3にはシンボリックリンクを作成できません")
        with open(src, "rb") as source, open(dst, "xb") as target:
            shutil.copyfileobj(source, target, CHUNK_SIZE)
    else:
        shutil.copyfile(src, dst, follow_symlinks=follow_symlinks)
    try:
        shutil.copystat(src, dst, follow_symlinks=follow_symlinks)
    except OSError:
        pass
    return dst


def _copy_tree_lenient(src: str, dst: str, *, ignore: Callable[[str, list[str]], list[str]] | None = None) -> None:
    """フォルダーを丸ごとコピーする。日時・属性の失敗は無視し、中身のコピー失敗だけを例外にする。"""
    os.mkdir(dst)
    with os.scandir(src) as entries:
        children = list(entries)
        ignored = set(ignore(src, [entry.name for entry in children])) if ignore else set()
        for entry in children:
            if entry.name in ignored:
                continue
            target = os.path.join(dst, entry.name)
            if entry.is_symlink():
                os.symlink(os.readlink(entry.path), target)
            elif entry.is_dir():
                _copy_tree_lenient(entry.path, target, ignore=ignore)
            else:
                _copy_file_lenient(entry.path, target)
    try:
        shutil.copystat(src, dst)
    except OSError:
        pass


def _same_device(source: Path, destination_dir: Path) -> bool:
    """移動元の親フォルダーと宛先の実パスが同じドライブ（同じマウント）にあるか。"""
    return os.stat(source.parent).st_dev == os.stat(destination_dir).st_dev


def _s3_path(path: Path) -> bool:
    """指定パスがS3接続の配下かを判定する。"""
    storage = ExplorerRequestHandler.storage
    return storage is not None and any(path.is_relative_to(root) for root in storage.remote_roots())


def _record_move(connection, source_key: str, target: Path, target_key: str, remote: bool) -> None:
    """移動先の更新日時が変わるS3だけ、実際の属性で台帳を更新する。"""
    if not remote:
        ledger_rename(connection, source_key, target_key)
        return
    file_ledger.track_rag_changes(connection)
    ledger_add_copy(connection, source_key, target, target_key)
    ledger_delete(connection, source_key)


def _follow_move(rag_state_path, connection, source_key: str, target_key: str, remote: bool) -> None:
    """移動後の属性に合わせて検索登録を引き継ぐ。"""
    def follow(rag):
        """S3の移動は新しい属性で登録し、元のパスを外す。"""
        if remote:
            rag_state.copy_prefix(rag, source_key, target_key, connection)
            rag_state.delete_under(rag, source_key)
        else:
            rag_state.rename_prefix(rag, source_key, target_key)

    rag_follow(rag_state_path, follow)


def _move_path(source: Path, target: Path) -> None:
    """先に実パスのドライブを確かめ、同じなら名前の付け替え、違う（共有をまたぐ）ならコピーしてから元を削除する。

    同じドライブで付け替えに失敗した場合はコピーへ切り替えず、そのまま例外にする。
    shutil.moveは日時・属性のコピー失敗（共有フォルダーのEPERM）でも止まり、元を残したまま複製ができてしまうため自前で行う。
    """
    if _same_device(source, target.parent):
        os.rename(source, target)
        return
    if _s3_path(source):
        backend, key = ExplorerRequestHandler.storage.remote(source)
        is_directory = source.is_dir()
        versions = backend.snapshot(key, is_directory)
        if is_directory:
            _copy_tree_lenient(str(source), str(target))
        else:
            with source.open("rb") as reader, target.open("xb") as writer:
                shutil.copyfileobj(reader, writer, CHUNK_SIZE)
        backend.remove_snapshot(key, is_directory, versions)
        return
    if source.is_symlink() or not source.is_dir():
        _copy_file_lenient(str(source), str(target), follow_symlinks=False)
        os.unlink(source)
    else:
        _copy_tree_lenient(str(source), str(target))
        shutil.rmtree(source)


def _restore_move_path(source: Path, target: Path) -> None:
    """元の名前を確保してから移動を戻し、すでにできた別の項目には触れない。"""
    is_dir = source.is_dir() and not source.is_symlink()
    if _s3_path(source) or _s3_path(target):
        if target.exists() or target.is_symlink():
            raise FileExistsError(errno.EEXIST, str(target))
        _move_path(source, target)
        return
    if _same_device(source, target.parent):
        if is_dir:
            target.mkdir()
        else:
            target.touch(exist_ok=False)
        try:
            os.rename(source, target)
        except OSError:
            if is_dir:
                target.rmdir()
            else:
                target.unlink()
            raise
    elif is_dir:
        _copy_tree_lenient(str(source), str(target))
        shutil.rmtree(source)
    elif source.is_symlink():
        target.symlink_to(os.readlink(source))
        source.unlink()
    else:
        with source.open("rb") as reader, target.open("xb") as output:
            shutil.copyfileobj(reader, output, CHUNK_SIZE)
        try:
            shutil.copystat(source, target)
        except OSError:
            pass
        source.unlink()


def move_entries(
    roots: list[Path],
    connection: sqlite3.Connection,
    sources: list[str],
    destination: str,
    stars_path: Path | None = None,
    rag_state_path: Path | None = None,
    *, report_progress: Callable[[int], None] | None = None, exact_name: str | None = None,
) -> list[dict]:
    """項目を宛先フォルダーへ移動して台帳・★・サムネイル（とRAGの登録状態）も引き継ぎ、1件ごとの結果を返す。

    同じ共有内は名前の付け替え、共有をまたぐ場合はコピーしてから元を削除する（shutil.move）。
    """
    if not destination:
        raise ExplorerError("ルートには移動できません", 403)
    destination_dir = resolve_target(roots, destination)
    if not destination_dir.is_dir():
        raise ExplorerError("宛先フォルダーが見つかりません", 404)
    _require_visible(roots, connection, destination)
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
            if exact_name is None:
                name = available_name(destination_dir, source.name)
            else:
                _check_new_name(exact_name)
                name = exact_name
            target = destination_dir / name
            if exact_name is not None and os.path.lexists(target):
                raise ExplorerError("元の場所に同じ名前の項目があります", 409)
            new_virtual = f"{destination}/{name}"
            source_key = ledger_key(roots, virtual_path)
            target_key = ledger_key(roots, new_virtual)
            _require_visible(roots, connection, virtual_path)
            marked = _marks_to_relocate(connection, source, source_key)
            try:
                if exact_name is None:
                    _move_path(source, target)
                else:
                    _restore_move_path(source, target)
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
            remote = _s3_path(source) or _s3_path(target)
            _record_move(connection, source_key, target, target_key, remote)
            _relocate_marks(connection, marked, target, target_key, new_virtual)
            connection.commit()
            _follow_move(rag_state_path, connection, source_key, target_key, remote)
            # 親の.thumbにある自分のサムネイル（フォルダーはグリッド用）も移す。
            _move_thumb(source, target)
            _follow_local_thumbs(source_key, target_key)
            if stars_path is not None:
                try:
                    stars_rename(stars_path, source_key, target_key)
                except (OSError, RuntimeError) as error:
                    raise ExplorerError(f"移動しましたが、★を更新できませんでした: {error}", 500) from error
            results.append({"path": virtual_path, "ok": True, "name": name, "new_path": new_virtual})
        except (ExplorerError, OSError, shutil.Error, sqlite3.Error) as error:
            connection.rollback()
            results.append({"path": virtual_path, "ok": False, "error": _message(error)})
        if report_progress is not None:
            report_progress(len(results))
    return results


# 状態: 実行中の移動・削除・コピーの進捗をリクエストごとに保持する。
_FILE_OPERATION_PROGRESS: dict[str, tuple[int, int]] = {}
_FILE_OPERATION_PROGRESS_LOCK = threading.Lock()


@contextmanager
def _track_file_operation(progress_id: str | None, total: int):
    """処理中だけ進捗を公開し、完了または失敗時に破棄する。"""
    if progress_id is None:
        yield None
        return
    if not isinstance(progress_id, str) or not re.fullmatch(r"[0-9a-f]{32}", progress_id):
        raise ExplorerError("進捗IDが不正です")
    with _FILE_OPERATION_PROGRESS_LOCK:
        if progress_id in _FILE_OPERATION_PROGRESS:
            raise ExplorerError("同じ進捗IDで処理を実行中です", 409)
        _FILE_OPERATION_PROGRESS[progress_id] = (0, total)

    def report(done: int) -> None:
        """確定した件数を進捗に反映する。"""
        with _FILE_OPERATION_PROGRESS_LOCK:
            _FILE_OPERATION_PROGRESS[progress_id] = (done, total)

    try:
        yield report
    finally:
        with _FILE_OPERATION_PROGRESS_LOCK:
            del _FILE_OPERATION_PROGRESS[progress_id]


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


def _drop_receipts(connection: sqlite3.Connection) -> None:
    """外部ドロップで作成したファイルと、その時点の状態を台帳に保持する。"""
    connection.execute(
        "CREATE TABLE IF NOT EXISTS drop_receipts ("
        "path TEXT PRIMARY KEY, batch TEXT NOT NULL, virtual_path TEXT NOT NULL, stamp TEXT NOT NULL)"
    )
    connection.execute("CREATE INDEX IF NOT EXISTS drop_receipts_batch ON drop_receipts(batch)")


def _drop_batch(value: str) -> str:
    """ブラウザーが発行した外部ドロップ識別子を検証する。"""
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ExplorerError("追加操作のIDが不正です")
    return value


def _drop_stamp(info: os.stat_result) -> str:
    """コピーの公開後にファイルが入れ替わったり編集されたりしていないか確認する印。"""
    return json.dumps((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))


# 状態: 外部ドロップの公開と取り消しで、同じ名前を同時に操作しないためのロック。
_DROP_FILES_LOCK = threading.Lock()


def _publish_dropped_file(temporary: Path, folder: Path, name: str) -> Path:
    """受信済みファイルを空き名で公開する。ハードリンク不可の共有では排他的にコピーする。"""
    while True:
        target = folder / available_name(folder, name)
        try:
            try:
                os.link(temporary, target)
            except OSError as error:
                if error.errno not in {errno.EPERM, errno.EOPNOTSUPP, errno.ENOSYS, errno.EXDEV, errno.EMLINK}:
                    raise
                with temporary.open("rb") as source, target.open("xb") as output:
                    try:
                        shutil.copyfileobj(source, output, CHUNK_SIZE)
                        output.flush()
                    except OSError:
                        target.unlink(missing_ok=True)
                        raise
            return target
        except FileExistsError:
            continue


def save_dropped_file(
    roots: list[Path], ledger_path: Path, destination: str, name: str, batch: str, stream, length: int,
    *, track_rag: bool,
) -> dict:
    """ドロップした1ファイルを受信し、完了したら台帳と取り消し記録を一緒に確定する。"""
    batch = _drop_batch(batch)
    checked_name = _check_new_name(name)
    if len(name) > 255 or any(ord(char) < 32 for char in name) or checked_name.casefold() == THUMB_DIR_NAME:
        raise ExplorerError("使用できない名前です")
    if length < 0:
        raise ExplorerError("ファイルサイズが不正です")
    if THUMB_DIR_NAME in split_virtual_path(destination):
        raise ExplorerError("このフォルダーには追加できません", 403)
    folder = _resolve_folder(roots, destination)
    staging = folder / THUMB_DIR_NAME
    staging.mkdir(exist_ok=True)
    if staging.is_symlink():
        raise ExplorerError("追加用の一時ファイルを作れません", 403)
    temporary = staging / f".drop-{uuid.uuid4().hex}.tmp"
    try:
        with temporary.open("xb") as output:
            while length:
                chunk = stream.read(min(length, CHUNK_SIZE))
                if not chunk:
                    raise ExplorerError("ファイルの受信が途中で終わりました")
                output.write(chunk)
                length -= len(chunk)
        kind = file_ledger.file_kind(Path(name))
        video = None
        if kind == "video":
            try:
                video = file_ledger.probe_video(temporary)
            except (OSError, ValueError) as error:
                video = {"error": _message(error)}
        with _DROP_FILES_LOCK, closing(open_ledger(ledger_path)) as connection:
            _require_visible(roots, connection, destination)
            _drop_receipts(connection)
            if track_rag:
                file_ledger.track_rag_changes(connection)
            target = _publish_dropped_file(temporary, folder, name)
            try:
                temporary.unlink()
                info = target.lstat()
                virtual = f"{destination}/{target.name}"
                key = ledger_key(roots, virtual)
                now = datetime.now(timezone.utc).isoformat(timespec="seconds")
                # 外部からの追加で同じ名前の古い台帳行が残っている場合は差し替える。
                ledger_delete(connection, key)
                connection.execute(
                    "INSERT INTO files (path, size, mtime_ns, kind, scanned_at) VALUES (?, ?, ?, ?, ?)",
                    (key, info.st_size, info.st_mtime_ns, kind, now),
                )
                if video is not None:
                    connection.execute(
                        "INSERT INTO videos (path, size, mtime_ns, duration, fps, width, height, codec, error)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (key, info.st_size, info.st_mtime_ns, video.get("duration"), video.get("fps"),
                         video.get("width"), video.get("height"), video.get("codec"), video.get("error")),
                    )
                connection.execute(
                    "INSERT OR REPLACE INTO drop_receipts VALUES (?, ?, ?, ?)",
                    (key, batch, virtual, _drop_stamp(info)),
                )
                connection.commit()
            except (OSError, sqlite3.Error):
                target.unlink(missing_ok=True)
                raise
    finally:
        temporary.unlink(missing_ok=True)
    return {"path": virtual, "warning": video.get("error") if video is not None else None}


def _drop_rows(connection: sqlite3.Connection, batch: str) -> list[tuple[str, str, str]]:
    """指定した追加操作で実際に保存された項目だけを読み出す。"""
    _drop_receipts(connection)
    return connection.execute(
        "SELECT path, virtual_path, stamp FROM drop_receipts WHERE batch = ? ORDER BY path",
        (_drop_batch(batch),),
    ).fetchall()


def _unchanged_drop(roots: list[Path], key: str, virtual: str, stamp: str) -> Path:
    """取り消しや登録の直前に、同じファイルが残っていることを確認する。"""
    entry, _, _ = resolve_entry(roots, virtual)
    if ledger_key(roots, virtual) != key or _drop_stamp(entry.lstat()) != stamp:
        raise ExplorerError("追加後にファイルが変更されました", 409)
    return entry


def index_dropped_files(
    roots: list[Path], ledger_path: Path, state_path: Path | None, batch: str, progress_id: str | None,
) -> dict:
    """追加したファイルだけを対象に、既存の検索登録処理を実行する。"""
    from file_manager.content_search import indexer

    with closing(open_ledger(ledger_path)) as connection:
        rows = _drop_rows(connection, batch)
    supported = {key: (path, stamp) for key, path, stamp in rows if indexer.file_kind(path) is not None}
    errors = []
    registered = 0
    if supported and state_path is None:
        errors = [{"path": path, "error": "内容検索は無効です"} for path, _ in supported.values()]
    elif supported:
        with _track_file_operation(progress_id, len(supported)) as report:
            lock = rag_job._try_lock(rag_job.lock_path(state_path), wait=True)
            try:
                keys = set()
                for key, (path, stamp) in supported.items():
                    try:
                        _unchanged_drop(roots, key, path, stamp)
                    except (ExplorerError, OSError) as error:
                        errors.append({"path": path, "error": _message(error)})
                    else:
                        keys.add(key)
                if keys:
                    def count(values: dict) -> None:
                        """登録済み件数を追加処理のスピナーへ渡す。"""
                        if report:
                            report(values["done"] + len(supported) - len(keys))

                    result = indexer.run_index(
                        roots, ledger_path, state_path, _extract_comic, count, pending_only=True,
                        only_paths=keys, purge_orphans=False,
                    )
                    errors.extend({"path": supported[item["path"]][0], "error": item["error"]} for item in result["errors"])
                    failed = {item["path"] for item in result["errors"]}
                    with closing(rag_state.connect(state_path)) as connection:
                        for key in keys - failed:
                            if connection.execute("SELECT 1 FROM files WHERE path = ?", (key,)).fetchone():
                                registered += 1
                            else:
                                errors.append({"path": supported[key][0], "error": "検索に登録できませんでした"})
            except Exception as error:  # noqa: BLE001  追加済みのファイルは残し、登録できなかった理由を返す。
                LOGGER.exception("追加したファイルを検索に登録できませんでした")
                registered = 0
                errors = [{"path": path, "error": _message(error)} for path, _ in supported.values()]
            finally:
                os.close(lock)
    return {"added": len(rows), "registered": registered, "unsupported": len(rows) - len(supported), "errors": errors}


def undo_dropped_files(
    roots: list[Path], connection: sqlite3.Connection, batch: str, stars_path: Path, state_path: Path | None,
) -> dict:
    """変更されていない追加ファイルを削除し、台帳と検索登録から外す。"""
    rows = _drop_rows(connection, batch)
    if state_path is not None and rows:
        file_ledger.track_rag_changes(connection)
    results = []
    for key, virtual, stamp in rows:
        def remove(entry: Path, path: str) -> None:
            """取り消し時点で受信時と同じファイルだけを消す。"""
            try:
                _unchanged_drop(roots, key, path, stamp).unlink()
            except FileNotFoundError:
                pass  # 以前の取り消しでファイルだけ消えた場合も台帳と検索登録を片付ける。

        result, = delete_entries(roots, connection, [virtual], stars_path, remove_entry=remove)
        if result["ok"] and state_path is not None:
            try:
                with closing(rag_state.connect(state_path)) as rag:
                    rag_state.delete_under(rag, key)
                    rag.commit()
            except (OSError, sqlite3.Error) as error:
                result = {"path": virtual, "ok": False, "error": f"検索登録を取り消せませんでした: {_message(error)}"}
        results.append(result)
        if result["ok"]:
            if state_path is not None:
                connection.execute("DELETE FROM rag_pending WHERE path = ?", (key,))
            connection.execute("DELETE FROM drop_receipts WHERE path = ? AND batch = ?", (key, batch))
            connection.commit()
    return {"results": results, "remaining": sum(not item["ok"] for item in results)}


def _prepare_trash(connection: sqlite3.Connection) -> None:
    """削除マークとコピー・移動の取り消し記録を台帳に用意する。"""
    connection.execute(
        "CREATE TABLE IF NOT EXISTS trash (path TEXT PRIMARY KEY, id TEXT UNIQUE NOT NULL, "
        "batch TEXT NOT NULL, virtual_path TEXT NOT NULL, stamp TEXT NOT NULL, marked_at INTEGER NOT NULL)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS transfer_undo (batch TEXT NOT NULL, position INTEGER NOT NULL, "
        "mode TEXT NOT NULL, original TEXT NOT NULL, target TEXT NOT NULL, target_key TEXT NOT NULL, stamp TEXT NOT NULL, "
        "PRIMARY KEY (batch, position))"
    )


def _operation_stamp(path: Path, *, check_ctime: bool = True) -> str:
    """ファイルの状態、またはサムネイルを除いたフォルダー配下の状態を記録する。"""
    def file_version(info: os.stat_result):
        """ゴミ箱では別のハードリンクの削除に伴うctimeの更新を許容する。"""
        if check_ctime:
            return _drop_stamp(info)
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)

    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode):
        return json.dumps(file_version(info))
    digest = hashlib.sha256()

    def fail(error: OSError) -> None:
        """状態を読めない項目を黙って飛ばさない。"""
        raise error

    for directory, directories, files in os.walk(path, onerror=fail):
        directories[:] = sorted(name for name in directories if name != THUMB_DIR_NAME)
        for name in sorted(directories + files):
            child = Path(directory) / name
            record = child.lstat()
            # サムネイル生成に伴うフォルダーの時刻変化は、利用者の編集には当たらない。
            version = (record.st_dev, record.st_ino) if stat.S_ISDIR(record.st_mode) else file_version(record)
            digest.update(json.dumps((str(child.relative_to(path)), version)).encode("utf-8"))
    return json.dumps((info.st_dev, info.st_ino, digest.hexdigest()))


def _trash_remote(path: Path):
    """共有設定を使ってS3のゴミ箱対象と実際のキーを取得する。"""
    return ExplorerRequestHandler.storage.remote(path) if _s3_path(path) else None


def _trash_stamp(path: Path) -> str:
    """S3はオブジェクトの版、ほかの接続先はファイル属性を記録する。"""
    remote = _trash_remote(path)
    if remote is None:
        return _operation_stamp(path, check_ctime=False)
    storage, name = remote
    versions = storage.trash_versions(name)
    if not versions:
        raise ExplorerError("項目が見つかりません", 404)
    return json.dumps({"s3": storage.trash_scope(), "objects": versions}, sort_keys=True)


def _marks_to_relocate(connection: sqlite3.Connection, source: Path, key: str) -> list[tuple[str, str, bool]]:
    """移動・改名するフォルダー配下のマークと、移動前に変更されていなかった項目を控える。"""
    if not _trash_keys(connection):
        return []
    prefix = key + os.sep
    rows = connection.execute(
        "SELECT id, path, stamp FROM trash WHERE path >= ? AND path < ?", (prefix, key + _AFTER_SEP),
    )
    marks = []
    for identity, child, stamp in rows:
        relative = child[len(prefix):]
        try:
            current = _trash_stamp(source / relative) == stamp
        except (ExplorerError, OSError):
            current = False
        marks.append((identity, relative, current))
    return marks


def _relocate_marks(
    connection: sqlite3.Connection, marks: list[tuple[str, str, bool]], target: Path, key: str, virtual: str,
) -> None:
    """フォルダーの移動先でも削除マークを有効にし、変更済みの印はそのまま保護する。"""
    for identity, relative, current in marks:
        stamp = ""
        if current:
            try:
                stamp = _trash_stamp(target / relative)
            except (ExplorerError, OSError):
                pass
        connection.execute(
            "UPDATE trash SET path = ?, virtual_path = ?, stamp = ? WHERE id = ?",
            (os.path.join(key, relative), f"{virtual}/{Path(relative).as_posix()}", stamp, identity),
        )


def trash_entries(roots: list[Path], connection: sqlite3.Connection) -> list[dict]:
    """ゴミ箱の項目を通常の一覧と同じ形式で返す。"""
    _prepare_trash(connection)
    entries = []
    rows = connection.execute(
        "SELECT t.path, t.id, t.virtual_path, t.marked_at, f.size, f.mtime_ns, d.mtime_ns "
        "FROM trash AS t LEFT JOIN main.files AS f ON f.path = t.path "
        "LEFT JOIN main.dirs AS d ON d.path = t.path ORDER BY t.marked_at DESC, t.path"
    )
    for key, identity, virtual, marked_at, size, file_mtime, dir_mtime in rows:
        if _saved_result_ledger_key(roots, virtual) != key:
            continue
        is_dir = dir_mtime is not None
        mtime = dir_mtime if is_dir else file_mtime
        if mtime is None:
            try:
                entry, _, _ = resolve_entry(roots, virtual)
                info = entry.lstat()
                is_dir, mtime, size = stat.S_ISDIR(info.st_mode), info.st_mtime_ns, info.st_size
            except (ExplorerError, OSError):
                pass
        entry = _entry_info(Path(virtual).name, virtual, is_dir, mtime, size)
        entry.update(id=identity, marked_at=marked_at, location=virtual.rsplit("/", 1)[0])
        entries.append(entry)
    return entries


def _invalidate_trash_thumbnail(roots: list[Path], virtual: str) -> None:
    """親フォルダーのサムネイルから、削除・復元された項目の古いコマを除く。"""
    try:
        entry, root, _ = resolve_entry(roots, virtual)
        if entry.parent == root:
            return  # 共有フォルダー自体のサムネイルは作らない。
        for variant in THUMB_GRID_VARIANTS:
            thumb_path(entry.parent, variant, "png").unlink(missing_ok=True)
    except (ExplorerError, OSError) as error:
        LOGGER.warning("ゴミ箱操作後のサムネイル更新に失敗しました: %s: %s", virtual, error)


def restore_trash(roots: list[Path], connection: sqlite3.Connection, ids: list[str]) -> dict:
    """選択された削除マークを外す。親も選択されていれば先に親を復元する。"""
    _prepare_trash(connection)
    selected = set(ids)
    rows = [row for row in connection.execute("SELECT path, id, virtual_path, batch FROM trash ORDER BY path")
            if row[1] in selected]
    keys = _trash_keys(connection)
    results = []
    batches = set()
    for key, identity, virtual, batch in rows:
        try:
            entry, _, is_root = resolve_entry(roots, virtual)
            if is_root or ledger_key(roots, virtual) != key or not os.path.lexists(entry):
                raise ExplorerError("元の場所に項目が見つかりません", 404)
            if _in_trash(os.path.dirname(key), keys):
                raise ExplorerError("親フォルダーも先に復元してください", 409)
            connection.execute("DELETE FROM trash WHERE id = ?", (identity,))
            connection.commit()
            keys.remove(key)
            batches.add(batch)
            _invalidate_trash_thumbnail(roots, virtual)
            results.append({"id": identity, "path": virtual, "ok": True})
        except (ExplorerError, OSError, sqlite3.Error) as error:
            connection.rollback()
            results.append({"id": identity, "path": virtual, "ok": False, "error": _message(error)})
        selected.remove(identity)
    results.extend({"id": identity, "ok": False, "error": "ゴミ箱の項目が見つかりません"} for identity in selected)
    cleared = [batch for batch in batches if not connection.execute("SELECT 1 FROM trash WHERE batch = ?", (batch,)).fetchone()]
    return {"results": results, "cleared_batches": cleared}


def mark_trash(
    roots: list[Path], connection: sqlite3.Connection, paths: list[str], batch: str,
    report_progress: Callable[[int], None] | None = None,
) -> list[dict]:
    """元の実体と登録済みベクトルを残し、Nookから隠すマークだけを作る。"""
    _prepare_trash(connection)
    keys = _trash_keys(connection)
    results = []
    for path in dict.fromkeys(paths):
        try:
            entry, _, is_root = resolve_entry(roots, path)
            if is_root:
                raise ExplorerError("共有フォルダー自体は削除できません", 403)
            key = ledger_key(roots, path)
            if _in_trash(key, keys):
                raise ExplorerError("項目は既にゴミ箱にあります", 409)
            connection.execute(
                "INSERT INTO trash VALUES (?, ?, ?, ?, ?, ?)",
                (key, uuid.uuid4().hex, batch, path, _trash_stamp(entry), time.time_ns()),
            )
            connection.commit()
            keys.add(key)
            _invalidate_trash_thumbnail(roots, path)
            results.append({"path": path, "ok": True})
        except (ExplorerError, OSError, sqlite3.Error) as error:
            connection.rollback()
            results.append({"path": path, "ok": False, "error": _message(error)})
        if report_progress is not None:
            report_progress(len(results))
    return results


def _verify_operation_target(
    roots: list[Path], path: str, key: str, stamp: str, *, allow_missing: bool = False, check_ctime: bool = True,
) -> Path:
    """別のファイルへ置き換わった項目を誤って削除・移動しない。"""
    entry, _, is_root = resolve_entry(roots, path)
    if is_root or ledger_key(roots, path) != key:
        raise ExplorerError("項目の場所が変更されました", 409)
    try:
        if not stamp or _operation_stamp(entry, check_ctime=check_ctime) != stamp:
            raise ExplorerError("操作後に項目が変更されました", 409)
    except FileNotFoundError:
        if not allow_missing:
            raise
    return entry


def _remove_trashed_s3(storage, name: str, stamp: str) -> None:
    """旧形式では既存オブジェクトを保護し、版を記録した項目だけを削除する。"""
    if not stamp.startswith("{"):
        if storage.trash_versions(name):
            raise ExplorerError("S3の項目を復元し、もう一度ゴミ箱に入れてください", 409)
        return
    saved = json.loads(stamp)
    if saved.get("s3") != storage.trash_scope():
        raise ExplorerError("項目の場所が変更されました", 409)
    versions = saved.get("objects")
    if not isinstance(versions, dict) or not versions:
        raise ExplorerError("操作後に項目が変更されました", 409)
    storage.remove_trash_versions(name, versions)


def empty_trash(
    roots: list[Path], connection: sqlite3.Connection, ids: list[str], stars_path: Path, state_path: Path | None,
    report_progress: Callable[[int], None] | None,
) -> list[dict]:
    """確認画面に出したマークだけを完全削除する。"""
    _prepare_trash(connection)
    selected = set(ids)
    rows = [
        row for row in connection.execute("SELECT path, id, virtual_path, stamp FROM trash ORDER BY path")
        if row[1] in selected
    ]
    results = []
    removed = set()
    for key, identity, path, stamp in rows:
        def remove(entry: Path, virtual: str) -> None:
            """ゴミ箱に入れたときと同じ実体だけを消す。"""
            remote = _trash_remote(entry)
            if remote is not None:
                if ledger_key(roots, virtual) != key:
                    raise ExplorerError("項目の場所が変更されました", 409)
                _remove_trashed_s3(*remote, stamp)
                return
            _verify_operation_target(roots, virtual, key, stamp, allow_missing=True, check_ctime=False)
            if os.path.lexists(entry):
                _remove(entry)

        if _in_trash(key, removed):
            result = {"path": path, "ok": True}
        else:
            result, = delete_entries(roots, connection, [path], stars_path, state_path, remove_entry=remove)
        if result["ok"]:
            connection.execute(f"DELETE FROM trash WHERE {_under_condition()}", _under_params(key))
            connection.commit()
            removed.add(key)
        results.append(result)
        if report_progress is not None:
            report_progress(len(results))
    return results


def _record_transfer_undo(
    roots: list[Path], connection: sqlite3.Connection, batch: str, mode: str, destination: str, results: list[dict],
) -> bool:
    """成功したコピー・移動の宛先と、戻すべき元のパスを記録する。"""
    _prepare_trash(connection)
    saved = False
    for position, result in enumerate(results):
        if not result["ok"]:
            continue
        target = result.get("new_path") or f"{destination}/{result['name']}"
        try:
            entry, _, _ = resolve_entry(roots, target)
            stamp = _operation_stamp(entry)
        except (ExplorerError, OSError) as error:
            LOGGER.warning("取り消しのための項目の状態を取得できませんでした: %s: %s", target, error)
            # 状態を確かめられない項目は、取り消し時に理由を出す。
            stamp = ""
        connection.execute(
            "INSERT INTO transfer_undo VALUES (?, ?, ?, ?, ?, ?, ?)",
            (batch, position, mode, result["path"], target, ledger_key(roots, target), stamp),
        )
        saved = True
    connection.commit()
    return saved


def undo_file_action(
    roots: list[Path], connection: sqlite3.Connection, batch: str, mode: str,
    stars_path: Path, state_path: Path | None,
) -> dict:
    """直前の一組の操作を、項目ごとに安全に取り消す。"""
    if mode == "upload":
        return undo_dropped_files(roots, connection, batch, stars_path, state_path)
    _prepare_trash(connection)
    if mode == "delete":
        rows = connection.execute("SELECT virtual_path FROM trash WHERE batch = ?", (batch,)).fetchall()
        connection.execute("DELETE FROM trash WHERE batch = ?", (batch,))
        connection.commit()
        for path, in rows:
            _invalidate_trash_thumbnail(roots, path)
        return {"results": [{"path": path, "ok": True} for path, in rows], "remaining": 0}
    rows = connection.execute(
        "SELECT position, original, target, target_key, stamp FROM transfer_undo "
        "WHERE batch = ? AND mode = ? ORDER BY position DESC", (batch, mode),
    ).fetchall()
    results = []
    for position, original, target, key, stamp in rows:
        try:
            _verify_operation_target(roots, target, key, stamp)
            if mode == "copy":
                result, = delete_entries(roots, connection, [target], stars_path, state_path)
            else:
                parent, name = original.rsplit("/", 1)
                result, = move_entries(
                    roots, connection, [target], parent, stars_path, state_path, exact_name=name,
                )
            ok = result["ok"]
            results.append({"path": original if mode == "move" else target, "ok": ok,
                            "error": result.get("error"), "removed": target if ok else None})
            if ok:
                connection.execute("DELETE FROM transfer_undo WHERE batch = ? AND position = ?", (batch, position))
                connection.commit()
        except (ExplorerError, OSError, sqlite3.Error) as error:
            results.append({"path": target, "ok": False, "error": _message(error)})
    return {"results": results, "remaining": sum(not item["ok"] for item in results)}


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
    trash_batch: str | None,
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
            if trash_batch is not None:
                _require_visible(roots, connection, file.virtual_path)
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
        if trash_batch is None:
            entry.unlink()
            if info.st_nlink > 1:
                removed_links.add(identity)

    for target in targets:
        check_cancelled()
        if trash_batch is None:
            yield from delete_entries(roots, connection, [target], stars_path, rag_state_path, remove_entry=remove_duplicate)
        else:
            try:
                remove_duplicate(expected[target].path, target)
                yield from mark_trash(roots, connection, [target], trash_batch)
            except (ExplorerError, OSError) as error:
                yield {"path": target, "ok": False, "error": _message(error)}


def delete_duplicate_files(
    roots: list[Path], connection: sqlite3.Connection, token: str,
    stars_path: Path | None = None, rag_state_path: Path | None = None,
    *, check_cancelled: Callable[[], None] = _ignore_comparison_cancellation,
    report_progress: Callable[[str, int, int], None] = _ignore_comparison_progress,
    trash_batch: str | None = None,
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
            for result in _delete_duplicate_group(roots, connection, group, stars_path, rag_state_path, check_cancelled, trash_batch):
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
    _require_visible(roots, connection, virtual_path)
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
    new_virtual = f"{parent_virtual}/{new_name}"
    old_key, new_key = ledger_key(roots, virtual_path), ledger_key(roots, new_virtual)
    marked = _marks_to_relocate(connection, entry, old_key)
    remote = _s3_path(entry)
    entry.rename(target)
    # 中の.thumbはフォルダーごと移る。親の.thumbにある自分のサムネイル（フォルダーはグリッド用）を改名する。
    _rename_thumb(entry, target)
    try:
        _record_move(connection, old_key, target, new_key, remote)
        _relocate_marks(connection, marked, target, new_key, new_virtual)
        connection.commit()
    except sqlite3.Error as error:
        connection.rollback()
        raise ExplorerError(f"名前は変更しましたが、台帳を更新できませんでした: {error}", 500) from error
    _follow_move(rag_state_path, connection, old_key, new_key, remote)
    _follow_local_thumbs(old_key, new_key)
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


# 定数: フレーム時刻補正の候補にする一般的なフレームレート。
REPAIR_FRAME_RATES = tuple(map(Fraction, ("24000/1001", "24", "25", "30000/1001", "30", "50", "60000/1001", "60")))
# 定数: 補正後に照合する音声トラックの項目。
REPAIR_AUDIO_FIELDS = ("codec_name", "sample_rate", "channels", "nb_frames", "start_time", "duration")


@dataclass(frozen=True, slots=True)
class RepairAudioTail:
    """MP4詰め直し時に保つ音声トラック末尾のパケット情報。"""

    index: int
    packet_count: int
    delay: int
    seek_seconds: float
    packet: tuple[int, int]


@dataclass(frozen=True, slots=True)
class FrameTimingRepair:
    """元の映像のコマ数・補正先のレートと、照合用の音声・ファイル情報。"""

    rate: Fraction
    frame_count: int
    audio: tuple[tuple, ...]
    source_stat: os.stat_result
    motion_regions: tuple[tuple[int, int, int], ...] = ()
    movie_timescale: int | None = None
    audio_tails: tuple[RepairAudioTail, ...] = ()


def _probe_streams(path: Path, options: list[str] | None = None) -> list[dict]:
    """映像・音声トラックの形式と時刻情報を取得する。"""
    try:
        completed = subprocess.run(
            ["ffprobe", "-v", "error", *(options or []), "-show_entries",
             "stream=codec_type,codec_name,pix_fmt,field_order,width,height,r_frame_rate,"
             "time_base,nb_frames,duration,duration_ts,start_time,start_pts,sample_rate,channels",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=THUMB_COMMAND_TIMEOUT, check=False,
        )
        return json.loads(completed.stdout).get("streams", [])
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def _stream_codecs(streams: list[dict]) -> tuple[str, list[str]]:
    """最初の映像と全音声のコーデックを返す。"""
    videos = [str(stream.get("codec_name", "")) for stream in streams if stream.get("codec_type") == "video"]
    audios = [str(stream.get("codec_name", "")) for stream in streams if stream.get("codec_type") == "audio"]
    return (videos[0] if videos else ""), audios


def _probe_codecs(path: Path, options: list[str] | None = None) -> tuple[str, list[str]]:
    """ファイルの映像と音声のコーデックを返す。"""
    return _stream_codecs(_probe_streams(path, options))


def _repair_audio_signature(streams: list[dict]) -> tuple[tuple, ...]:
    """コピー前後の音声を照合するため、全音声トラックの属性を順に返す。"""
    return tuple(tuple(stream.get(field) for field in REPAIR_AUDIO_FIELDS)
                 for stream in streams if stream.get("codec_type") == "audio")


def _video_pts(path: Path, time_base: Fraction) -> tuple[list[float], int]:
    """表示時刻と、映像の前後で再生対象外になったパケット数を返す。"""
    try:
        completed = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts,flags",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=REPAIR_COMMAND_TIMEOUT, check=True,
        )
        packets = json.loads(completed.stdout).get("packets", [])
        points = []
        discarded = []
        for packet in packets:
            pts = int(packet["pts"])
            if "D" in packet["flags"]:
                discarded.append(pts * float(time_base))
            else:
                points.append(pts * float(time_base))
        points.sort()
        if not points or any(points[0] <= point <= points[-1] for point in discarded):
            return [], 0
        return points, len(discarded)
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        return [], 0


def _frame_timing_repair(
    target: Path, streams: list[dict], source_stat: os.stat_result, *, motion: bool = False,
) -> FrameTimingRepair | None:
    """短い間隔で追いつくパターンが繰り返される動画を補正対象にする。"""
    videos = [stream for stream in streams if stream.get("codec_type") == "video"]
    if len(videos) != 1:
        return None
    video = videos[0]
    if (video.get("codec_name") != "h264" or video.get("pix_fmt") != "yuv420p"
            or video.get("field_order") != "progressive"):
        return None
    try:
        if video["width"] % 2 or video["height"] % 2:
            return None
        count = int(video["nb_frames"])
        duration = Fraction(video["duration"])
        time_base = Fraction(video["time_base"])
        reported_rate = Fraction(video["r_frame_rate"])
        start = Fraction(video["start_time"])
    except (KeyError, ValueError, ZeroDivisionError):
        return None
    if count <= 0 or duration <= 0 or time_base <= 0 or start != 0:
        return None
    rate = min(REPAIR_FRAME_RATES, key=lambda candidate: abs(count - duration * candidate))
    if abs(count - duration * rate) > 1:
        return None
    if reported_rate < rate * Fraction(5, 4):
        if motion and reported_rate == rate == 30:
            return _motion_repair(target, streams, source_stat, rate, time_base, count)
        return None
    pts, discarded = _video_pts(target, time_base)
    if not pts or discarded > 3 or len(pts) + discarded != count or pts[0] != 0:
        return None
    interval = float(1 / rate)
    gaps = [right - left for left, right in zip(pts, pts[1:])]
    if min(gaps, default=0) <= 0 or any(abs(point - i * interval) > 4 * interval for i, point in enumerate(pts)):
        return None
    if sum(abs(gap - interval) <= interval / 10 for gap in gaps) < len(gaps) * 0.75:
        return None
    pauses = [pts[i] for i, gap in enumerate(gaps) if gap >= 2 * interval]
    if len(pauses) < 3:
        return None
    periods = [right - left for left, right in zip(pauses, pauses[1:])]
    periodic = max(periods) - min(periods) <= 2.5 * interval
    if not periodic and not _repeated_compensated_pauses(pts, gaps, interval):
        return None
    return FrameTimingRepair(rate, len(pts), _repair_audio_signature(streams), source_stat)


def _repeated_compensated_pauses(pts: list[float], gaps: list[float], interval: float) -> bool:
    """発生間隔が違っても、約4コマ分の停滞の前後で追いつくパターンを検出する。"""
    # 長い間隔の前後8コマで、余分に空いた時間を短い間隔が埋めているかを調べる。
    window = 8
    peaks = [i for i, gap in enumerate(gaps) if abs(gap - 4 * interval) <= interval / 10
             and window <= i < len(gaps) - window]
    if len(peaks) < 5:
        return False
    duration = (2 * window + 1) * interval
    recovered = sum(
        abs(pts[i + window + 1] - pts[i - window] - duration) <= interval for i in peaks
    )
    return recovered >= 0.8 * len(peaks)


def _motion_repair(
    target: Path, streams: list[dict], source_stat: os.stat_result, rate: Fraction, time_base: Fraction, count: int,
) -> FrameTimingRepair | None:
    """等間隔の30fps動画で、動きの偏りを補間できる区間を調べる。"""
    try:
        # MP4の既定の時間単位では、音声の開始時刻が丸められることがある。
        timescale = math.lcm(1000, 30, *(int(stream["sample_rate"]) for stream in streams
                                         if stream.get("codec_type") == "audio"))
    except (KeyError, ValueError):
        return None
    if not 0 < timescale <= 2**31 - 1:
        return None
    points, discarded = _video_pts(target, time_base)
    if discarded or len(points) != count or any(
        abs(point - index / 30) > float(time_base) for index, point in enumerate(points)
    ):
        return None
    deltas = video_motion.read_frame_motion(target, REPAIR_COMMAND_TIMEOUT)
    if len(deltas) != count:
        return None
    regions = video_motion.motion_regions(deltas)
    if not regions:
        return None
    audio_tails = _motion_audio_tails(target, streams)
    return FrameTimingRepair(rate, count, _repair_audio_signature(streams), source_stat, regions, timescale, audio_tails)


def _repair_audio_last_packet(path: Path, index: int, seek_seconds: float) -> tuple[int, int] | None:
    """音声の最終パケットの時刻と長さを読む。"""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", f"a:{index}", "-read_intervals", f"{seek_seconds:.6f}%",
             "-show_entries", "packet=pts,duration", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=THUMB_COMMAND_TIMEOUT, check=True,
        )
        packet = json.loads(result.stdout)["packets"][-1]
        return int(packet["pts"]), int(packet["duration"])
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
        return None


def _motion_audio_tails(target: Path, streams: list[dict]) -> tuple[RepairAudioTail, ...]:
    """開始が遅れ、末尾を編集リストで切っているAACの長さを保つ条件を調べる。"""
    result = []
    for index, stream in enumerate(item for item in streams if item.get("codec_type") == "audio"):
        try:
            if stream.get("codec_name") != "aac":
                continue
            delay = int(stream["start_pts"])
            duration = int(stream["duration_ts"])
            packet_count = int(stream["nb_frames"])
            time_base = Fraction(stream["time_base"])
        except (KeyError, ValueError, ZeroDivisionError):
            continue
        if delay <= 0 or packet_count <= 0:
            continue
        seek_seconds = max(0.0, float((duration + delay) * time_base) - 2)
        packet = _repair_audio_last_packet(target, index, seek_seconds)
        # 最後のパケットの終了時刻が、開始ずれを含む長さに一致する編集リストだけを補正する。
        if packet and sum(packet) == duration:
            result.append(RepairAudioTail(index, packet_count, delay, seek_seconds, packet))
    return tuple(result)


def _repair_plan(target: Path, *, motion: bool = False) -> tuple[str, str, list[str], FrameTimingRepair | None]:
    """拡張子と動画の中身から修復の種類・コーデック・時刻補正の条件を返す。"""
    if target.suffix.casefold() not in REPAIR_VIDEO_SUFFIXES or not target.is_file():
        return "", "", [], None
    source_stat = target.stat()
    format_name = _probe_format(target)[0]
    # TSは先頭に映像の情報がないことがあるので多めに読んで調べる。
    options = REPAIR_PROBE_OPTIONS if format_name == "mpegts" else None
    streams = _probe_streams(target, options)
    video_codec, audio_codecs = _stream_codecs(streams)
    if video_codec and video_codec not in BROWSER_VIDEO_CODECS:
        return "transcode", video_codec, audio_codecs, None
    if format_name == "mpegts":
        return "remux", video_codec, audio_codecs, None
    timing = _frame_timing_repair(target, streams, source_stat, motion=motion) if "mp4" in format_name.split(",") else None
    kind = ""
    if timing:
        kind = "motion" if timing.motion_regions else "retime"
    return kind, video_codec, audio_codecs, timing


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
    if target.suffix.casefold() in ZIP_COMIC_SUFFIXES:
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


def video_repair_info(roots: list[Path], virtual_path: str, *, motion: bool = False) -> dict:
    """修復できる動画か判定し、修復の種類と映像のコーデックを返す。"""
    target = resolve_target(roots, virtual_path)
    kind, video_codec, _, _ = _repair_plan(target, motion=motion)
    return {"repairable": bool(kind), "kind": kind, "video_codec": video_codec}


def video_repairable(roots: list[Path], virtual_path: str) -> bool:
    """既存の修復か、フレーム時刻の補正ができる動画か判定する。"""
    return video_repair_info(roots, virtual_path)["repairable"]


def _repair_command(
    kind: str, source: Path, temporary: Path, audio_codecs: list[str], timing: FrameTimingRepair | None = None,
) -> list[str]:
    """詰め替え・H.264変換・フレーム時刻補正に使うffmpegコマンドを作る。"""
    head = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *REPAIR_PROBE_OPTIONS, "-i", str(source)]
    tail = ["-movflags", "+faststart", "-f", "mp4", str(temporary)]
    if kind == "remux":
        return [*head, "-map", "0:v", "-map", "0:a?", "-c", "copy", *tail]
    if timing:
        frame_time = f"{timing.rate.denominator}/{timing.rate.numerator}"
        filters = (video_motion.motion_filter(timing.motion_regions, timing.frame_count)
                   if timing.motion_regions else f"settb={frame_time},setpts=N")
        if timing.movie_timescale:
            tail = ["-movie_timescale", str(timing.movie_timescale), *tail]
        for audio_tail in timing.audio_tails:
            last = audio_tail.packet_count - 1
            expression = f"if(eq(N\\,{last})\\,DURATION+{audio_tail.delay}\\,DURATION)"
            tail = [f"-bsf:a:{audio_tail.index}", f"setts=pts=PTS:dts=DTS:duration={expression}", *tail]
        # 元のレートで最後のコマだけ短くならないよう、各パケットにも1コマ分の長さを設定する。
        return [
            *head, "-xerror", "-map", "0", "-c", "copy", "-c:v:0", "libx264",
            "-vf", filters, "-enc_time_base:v:0", frame_time, "-fps_mode:v:0", "passthrough",
            "-bsf:v:0", f"setts=pts=PTS:dts=DTS:duration=round(({frame_time})/TB)",
            "-preset", REPAIR_TRANSCODE_PRESET, "-crf", REPAIR_TRANSCODE_CRF, *tail,
        ]
    # 音声はAAC・MP3ならそのまま、それ以外（なし以外）はAACへ変換する。
    audio = ["-c:a", "copy"] if all(codec in BROWSER_AUDIO_CODECS for codec in audio_codecs) else ["-c:a", "aac", "-b:a", "160k"]
    # H.264（yuv420p）は縦横が偶数でないと作れないので、奇数なら1px削って偶数にする。
    return [
        *head, "-map", "0:v:0", "-map", "0:a?",
        "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-c:v", "libx264", "-preset", REPAIR_TRANSCODE_PRESET, "-crf", REPAIR_TRANSCODE_CRF, "-pix_fmt", "yuv420p",
        *audio, *tail,
    ]


def repair_video(
    roots: list[Path], connection: sqlite3.Connection, virtual_path: str, *, expected_kind: str = "",
) -> None:
    """動画を一時ファイルに修復し、検証後に置き換えて台帳を更新する。"""
    target = resolve_target(roots, virtual_path)
    if not REPAIR_LOCK.acquire(blocking=False):
        raise ExplorerError(BUSY_MESSAGE, 409)
    try:
        if target.suffix.casefold() not in REPAIR_VIDEO_SUFFIXES or not target.is_file():
            raise ExplorerError("修復できない種類のファイルです")
        kind, _, audio_codecs, timing = _repair_plan(target, motion=expected_kind == "motion")
        if not kind:
            raise ExplorerError("この動画は修復の対象ではありません")
        if expected_kind and kind != expected_kind:
            raise ExplorerError("修復の種類が変わりました。確認し直してください", 409)
        _repair_target(target, kind, audio_codecs, timing=timing)
    finally:
        REPAIR_LOCK.release()
    _update_repaired_ledger(roots, connection, virtual_path, target)


def _run_repair_ffmpeg(
    command: list[str], timeout: float, duration: float, progress=None, *, cancel: threading.Event | None = None,
) -> tuple[int, str]:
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
        finished = threading.Event()

        def watch_cancel() -> None:
            """進捗の出力を待たず、停止要求が届けばFFmpegを終了する。"""
            while not finished.wait(0.2):
                if cancel.is_set():
                    process.kill()
                    return

        watcher = threading.Thread(target=watch_cancel, daemon=True) if cancel is not None else None
        if watcher:
            watcher.start()
        try:
            for line in process.stdout:
                # out_time_usは処理済みの時間（マイクロ秒）。値が無い（N/A）ときは飛ばす。
                key, _, value = line.strip().partition("=")
                if progress and duration > 0 and key in {"out_time_us", "out_time_ms"} and value.isdigit():
                    progress(min(1.0, int(value) / 1_000_000 / duration))
            process.wait()
        except BaseException:
            process.kill()
            process.wait()
            raise
        finally:
            watchdog.cancel()
            finished.set()
            if watcher:
                watcher.join()
            process.stdout.close()
        if timed_out.is_set() and not (cancel is not None and cancel.is_set()):
            raise ExplorerError("修復が時間内に終わりませんでした", 500)
        error_output.seek(0)
        return process.returncode, error_output.read()


def _valid_frame_timing_output(path: Path, timing: FrameTimingRepair) -> bool:
    """全コマが等間隔で、映像の長さと音声の情報が揃っているか確認する。"""
    streams = _probe_streams(path)
    videos = [stream for stream in streams if stream.get("codec_type") == "video"]
    if len(videos) != 1 or _repair_audio_signature(streams) != timing.audio:
        return False
    if any(_repair_audio_last_packet(path, tail.index, tail.seek_seconds) != tail.packet for tail in timing.audio_tails):
        return False
    try:
        time_base = Fraction(videos[0]["time_base"])
        duration = Fraction(videos[0]["duration"])
    except (KeyError, ValueError, ZeroDivisionError):
        return False
    if time_base <= 0 or abs(duration - timing.frame_count / timing.rate) > time_base:
        return False
    points, discarded = _video_pts(path, time_base)
    return not discarded and len(points) == timing.frame_count and all(
        abs(point - float(i / timing.rate)) <= float(time_base) for i, point in enumerate(points)
    )


def _repair_source_unchanged(target: Path, original: os.stat_result) -> bool:
    """読み込みで変わるアクセス時刻を除き、修復元の差し替えや更新を確認する。"""
    current = target.stat()
    return (os.path.samestat(original, current)
            and current.st_size == original.st_size and current.st_mtime_ns == original.st_mtime_ns)


def _repair_target(
    target: Path, kind: str, audio_codecs: list[str], progress=None, *, timing: FrameTimingRepair | None = None,
) -> None:
    """動画を修復し、出力を検証してから同じ名前で置き換える。"""
    if timing and not _repair_source_unchanged(target, timing.source_stat):
        raise ExplorerError("元の動画が更新されたため修復を中止しました", 409)
    # 壊れ気味のTSは読む量で長さの見積もりが大きく狂うことがあるので、既定の量と多めの量の両方で調べる。
    durations = [_probe_format(target)[1], _probe_format(target, REPAIR_PROBE_OPTIONS)[1]]
    source_stat = target.stat()
    work_dir = target.parent / THUMB_DIR_NAME
    work_dir.mkdir(exist_ok=True)
    temporary = work_dir / f".repair-{uuid.uuid4().hex}.mp4"
    timeout = REPAIR_COMMAND_TIMEOUT if kind == "remux" else REPAIR_TRANSCODE_TIMEOUT
    try:
        returncode, stderr = _run_repair_ffmpeg(
            _repair_command(kind, target, temporary, audio_codecs, timing), timeout, max(durations), progress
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
        if timing and not _valid_frame_timing_output(temporary, timing):
            raise ExplorerError("修復後のフレーム時刻・コマ数・音声の検証に失敗したため置き換えませんでした", 500)
        # 並び順が変わらないよう更新日時を元に合わせる（共有フォルダーで書き換えられなければそのまま）。
        try:
            os.utime(temporary, ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns))
        except OSError:
            pass
        if timing and not _repair_source_unchanged(target, timing.source_stat):
            raise ExplorerError("元の動画が更新されたため修復を中止しました", 409)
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
    _follow_local_thumbs(key)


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


def _batch_files(roots: list[Path], virtual_paths: list[str], trashed: set[str] | None = None) -> list[str]:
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
    if not trashed:
        return list(found)
    return [path for path in found if not _in_trash(ledger_key(roots, path), trashed)]


def _repair_batch_file(roots: list[Path], ledger_path: Path, virtual_path: str) -> None:
    """一括修復の1件。直せない（問題のない動画・動画以外）ならスキップし、直せるなら修復して台帳を更新する。"""
    try:
        target = resolve_target(roots, virtual_path)
        kind, _, audio_codecs, timing = _repair_plan(target)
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
        _repair_target(target, kind, audio_codecs, progress, timing=timing)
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
        with closing(open_ledger(ledger_path)) as connection:
            files = _batch_files(roots, virtual_paths, _trash_keys(connection))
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
            _follow_local_thumbs(key)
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
        with closing(open_ledger(ledger_path)) as connection:
            files = [path for path in _batch_files(roots, virtual_paths, _trash_keys(connection))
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
DEFAULT_STARS_PATH = Path("/home/nook/runtime/ui_stars.json")
# 定数: ★の記録に入れる種類（RAG検索の結果typeと同じ値）。
STAR_TYPE_BY_SUFFIX = {
    **{suffix: "video" for suffix in (".mp4", ".mov", ".mkv", ".avi", ".webm")},
    **{suffix: "image" for suffix in (".jpg", ".jpeg", ".png")},
    **{suffix: "zip" for suffix in (".zip", ".rar")},
    ".pdf": "pdf",
    ".txt": "text",
}


def load_stars(stars_path: Path) -> list[dict]:
    """従来の一覧・移動・検索からも同じ割り当てを読む。"""
    return tag_store.load(stars_path)["stars"]


def save_stars(stars_path: Path, stars: list[dict]) -> None:
    """パス変更・削除時に、保存済みのタグ定義を保って割り当てを更新する。"""
    data = tag_store.load(stars_path)
    data["stars"] = stars
    if any("tag_ids" in star for star in stars):
        data["version"] = 2
    tag_store.save(stars_path, data)


def _star_result(star: dict) -> dict:
    """★の記録から結果部分を取り出す（形式が違う場合は空）。"""
    result = star.get("result") if isinstance(star, dict) else None
    return result if isinstance(result, dict) else {}


# 定数: ★の数字の上限と、排他的に選ぶ検索見本のカギ。
SEARCH_KEY_LEVEL = tag_store.SEARCH_KEY_LEVEL
# 定数: 旧メニューの表示名と近い色を持つ、移行時に共通のタグ。
LEGACY_TAGS = {
    f"legacy-{i}": {
        "id": f"legacy-{i}", "name": "★" if not i else "🗝️" if i == SEARCH_KEY_LEVEL else str(i),
        "color": color, "pattern": "solid", "usedAt": 0,
    }
    for i, color in enumerate(("#e6a700", "#225fbd", "#1881a7", "#188b78", "#298648", "#55852c",
                              "#788623", "#bd850a", "#da7020", "#d64a32", "#c73269", "#a37532"))
}
# 定数: タグ名の自動色に使う配色。画面の新規タグのプレビューと揃える。
TAG_COLORS = ("#3475d1", "#2d8e74", "#a66a2a", "#9256bd", "#c44865", "#247d9d", "#6c802f", "#bd5133")
# 定数: 新規タグと文字色を持たない旧タグの既定色。
TAG_DEFAULT_TEXT_COLOR = "#ffffff"
# 定数: 2色を使う背景の初期色と、保存できる背景の種類。
TAG_DEFAULT_SECONDARY_COLOR = "#303744"
TAG_PATTERNS = (
    "solid", "rainbow", "zebra", "gradient-down-right", "gradient-down-left",
    "gradient-down", "gradient-right", "gradient-radial", "checkerboard", "diamond-checkerboard", "dots",
)


def _legacy_levels(star: dict) -> list[int]:
    """従来の検索とURLのため、付与されている旧段階だけを取り出す。"""
    return [int(tag_id.split("-")[1]) for tag_id in tag_store.assigned_ids(star) if tag_id in LEGACY_TAGS]


def starred_paths(stars: list[dict]) -> dict[str, int]:
    """ZIP内を除く★付きファイルの台帳パスから★の段階への対応を返す（同じパスは新しい記録を優先）。"""
    levels: dict[str, int] = {}
    seen: set[str] = set()
    for star in stars:
        result = _star_result(star)
        path = result.get("path")
        if isinstance(path, str) and not result.get("archive_member") and path not in seen:
            seen.add(path)
            assigned = _legacy_levels(star)
            if assigned:
                levels[path] = max(assigned)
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
        assigned = _legacy_levels(star)
        if not assigned or (level is not None and level not in assigned):
            continue
        virtual_path = virtual_from_key(roots, key)
        if virtual_path is None:
            continue
        row = connection.execute(
            "SELECT size, mtime_ns FROM files WHERE path = ?", (key,)
        ).fetchone()
        if row is None:
            continue
        info = _entry_info(Path(key).name, virtual_path, False, row[1], row[0], level if level is not None else max(assigned))
        info["starred_at"] = str(star.get("starred_at") or "")
        info["location"] = virtual_path.rsplit("/", 1)[0]
        entries.append(info)
    return {"path": "", "entries": entries}


def list_all_files(
    roots: list[Path], connection: sqlite3.Connection, starred: dict[str, int], scope: str = "",
) -> dict:
    """指定フォルダー以下のファイルを、フォルダーを挟まずに返す。"""
    if scope:
        index = _virtual_root_index(roots, split_virtual_path(scope))
        ranges = [(index, ledger_key(roots, scope))]
    else:
        ranges = [(index, str(root)) for index, root in enumerate(roots)]
    entries = []
    for index, key in ranges:
        prefix = key + os.sep
        root_prefix = str(roots[index]) + os.sep
        rows = connection.execute(
            "SELECT path, size, mtime_ns FROM files WHERE path >= ? AND path < ?", (prefix, key + _AFTER_SEP)
        )
        for path, size, mtime_ns in rows:
            parts = path[len(root_prefix):].split(os.sep)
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


def _tag_catalog(data: dict) -> dict[str, dict]:
    """旧タグも含めた定義と、保存済みの最終利用時刻を返す。"""
    catalog = {
        tag_id: {"textColor": TAG_DEFAULT_TEXT_COLOR, "secondaryColor": TAG_DEFAULT_SECONDARY_COLOR, **tag}
        for tag_id, tag in {**LEGACY_TAGS, **data.get("tags", {})}.items()
    }
    for star in data["stars"]:
        if "tag_ids" in star or not star.get("starred_at"):
            continue
        tag_id, = tag_store.assigned_ids(star)
        try:
            used_at = datetime.fromisoformat(star["starred_at"]).timestamp()
        except (ValueError, TypeError, OverflowError):
            continue
        catalog[tag_id] = {**catalog[tag_id], "usedAt": max(catalog[tag_id]["usedAt"], used_at)}
    return catalog


def tag_view(
    roots: list[Path], connection: sqlite3.Connection | None, data: dict, selected: list[str], scope: str = "",
) -> dict:
    """表示用の割り当てと、対象フォルダー以下で全タグが一致するファイルを返す。"""
    catalog = _tag_catalog(data)
    if any(tag_id not in catalog for tag_id in selected):
        raise ExplorerError("指定したタグが見つかりません", 404)
    filter_ids = set(selected)
    prefixes = tuple(key + os.sep for key in search_scope_keys(roots, scope)) if selected else ()
    tags_by_path = {}
    entries = []
    trashed = _trash_keys(connection) if connection is not None else set()
    for star in data["stars"]:
        result = _star_result(star)
        key = result.get("path")
        if not isinstance(key, str) or result.get("archive_member") or _in_trash(key, trashed):
            continue
        path = virtual_from_key(roots, key)
        if path is None or path in tags_by_path:
            continue
        assigned = tag_store.assigned_ids(star)
        tags_by_path[path] = assigned
        if filter_ids and key.startswith(prefixes) and filter_ids.issubset(assigned):
            row = connection.execute("SELECT size, mtime_ns FROM files WHERE path = ?", (key,)).fetchone()
            if row is not None:
                entry = _entry_info(Path(key).name, path, False, row[1], row[0])
                entry["location"] = path.rsplit("/", 1)[0]
                entries.append(entry)
    return {"tags": list(catalog.values()), "assignments": tags_by_path, "entries": entries}


def _set_file_tags(stars: list[dict], updates: dict[str, list[str]]) -> None:
    """対象ファイルの割り当てをまとめて置き換え、書庫内の旧記録を保つ。"""
    if not updates:
        return
    updated_keys = {f"{key}\n" for key in updates}
    timestamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    records = [
        {
            "key": f"{key}\n", "tag_ids": tag_ids, "starred_at": timestamp,
            "result": {"path": key, "name": Path(key).name,
                       "type": STAR_TYPE_BY_SUFFIX.get(Path(key).suffix.casefold(), "file")},
        }
        for key, tag_ids in updates.items() if tag_ids
    ]
    stars[:] = records + [star for star in stars if star.get("key") not in updated_keys]


def _tag_target_keys(roots: list[Path], connection: sqlite3.Connection, body: dict) -> list[str]:
    """選択した全ファイルを台帳で確認し、フォルダーや消えた項目を拒否する。"""
    paths = _string_list(body.get("paths", [body.get("path")]))
    if not paths:
        raise ExplorerError("タグを付けるファイルを指定してください")
    keys = {}
    trashed = _trash_keys(connection)
    for path in dict.fromkeys(paths):
        parts = split_virtual_path(path)
        root = _virtual_root_index(roots, parts)
        key = str(roots[root].joinpath(*parts[1:]))
        if (len(parts) == 1 or _in_trash(key, trashed)
                or connection.execute("SELECT 1 FROM files WHERE path = ?", (key,)).fetchone() is None):
            raise ExplorerError("タグを付けるファイルが見つかりません", 404)
        keys[key] = None
    return list(keys)


def _tag_name_key(name: str) -> str:
    """全角と半角や英字の大文字・小文字が違う同名タグを防ぐ。"""
    return unicodedata.normalize("NFKC", name).casefold()


def tag_action(roots: list[Path], connection: sqlite3.Connection, stars_path: Path, body: dict) -> dict:
    """作成・外観変更・付け外し・利用履歴をロック内で保存する。"""
    action = body.get("action")
    if not isinstance(action, str):
        raise ExplorerError("未対応のタグ操作です")
    with tag_store.locked(stars_path):
        data = tag_store.load(stars_path)
        catalog = _tag_catalog(data)
        definitions = data.setdefault("tags", {})
        tag_id = body.get("id")
        previous = catalog.get(tag_id) if isinstance(tag_id, str) else None
        now = time.time()
        if action in {"create", "assign"}:
            keys = _tag_target_keys(roots, connection, body)
            records = {star.get("key"): star for star in reversed(data["stars"])}
            assignments = {
                key: tag_store.assigned_ids(records[f"{key}\n"]) if f"{key}\n" in records else [] for key in keys
            }
        if action in {"create", "style"}:
            if action == "create":
                name = body.get("name")
                name = unicodedata.normalize("NFC", name.strip()) if isinstance(name, str) else ""
                if not name or len(name) > 80 or any(unicodedata.category(char) == "Cc" for char in name):
                    raise ExplorerError("タグ名は1〜80文字で入力してください")
                if any(_tag_name_key(tag["name"]) == _tag_name_key(name) for tag in catalog.values()):
                    raise ExplorerError("同じ名前のタグがあります", 409)
                tag_id = uuid.uuid4().hex
                previous = {"id": tag_id, "name": name, "usedAt": now}
            elif previous is None:
                raise ExplorerError("編集するタグが見つかりません", 404)
            color = body.get("color") or TAG_COLORS[sum(map(ord, previous["name"])) % len(TAG_COLORS)]
            text_color = body.get("textColor", previous.get("textColor", TAG_DEFAULT_TEXT_COLOR))
            secondary_color = body.get("secondaryColor", previous.get("secondaryColor", TAG_DEFAULT_SECONDARY_COLOR))
            pattern = body.get("pattern", "solid")
            if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color) or pattern not in TAG_PATTERNS:
                raise ExplorerError("タグの色または背景柄が不正です")
            if not isinstance(text_color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", text_color):
                raise ExplorerError("タグの文字色が不正です")
            if not isinstance(secondary_color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", secondary_color):
                raise ExplorerError("タグの背景色2が不正です")
            definitions[tag_id] = {
                **previous, "color": color, "secondaryColor": secondary_color, "textColor": text_color, "pattern": pattern,
            }
            if action == "create":
                _set_file_tags(data["stars"], {key: [*assigned, tag_id] for key, assigned in assignments.items()})
        elif action == "assign":
            checked = body.get("checked")
            if previous is None or not isinstance(checked, bool):
                raise ExplorerError("タグの付け外しの指定が不正です")
            updates = {
                key: [*assigned, tag_id] if checked else [tag for tag in assigned if tag != tag_id]
                for key, assigned in assignments.items() if checked != (tag_id in assigned)
            }
            _set_file_tags(data["stars"], updates)
            if checked:
                definitions[tag_id] = {**previous, "usedAt": now}
        elif action == "use":
            for selected in _string_list(body.get("ids")):
                if selected not in catalog:
                    raise ExplorerError("利用するタグが見つかりません", 404)
                definitions[selected] = {**catalog[selected], "usedAt": now}
        else:
            raise ExplorerError("未対応のタグ操作です")
        data["version"] = 2
        tag_store.save(stars_path, data)
        return tag_view(roots, connection, data, [])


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
    with tag_store.locked(stars_path):
        stars = load_stars(stars_path)
        record = next((star for star in stars if star.get("key") == f"{key}\n"), None)
        other = [tag_id for tag_id in tag_store.assigned_ids(record) if tag_id not in LEGACY_TAGS] if record else []
        _set_file_tags(stars, {key: [*other, f"legacy-{level}"] if action == "add" else other})
        save_stars(stars_path, stars)


def _is_under(path: str, key: str) -> bool:
    """台帳パスがkey自身またはその配下かを判定する。"""
    return path == key or path.startswith(key + os.sep)


def stars_remove_under(stars_path: Path, key: str, should_remove=lambda path: True) -> None:
    """指定パス自身とその配下の★を外す（ZIP内の★も含む）。should_removeで対象を絞れる。"""
    with tag_store.locked(stars_path):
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
    with tag_store.locked(stars_path):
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
_SYNC_STATE: dict = {"running": False, "registering": False, "result": None, "error": "", "progress": None}


def sync_state(rag_state_path: Path | None = None) -> dict:
    """台帳の同期の実行状態（実行中か・直近の集計・失敗理由）を返す。"""
    with _SYNC_LOCK:
        result = dict(_SYNC_STATE)
    if result["registering"] and rag_state_path is not None:
        try:
            status = rag_job.read_status(rag_state_path)
            if status["running"] and status.get("include_unregistered") and status["progress"] is not None:
                result["progress"] = {**status["progress"], "stage": "rag"}
        except OSError:
            pass  # 状態ファイルを読めない間も同期状態は返す。
    return result


def start_sync(roots: list[Path], ledger_path: Path, rag_state_path: Path | None = None, *, full_roots=()) -> dict:
    """台帳の同期を裏で始めて状態を返す。実行中なら新たに始めない。

    共有フォルダーが見つからないときは、消えたと誤判定しないよう同期せずエラーにする。
    """
    missing = [str(root) for root in roots if not root.is_dir()]
    if missing:
        raise ExplorerError("フォルダーが見つかりません: " + ", ".join(missing), 500)
    with _SYNC_LOCK:
        if not _SYNC_STATE["running"]:
            _SYNC_STATE.update(running=True, registering=False, result=None, error="", progress=None)
            threading.Thread(
                target=_run_sync, args=(list(roots), ledger_path, rag_state_path),
                kwargs={"full_roots": tuple(full_roots)} if full_roots else {}, name="ledger-sync", daemon=True
            ).start()
        return dict(_SYNC_STATE)


def _run_sync(roots: list[Path], ledger_path: Path, rag_state_path: Path | None = None, *, full_roots=()) -> None:
    """台帳を差分更新し、未登録分を含めたRAG登録結果まで状態へ残す。"""
    result, error = None, ""

    def report(folder: Path, stage: str, done: int, total: int | None) -> None:
        """同期中の共有フォルダー、工程と件数を状態APIへ渡す。"""
        with _SYNC_LOCK:
            _SYNC_STATE["progress"] = {"folder": folder.name or str(folder), "stage": stage, "done": done, "total": total}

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
                check_modified=check_modified, report_progress=report,
                **({"full_folders": full_roots} if full_roots else {}),
            )
        finally:
            connection.close()
        LOGGER.info("台帳の同期完了: %s", {key: value for key, value in result.items() if key != "errors"})
        if rag_state_path is not None:
            with _SYNC_LOCK:
                _SYNC_STATE.update(registering=True, progress={"stage": "rag", "done": 0, "total": None})
            try:
                result["rag"] = rag_job.start(
                    roots, ledger_path, rag_state_path, RAG_WORKER_PATH,
                    include_unregistered=True,
                )
            except Exception as exception:  # noqa: BLE001  台帳は確定済みなので登録の失敗として返す
                LOGGER.exception("同期後のRAG登録に失敗しました")
                result["rag"] = {"error": _message(exception)}
    except Exception as exception:  # noqa: BLE001  失敗理由を画面へ返すため全例外を受ける
        LOGGER.exception("同期に失敗しました")
        error = _message(exception)
    with _SYNC_LOCK:
        _SYNC_STATE.update(running=False, registering=False, result=result, error=error, progress=None)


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


def _match_epub_text(
    roots: list[Path], connection: sqlite3.Connection, scope_keys: list[str], query: str,
    entries: list[dict], starred: dict[str, int],
) -> list[dict]:
    """EPUB本文の一致を先に返し、作品名と該当箇所を表示に使う。"""
    from rag.ebook import epub_search_text

    phrase = " ".join(query.strip("「」『』\"“”").split())
    if not phrase:
        return entries
    candidates = {}
    for scope in scope_keys:
        for key, size, mtime_ns in connection.execute(
            f"SELECT path, size, mtime_ns FROM files WHERE {_under_condition()} AND lower(path) LIKE '%.epub'",
            _under_params(scope),
        ):
            candidates[key] = (size, mtime_ns)
    by_path = {entry["path"]: entry for entry in entries}
    exact = []
    for key, (size, mtime_ns) in candidates.items():
        info = _result_entry(roots, key, False, mtime_ns, size, starred)
        if info is None:
            continue
        try:
            target = resolve_target(roots, info["path"])
            stat = target.stat()
            if (stat.st_size, stat.st_mtime_ns) != (size, mtime_ns):
                continue
            title, chapters = epub_search_text(target, (size, mtime_ns, stat.st_dev, stat.st_ino))
        except (ExplorerError, OSError, ValueError, KeyError, SyntaxError, RuntimeError, NotImplementedError, zipfile.BadZipFile):
            continue
        entry = by_path.get(info["path"])
        if entry is not None and title:
            entry["hit"]["title"] = title
        for chapter, heading, text in chapters:
            position = text.find(phrase)
            if position < 0:
                continue
            end = position + len(phrase)
            hit = {
                "type": "ebook_chapter", "exact": True, "title": title,
                "chapter": chapter, "chapter_title": heading,
                "text": text[max(0, position - 18):end + 38],
            }
            info.update(match="content", hit=hit)
            exact.append(info)
            break
    replaced = {entry["path"] for entry in exact}
    return exact + [entry for entry in entries if entry["path"] not in replaced]


def search_contents(
    roots: list[Path], connection: sqlite3.Connection, query: str, scope: str,
    starred: dict[str, int], rag_state_path: Path,
    *, report_progress: Callable[[str, int, int], None] = _ignore_comparison_progress, exact_epub_only: bool = False,
) -> dict:
    """文章で内容を検索する（初回はモデル・Qdrantを起動する）。"""
    from file_manager.content_search import search as rag_search

    query = _search_query(query)
    scopes = search_scope_keys(roots, scope)
    if exact_epub_only:
        return {"entries": _match_epub_text(roots, connection, scopes, query, [], starred)}
    trashed = _trash_keys(connection)
    results = rag_search.search_text(
        query, scopes, rag_state_path, report_progress=report_progress,
        allow_path=(lambda key: not _in_trash(key, trashed)) if trashed else None,
    )
    entries = content_entries(roots, connection, results, starred)
    return {"entries": _match_epub_text(roots, connection, scopes, query, entries, starred)}


def search_similar(
    roots: list[Path], connection: sqlite3.Connection, virtual_path: str, scope: str,
    starred: dict[str, int], rag_state_path: Path,
    *, report_progress: Callable[[str, int, int], None] = _ignore_comparison_progress,
) -> dict:
    """ファイルに似た内容を検索する。"""
    from file_manager.content_search import search as rag_search

    _require_visible(roots, connection, virtual_path)
    source = resolve_target(roots, virtual_path)
    if not source.is_file():
        raise ExplorerError("ファイルが見つかりません", 404)
    trashed = _trash_keys(connection)
    results = rag_search.search_similar(
        source, search_scope_keys(roots, scope), rag_state_path, _extract_comic, report_progress=report_progress,
        allow_path=(lambda key: not _in_trash(key, trashed)) if trashed else None,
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
    key_paths = _string_list(options["key_paths"]) if "key_paths" in options else None
    selected_keys = set(key_paths or [])
    threshold = options.get("threshold")
    if not all(isinstance(value, str) for value in (query, scope, reference)) or not isinstance(use_keys, bool):
        raise ExplorerError("見本検索の指定が不正です")
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not 0 <= threshold <= 1:
        raise ExplorerError("しきい値は0以上1以下の数値で指定してください")
    scope_keys = search_scope_keys(roots, scope)
    query = _search_query(query) if query.strip() else ""
    trashed = _trash_keys(connection)
    sources: dict[str, Path] = {}
    for key, level in starred.items():
        if key_paths is not None or not use_keys or level != SEARCH_KEY_LEVEL or file_kind(key) is None or _in_trash(key, trashed):
            continue
        virtual = virtual_from_key(roots, key)
        if virtual is not None:
            try:
                source = resolve_target(roots, virtual)
                if source.is_file():
                    sources[key] = source
            except (ExplorerError, OSError):
                continue
    for path in dict.fromkeys([*(key_paths or []), *([reference] if reference else [])]):
        _require_visible(roots, connection, path)
        key = ledger_key(roots, path)
        if path in selected_keys and starred.get(key) != SEARCH_KEY_LEVEL:
            raise ExplorerError("選択した見本に🗝️タグが付いていません", 409)
        source = resolve_target(roots, path)
        if not source.is_file():
            raise ExplorerError("見本ファイルが見つかりません", 404)
        if file_kind(source.name) is None:
            raise ExplorerError("見本に使えない種類のファイルです")
        sources[key] = source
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
        if path in sources or _in_trash(path, trashed):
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
        key = _saved_result_ledger_key(roots, path)
        if key is None:
            continue
        row = connection.execute("SELECT size, mtime_ns FROM files WHERE path = ?", (key,)).fetchone()
        if row is not None:
            info = _entry_info(Path(path).name, path, False, row[1], row[0], starred.get(key))
            info["location"] = path.rsplit("/", 1)[0]
            entries.append(info)
    return {"entries": entries}


# 定数: JSON応答をgzipで縮める大きさの下限（バイト）。
GZIP_MIN_BYTES = 1024 * 1024


# 定数: 共有結果IDの形式と、URLから復元できる検索結果の並べ替え列。
SHARED_RESULT_ID = re.compile(r"[0-9a-f]{64}")
SEARCH_SORT_KEYS = ("starred", "name", "mtime", "kind", "size")
# 定数: 同じ類似グループに対する操作履歴の更新を直列化する。
SHARED_GROUP_OPERATIONS_LOCK = threading.Lock()


def save_shared_group_result(directory: Path, result: dict) -> str:
    """類似グループを保存し、同じ内容の再コピーには同じIDを返す。"""
    groups = result.get("groups")
    processed = result.get("processed")
    if (
        not isinstance(groups, list) or not isinstance(processed, list)
        or any(not isinstance(result.get(key), str) for key in ("folderPath", "description", "originHash"))
        or any(not isinstance(group, list) for group in groups)
        or any(not isinstance(entry, dict) or not isinstance(entry.get("path"), str)
               for rows in [*groups, processed] for entry in rows)
    ):
        raise ExplorerError("共有する類似グループの形式が不正です")
    return _save_shared_result(directory, result, "類似グループ")


def save_shared_search_result(directory: Path, result: dict) -> str:
    """ファイル名・内容・類似検索の一覧と表示設定を保存する。"""
    names = result.get("nameEntries")
    contents = result.get("contentEntries")
    sort = result.get("sort")
    if (
        result.get("mode") not in ("search", "similar")
        or result.get("tab") not in ("all", "name", "content")
        or result.get("contentStatus") not in ("done", "error")
        or not isinstance(result.get("originFolder"), str)
        or not isinstance(result.get("nameTruncated"), bool) or not isinstance(result.get("sorted"), bool)
        or not isinstance(sort, dict) or sort.get("key") not in SEARCH_SORT_KEYS
        or sort.get("direction") not in ("asc", "desc")
        or not isinstance(names, list) or not isinstance(contents, list)
        or any(not isinstance(entry, dict) or not isinstance(entry.get("path"), str)
               or not isinstance(entry.get("is_dir"), bool) for rows in (names, contents) for entry in rows)
    ):
        raise ExplorerError("共有する検索結果の形式が不正です")
    return _save_shared_result(directory, result, "検索結果")


def _save_shared_result(directory: Path, result: dict, label: str) -> str:
    """同じ内容には同じIDを付け、保存途中のデータを公開しない。"""
    try:
        payload = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (ValueError, UnicodeError) as error:
        raise ExplorerError(f"共有する{label}の形式が不正です") from error
    result_id = hashlib.sha256(payload).hexdigest()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{result_id}.json.gz"
    if not target.is_file():
        _write_shared_payload(target, payload)
    return result_id


def _write_shared_payload(target: Path, payload: bytes) -> None:
    """圧縮した結果を別ファイルに書き、完成後に公開する。"""
    temporary = target.parent / f".{uuid.uuid4().hex}.tmp"
    try:
        temporary.write_bytes(gzip.compress(payload, compresslevel=5))
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def load_shared_group_result(directory: Path, result_id: str) -> dict:
    """指定された結果だけを読み込み、保存されていない場合はエラーにする。"""
    return _load_shared_result(directory, result_id, "類似グループ")


def _shared_group_operations(directory: Path, result_id: str) -> dict:
    """保存済みの類似グループIDに追加された操作済み行を読む。"""
    try:
        with gzip.open(directory / f"{result_id}.operations.json.gz", "rt", encoding="utf-8") as saved:
            return json.load(saved)
    except FileNotFoundError:
        return {}
    except (EOFError, ValueError) as error:
        raise ExplorerError("類似グループの操作結果を読み込めません", 500) from error


def save_shared_group_operations(directory: Path, result_id: str, operations: list) -> None:
    """類似グループ内で移動・削除した行の状態を同じURLに保存する。"""
    snapshot = load_shared_group_result(directory, result_id)
    entries = {entry["path"]: entry for group in snapshot["groups"] for entry in group}
    changes = {}
    for operation in operations:
        if not isinstance(operation, dict):
            raise ExplorerError("類似グループの操作結果が不正です")
        path = operation.get("path")
        status = operation.get("operationStatus")
        if not isinstance(path, str) or path not in entries or status not in ("移動済み", "削除済み", ""):
            raise ExplorerError("類似グループの操作結果が不正です")
        if status == "":
            changes[path] = None
            continue
        saved = entries[path]
        if not isinstance(saved.get("mtime"), (int, float)) or not isinstance(saved.get("size"), int):
            raise ExplorerError("類似グループの保存データが不正です")
        info = _entry_info(Path(path).name, path, False, int(saved["mtime"] * 1e9), saved["size"])
        changes[path] = {**info, "location": path.rsplit("/", 1)[0], "operationStatus": status}
    with SHARED_GROUP_OPERATIONS_LOCK:
        current = _shared_group_operations(directory, result_id)
        current.update(changes)
        _write_shared_payload(directory / f"{result_id}.operations.json.gz", json.dumps(current, ensure_ascii=False).encode())


def load_shared_group_view(
    directory: Path, result_id: str, roots: list[Path], ledger_path: Path, starred: dict[str, int],
) -> dict:
    """保存済みグループと現在の台帳の行をまとめて返す。"""
    saved = load_shared_group_result(directory, result_id)
    processed = {entry["path"]: entry for entry in saved["processed"]}
    processed.update(_shared_group_operations(directory, result_id))
    processed = {path: entry for path, entry in processed.items() if entry is not None}
    paths = [entry["path"] for group in saved["groups"] for entry in group if entry["path"] not in processed]
    with closing(open_visible_ledger(ledger_path)) as connection:
        view = similar_group_entries(roots, connection, paths, starred)
    return {**saved, "processed": list(processed.values()), **view}


def load_shared_search_result(directory: Path, result_id: str, roots: list[Path], ledger_path: Path) -> dict:
    """保存した検索結果から、台帳で確認できなくなった行を除いて返す。"""
    saved = _load_shared_result(directory, result_id, "検索結果")
    with closing(open_visible_ledger(ledger_path)) as connection:
        for key in ("nameEntries", "contentEntries"):
            saved[key] = [entry for entry in saved[key] if _shared_search_entry_is_current(roots, connection, entry)]
    return saved


def _saved_result_ledger_key(roots: list[Path], path: str) -> str | None:
    """保存した結果の仮想パスを検証し、共有先を参照せず台帳キーを作る。"""
    try:
        parts = split_virtual_path(path)
        if len(parts) > 1:
            root_index = _virtual_root_index(roots, parts)
            return str(Path(roots[root_index]).joinpath(*parts[1:]))
    except ExplorerError:
        pass
    return None


def _shared_search_entry_is_current(roots: list[Path], connection: sqlite3.Connection, entry: dict) -> bool:
    """台帳の種類・サイズ・更新日時と、保存時の行を照合する。"""
    key = _saved_result_ledger_key(roots, entry["path"])
    if key is None:
        return False
    if entry["is_dir"]:
        row = connection.execute("SELECT mtime_ns FROM dirs WHERE path = ?", (key,)).fetchone()
        if row is not None:
            return max(row[0], 0) / 1e9 == entry.get("mtime")
        # フォルダー行がない古い台帳では配下のファイルから存在を確認する。
        return entry.get("mtime") == 0 and connection.execute(
            "SELECT 1 FROM files WHERE path >= ? AND path < ? LIMIT 1", _under_params(key)[1:],
        ).fetchone() is not None
    row = connection.execute("SELECT size, mtime_ns FROM files WHERE path = ?", (key,)).fetchone()
    return row is not None and row[0] == entry.get("size") and row[1] / 1e9 == entry.get("mtime")


def _load_shared_result(directory: Path, result_id: str, label: str) -> dict:
    """共有URLのIDに対応する保存結果を読む。"""
    if not SHARED_RESULT_ID.fullmatch(result_id):
        raise ExplorerError(f"{label}の共有URLが不正です")
    try:
        with gzip.open(directory / f"{result_id}.json.gz", "rt", encoding="utf-8") as saved:
            return json.load(saved)
    except FileNotFoundError as error:
        raise ExplorerError(f"共有された{label}が見つかりません", 404) from error
    except (EOFError, ValueError) as error:
        raise ExplorerError(f"共有された{label}を読み込めません", 500) from error


def _event_file_stamp(info: os.stat_result) -> list[int]:
    """同じ実ファイルが選択・編集されたことを照合する属性。"""
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]


def _event_commit_ledger(roots: list[Path], ledger_path: Path, virtual: str, target: Path) -> None:
    """編集後のメタデータと再登録待ちを台帳に確定する。"""
    with ledger_operation(), closing(open_ledger(ledger_path)) as connection:
        file_ledger.track_rag_changes(connection)
        _update_repaired_ledger(roots, connection, virtual, target)


def _event_work_directory(target: Path) -> Path:
    """出力を元と同じフォルダー内の作業領域に置く。"""
    work = target.parent / THUMB_DIR_NAME
    if work.is_symlink():
        raise ExplorerError("動画の作業フォルダーがリンクになっています")
    return work


def event_trimmer_status(roots: list[Path], ledger_path: Path) -> dict:
    """設定と進捗を共有し、中断時は置き換え済みの動画を台帳に反映する。"""
    path = event_trimmer.state_path(ledger_path)
    with event_trimmer.LOCK:
        data = event_trimmer.load(path)
        job = data["job"]
        if job and path not in event_trimmer.ACTIVE and (job["running"] or job.get("checkpoint")):
            checkpoint = job.get("checkpoint")
            if checkpoint:
                virtual = checkpoint["path"]
                try:
                    target, _, _ = resolve_entry(roots, virtual)
                    if _event_file_stamp(target.lstat()) == checkpoint.get("output"):
                        _event_commit_ledger(roots, ledger_path, virtual, target)
                        if virtual not in job["pending"]:
                            job["pending"].append(virtual)
                            job["edited"] = job.get("edited", 0) + 1
                    elif _event_file_stamp(target.lstat()) != checkpoint["source"]:
                        raise ExplorerError("中断後に元動画の状態が変わりました")
                    temporary = checkpoint["temporary"]
                    if Path(temporary).name != temporary or not temporary.startswith(".event-trim-"):
                        raise ExplorerError("中断した編集の一時ファイルを確認できません")
                    event_trimmer.cleanup_edit(_event_work_directory(target) / temporary)
                    job["checkpoint"] = None
                except (ExplorerError, OSError, sqlite3.Error) as error:
                    job.update(running=False, stage="error", error=f"中断した動画の台帳を確認できません: {_message(error)}")
                    event_trimmer.save(path, data)
                    return data
            message = "処理が中断しました"
            if job["pending"]:
                message += "。編集済み動画の登録は再試行できます"
            job.update(running=False, stage="error", error=message)
            event_trimmer.save(path, data)
        return data


def _event_reference(roots: list[Path], ledger_path: Path, setting: dict) -> Path:
    """共有内またはサーバー保存済みの見本ファイルを確認する。"""
    from file_manager.content_search.indexer import file_kind

    target = (event_trimmer.reference_file(ledger_path, setting["upload"]) if setting.get("upload")
              else resolve_target(roots, setting["reference"]))
    if not target.is_file() or file_kind(target.name) is None:
        raise ExplorerError("類似検索に使える見本ファイルを指定してください")
    return target


def _event_scope(roots: list[Path], value) -> tuple[list[str], Path | None]:
    """明示選択した検索範囲を返す。未選択と全共有フォルダーを区別する。"""
    if not isinstance(value, str):
        raise ExplorerError("対象ディレクトリを指定してください")
    target = resolve_target(roots, value) if value else None
    if target is not None and not target.is_dir():
        raise ExplorerError("対象ディレクトリが見つかりません")
    return search_scope_keys(roots, value), target


def _event_reference_snapshot(path: Path) -> tuple[list[int], str]:
    """見本の現在の版と、RAG登録に使われる内容IDを照合する。"""
    from file_manager.content_search.indexer import content_id_of

    before = _event_file_stamp(path.stat())
    content_id = content_id_of(path)
    if _event_file_stamp(path.stat()) != before:
        raise ExplorerError("確認中に見本ファイルが変更されました", 409)
    return before, content_id


def _event_reference_registered(state_path: Path | None, content_id: str) -> bool:
    """登録済みファイルが参照する有効なベクトルの有無を台帳から調べる。"""
    if state_path is None or not state_path.is_file():
        return False
    with closing(sqlite3.connect(f"{state_path.absolute().as_uri()}?mode=ro", uri=True, timeout=5)) as connection:
        return connection.execute(
            "SELECT 1 FROM contents AS c JOIN files AS f USING(content_id) "
            "WHERE c.content_id = ? AND c.status = 'ok' AND c.point_count > 0 LIMIT 1", (content_id,),
        ).fetchone() is not None


def _event_update_setting(path: Path, setting_id: str, **changes) -> None:
    """別の端末が編集した設定を保持し、見本の状態だけを書き換える。"""
    with event_trimmer.LOCK:
        data = event_trimmer.load(path)
        setting = next(item for item in data["settings"] if item["id"] == setting_id)
        setting.update(changes)
        event_trimmer.save(path, data)


def _event_reference_vectors(
    ledger_path: Path, rag_state_path: Path, setting: dict, reference: Path,
) -> tuple[list, list[int]]:
    """見本の現在の版に対応するベクトルを使い、必要な場合は実行中に作成する。"""
    from file_manager.content_search import search, store

    state = event_trimmer.state_path(ledger_path)
    cache = event_trimmer.reference_file(ledger_path, event_trimmer.embedding_name(setting["id"]))
    stamp, content_id = _event_reference_snapshot(reference)
    same = setting.get("referenceStamp") == stamp and setting.get("contentId") == content_id
    vectors = []
    if same and setting.get("embeddedStamp") == stamp:
        try:
            saved = json.loads(cache.read_text(encoding="utf-8"))
            if isinstance(saved, dict) and isinstance(saved.get("vectors"), list):
                vectors = saved["vectors"]
        except (FileNotFoundError, json.JSONDecodeError):
            pass  # 読み出せるベクトルがない場合は、登録済みの内容を探すか作り直す。
    if vectors and _event_file_stamp(reference.stat()) == stamp:
        return vectors, stamp
    if not vectors and _event_reference_registered(rag_state_path, content_id):
        with closing(store.open_client(rag_state_path)) as client:
            vectors = search.registered_reference_vectors(client, content_id)
    if not vectors:
        event_trimmer.update_job(state, stage="reference_embedding", done=0, total=1)
        _event_update_setting(state, setting["id"], ready=False, embeddedStamp=None)
        try:
            vectors = search.build_reference_vectors(reference, content_id, _extract_comic)
            if not vectors:
                raise ValueError("見本から検索に使える内容を取り出せません")
        except Exception as error:  # noqa: BLE001  モデルの失敗理由を表示して検索に進まない。
            raise ValueError(f"見本のエンベディングに失敗しました。{_message(error)}") from error
    if _event_file_stamp(reference.stat()) != stamp:
        raise ExplorerError("準備中に見本ファイルが変更されました。実行し直してください", 409)
    cache.parent.mkdir(mode=0o700, exist_ok=True)
    event_trimmer.save(cache, {"vectors": [vector.tolist() if hasattr(vector, "tolist") else list(vector)
                                          for vector in vectors]})
    _event_update_setting(state, setting["id"], ready=True, referenceStamp=stamp, embeddedStamp=stamp, contentId=content_id)
    return vectors, stamp


def _run_event_edit(
    roots: list[Path], ledger_path: Path, settings: dict, item: dict, reference: Path, done: int, total: int,
    directory: Path | None, cancel: threading.Event,
) -> None:
    """一致した動画1本を編集し、検証後に同じ場所へ公開する。"""
    path = event_trimmer.state_path(ledger_path)
    virtual = virtual_from_key(roots, item["path"])
    if virtual is None:
        raise ValueError("共有フォルダー外の動画です")
    target, _, is_root = resolve_entry(roots, virtual)
    original = target.lstat()
    if (is_root or (directory is not None and not _is_within(target, directory)) or not stat.S_ISREG(original.st_mode)
            or (original.st_size, original.st_mtime_ns) != (item["size"], item["mtime_ns"])
            or os.path.samestat(original, reference.stat())):
        raise ValueError("検索後に動画が変わったか、リンク先が見本と同じです")
    with closing(open_ledger(ledger_path)) as connection:
        row = connection.execute("SELECT size, mtime_ns FROM files WHERE path = ?", (item["path"],)).fetchone()
        if row != (original.st_size, original.st_mtime_ns):
            raise ValueError("動画の登録情報が更新されています")
    work = _event_work_directory(target)
    work.mkdir(exist_ok=True)
    temporary = work / f".event-trim-{uuid.uuid4().hex}{target.suffix.casefold()}"
    checkpoint = {"path": virtual, "source": _event_file_stamp(original), "temporary": temporary.name}
    event_trimmer.update_job(path, checkpoint=checkpoint, current=virtual, done=done, total=total, fraction=0)
    replaced = False
    try:
        last = 0.0

        def progress(fraction: float) -> None:
            """編集中の本数と、処理中の1本の進捗を間引いて共有する。"""
            nonlocal last
            now = time.monotonic()
            if now - last >= 1:
                event_trimmer.update_job(path, fraction=round(fraction, 3))
                last = now

        def copy_streams(command: list[str], duration: float, offset: float, weight: float) -> None:
            """分割と連結の進捗を、1本分の進捗にまとめる。"""
            event_trimmer.check_stop(cancel)
            result, stderr = _run_repair_ffmpeg(
                command, REPAIR_TRANSCODE_TIMEOUT, duration, lambda fraction: progress(offset + fraction * weight),
                cancel=cancel,
            )
            event_trimmer.check_stop(cancel)
            if result:
                raise ValueError(f"動画を編集できません: {stderr.strip()[-250:]}")

        event_trimmer.copy_edit(target, temporary, settings["start"], settings["end"], copy_streams)
        output = temporary.stat()
        original_mode = stat.S_IMODE(original.st_mode)
        # 共有フォルダーでは、同じ権限を設定し直すだけでも拒否されることがある。
        if stat.S_IMODE(output.st_mode) != original_mode:
            os.chmod(temporary, original_mode)
            output = temporary.stat()
        checkpoint["output"] = _event_file_stamp(output)
        event_trimmer.update_job(path, checkpoint=checkpoint)
        with event_trimmer.LOCK:
            event_trimmer.check_stop(cancel)
            if _event_file_stamp(target.lstat()) != checkpoint["source"]:
                raise ValueError("編集中に元動画が変更されました")
            os.replace(temporary, target)
            replaced = True
        _event_commit_ledger(roots, ledger_path, virtual, target)
        with event_trimmer.LOCK:
            data = event_trimmer.load(path)
            data["job"]["pending"].append(virtual)
            data["job"]["checkpoint"] = None
            data["job"]["edited"] += 1
            event_trimmer.save(path, data)
    finally:
        event_trimmer.cleanup_edit(temporary)
        if not replaced:
            event_trimmer.update_job(path, checkpoint=None)


def _run_event_trimmer(
    roots: list[Path], ledger_path: Path, rag_state_path: Path, settings: dict | None, index_lock: int,
    cancel: threading.Event,
) -> None:
    """検索・動画編集・再登録を一件のバックグラウンド処理として進める。"""
    path = event_trimmer.state_path(ledger_path)
    error = ""
    try:
        from file_manager.content_search import indexer, search

        def edit_matches() -> None:
            """検索と動画編集を行い、停止時は上書き済み動画の登録へ移る。"""
            event_trimmer.check_stop(cancel)
            reference = _event_reference(roots, ledger_path, settings)
            reference_key = None if settings.get("upload") else ledger_key(roots, settings["reference"])
            with closing(open_ledger(ledger_path)) as connection:
                trashed = _trash_keys(connection)
            if reference_key and _in_trash(reference_key, trashed):
                raise ExplorerError("見本ファイルはゴミ箱にあります", 404)
            scope_keys, directory = _event_scope(roots, settings.get("scope"))
            vectors, reference_stamp = _event_reference_vectors(ledger_path, rag_state_path, settings, reference)
            event_trimmer.check_stop(cancel)
            event_trimmer.update_job(path, stage="searching", done=0, total=0)
            last = 0.0

            def search_progress(done: int, total: int) -> None:
                """全登録ベクトルを調べた件数を画面に出す。"""
                event_trimmer.check_stop(cancel)
                nonlocal last
                now = time.monotonic()
                if done in (0, total) or now - last >= 1:
                    event_trimmer.update_job(path, stage="searching", done=done, total=total)
                    last = now

            matches = search.search_event_videos(
                vectors, scope_keys, rag_state_path,
                threshold=settings["threshold"], allow_path=lambda key: key != reference_key and not _in_trash(key, trashed),
                progress=search_progress,
            )
            event_trimmer.check_stop(cancel)
            if _event_file_stamp(reference.stat()) != reference_stamp:
                raise ValueError("検索中に見本ファイルが変更されました")
            event_trimmer.update_job(path, stage="editing", done=0, total=len(matches), matched=len(matches))
            for done, item in enumerate(matches):
                event_trimmer.check_stop(cancel)
                try:
                    _run_event_edit(roots, ledger_path, settings, item, reference, done, len(matches), directory, cancel)
                except (ExplorerError, OSError, ValueError, sqlite3.Error, subprocess.SubprocessError, KeyError) as exc:
                    LOGGER.warning("Eventトリマーの動画編集に失敗しました: %s: %s", item["path"], exc)
                    with event_trimmer.LOCK:
                        job = event_trimmer.load(path)["job"]
                        if job.get("checkpoint"):
                            raise
                        errors = job["errors"]
                        if len(errors) < 20:
                            errors.append(f"{Path(item['path']).name}　{_message(exc)}")
                        event_trimmer.update_job(path, failed=job["failed"] + 1, errors=errors)
                event_trimmer.update_job(path, done=done + 1, fraction=0)

        if settings is not None:
            try:
                edit_matches()
            except event_trimmer.StopRequested:
                pass

        with event_trimmer.LOCK:
            pending = event_trimmer.load(path)["job"]["pending"]
        if pending:
            keys = {ledger_key(roots, virtual): virtual for virtual in pending}
            progress = {"done": 0, "total": len(keys)}
            event_trimmer.update_job(path, stage="embedding", current="", **progress)

            def count(values: dict) -> None:
                """再登録済みの本数と全本数を表示する。"""
                progress.update(done=values["done"], total=values["total"])
                event_trimmer.update_job(path, **progress)

            def stage(phase: str, key: str) -> None:
                """ベクトル生成とインデックス書き込みの段階を表示する。"""
                event_trimmer.update_job(path, stage=phase, current=keys.get(key, ""), **progress)

            indexed = indexer.run_index(
                roots, ledger_path, rag_state_path, _extract_comic, count,
                pending_only=True, only_paths=set(keys), report_stage=stage,
            )
            with closing(open_ledger(ledger_path)) as connection:
                remaining = [
                    virtual for key, virtual in keys.items()
                    if connection.execute("SELECT 1 FROM rag_pending WHERE path = ?", (key,)).fetchone()
                ]
            event_trimmer.update_job(path, pending=remaining, index_failed=indexed["failed"])
            if remaining:
                error = "一部のインデックスを更新できません。登録を再試行できます"
    except Exception as exc:  # noqa: BLE001  バックグラウンド処理が停止した原因を画面に返す。
        LOGGER.exception("Eventトリマーの処理が停止しました")
        error = _message(exc)
    finally:
        try:
            with event_trimmer.LOCK:
                try:
                    stage = "error" if error else "stopped" if cancel.is_set() else "done"
                    event_trimmer.update_job(path, running=False, stage=stage, current="", error=error)
                finally:
                    event_trimmer.ACTIVE.pop(path, None)
        finally:
            try:
                os.close(index_lock)
            finally:
                REPAIR_LOCK.release()


def _event_remove_reference_asset(ledger_path: Path, name: str | None) -> None:
    """設定から外れた見本・ベクトルを片付け、保存済み設定は保持する。"""
    if name:
        try:
            event_trimmer.reference_file(ledger_path, name).unlink(missing_ok=True)
        except (OSError, ValueError):
            LOGGER.exception("Eventトリマーの古い見本ファイルを削除できません")


def event_trimmer_action(
    roots: list[Path], ledger_path: Path, rag_state_path: Path | None, body: dict,
    *, upload: tuple[str, str] | None = None,
) -> dict:
    """設定の保存・削除、個別実行・停止と登録だけの再試行を受け付ける。"""
    path = event_trimmer.state_path(ledger_path)
    with event_trimmer.LOCK:
        data = event_trimmer_status(roots, ledger_path)
        action = body.get("action")
        setting_id = body.get("id")
        setting = next((item for item in data["settings"] if item["id"] == setting_id), None)
        previous = data["job"]
        if action == "stop":
            cancel = event_trimmer.ACTIVE.get(path)
            if not cancel or not previous or body.get("jobId") != previous.get("jobId"):
                return data
            if not cancel.is_set():
                previous["stopRequested"] = True
                event_trimmer.save(path, data)
                cancel.set()
            return data
        if (action in {"save", "delete"} and setting and previous and previous["running"]
                and previous["settingId"] == setting_id):
            raise ExplorerError("実行中の設定は処理が終わってから変更してください", 409)
        if action == "save":
            if setting_id is not None and setting is None:
                raise ExplorerError("設定が見つかりません", 404)
            old_upload = setting.get("upload") if setting else None
            values = event_trimmer.settings_values({**body, "reference": upload[1]} if upload else body)
            if values["scope"] is not None:
                _event_scope(roots, values["scope"])
            if upload:
                values["upload"] = upload[0]
            elif body.get("keepUpload") is True and old_upload:
                values.update(upload=old_upload, reference=setting["reference"])
            elif body.get("pathInput") is True:
                values["reference"] = virtual_from_input(roots, values["reference"])
            reference = _event_reference(roots, ledger_path, values)
            stamp, content_id = _event_reference_snapshot(reference)
            embedded = setting.get("embeddedStamp") if setting else None
            keep_cache = (embedded == stamp and setting.get("contentId") == content_id and
                          event_trimmer.reference_file(ledger_path, event_trimmer.embedding_name(setting_id)).is_file())
            values.update(referenceStamp=stamp, contentId=content_id, embeddedStamp=embedded if keep_cache else None,
                          ready=keep_cache or _event_reference_registered(rag_state_path, content_id))
            if setting is None:
                data["settings"].append({"id": uuid.uuid4().hex, **values})
            else:
                data["settings"][data["settings"].index(setting)] = {"id": setting_id, **values}
            event_trimmer.save(path, data)
            if old_upload and old_upload != values.get("upload"):
                _event_remove_reference_asset(ledger_path, old_upload)
            if setting and not keep_cache:
                _event_remove_reference_asset(ledger_path, event_trimmer.embedding_name(setting_id))
            return data
        if action == "delete" and setting is not None:
            data["settings"].remove(setting)
            event_trimmer.save(path, data)
            _event_remove_reference_asset(ledger_path, setting.get("upload"))
            _event_remove_reference_asset(ledger_path, event_trimmer.embedding_name(setting_id))
            return data
        if action not in {"run", "retry"} or (action == "run" and setting is None):
            raise ExplorerError("Eventトリマーの設定または操作が見つかりません", 404)
        if rag_state_path is None:
            raise ExplorerError("内容検索は無効です", 503)
        if path in event_trimmer.ACTIVE or (previous and previous.get("checkpoint")):
            raise ExplorerError("Eventトリマーの処理中、または中断した編集を確認中です", 409)
        if action == "retry" and not (previous and previous["pending"]):
            raise ExplorerError("再登録を待っている動画はありません", 409)
        if action == "run" and previous and previous["pending"]:
            raise ExplorerError("編集済みの動画の登録を先に再試行してください", 409)
        if action == "run":
            _event_scope(roots, setting.get("scope"))
        if not REPAIR_LOCK.acquire(blocking=False):
            raise ExplorerError(BUSY_MESSAGE, 409)
        index_lock = None
        try:
            index_lock = rag_job._try_lock(rag_job.lock_path(rag_state_path))
            if index_lock is None:
                raise ExplorerError("RAG登録中です", 409)
            if action == "run":
                data["job"] = {
                    "settingId": setting["id"], "reference": setting["reference"], "running": True, "action": action,
                    "stage": "reference_check", "done": 0, "total": 0, "matched": 0, "edited": 0, "failed": 0, "index_failed": 0,
                    "fraction": 0, "current": "", "pending": [], "checkpoint": None, "errors": [], "error": "",
                }
            else:
                previous.update(running=True, stage="embedding", done=0, total=len(previous["pending"]), error="")
            data["job"].update(jobId=uuid.uuid4().hex, stopRequested=False)
            event_trimmer.save(path, data)
            cancel = threading.Event()
            event_trimmer.ACTIVE[path] = cancel
            threading.Thread(target=_run_event_trimmer, name="event-trimmer", daemon=True,
                             args=(list(roots), ledger_path, rag_state_path, setting if action == "run" else None,
                                   index_lock, cancel)).start()
        except BaseException:
            event_trimmer.ACTIVE.pop(path, None)
            if index_lock is not None:
                os.close(index_lock)
            REPAIR_LOCK.release()
            raise
        return data


class ExplorerRequestHandler(BaseHTTPRequestHandler):
    """ファイルマネージャー画面のHTTP要求を処理する。"""

    roots: list[Path] = []
    storage = None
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
        if url.path == "/ebook-reader":
            self._serve_ebook_reader()
            return
        if url.path == "/api/comparisons/status":
            self._send_json(200, {"progress": _comparison_progress(_query_value(query, "id"))})
            return
        if url.path == "/api/file-operations/status":
            with _FILE_OPERATION_PROGRESS_LOCK:
                progress = _FILE_OPERATION_PROGRESS.get(_query_value(query, "id"))
            with _OPERATION_CONDITION:
                running = _OPERATION_COUNT > 0
            self._send_json(200, {"running": running, "progress": {"done": progress[0], "total": progress[1]} if progress else None})
            return
        if url.path == "/locale.js" or url.path in STATIC_FILES:
            if url.path == "/locale.js":
                content_type = "text/javascript; charset=utf-8"
                body = read_ui_language(self.headers.get("Cookie", ""))
            else:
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
        if url.path in {"/api/sync", "/api/rag/index"}:
            self._send_json(200, sync_state(self.rag_state_path))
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
        if url.path == "/api/roots":
            # 検索結果の表示名は設定から取得し、共有先の稼働状態の確認は一覧側に任せる。
            names = self.storage.names() if self.storage else [root.name or str(root) for root in self.roots]
            self._send_json(200, {"names": names})
            return
        if url.path == "/api/settings/video-decode":
            self._video_decode_settings()
            return
        if url.path == "/api/storage/connections":
            if not self.storage or not self._local_storage_request():
                self._send_json(403, {"error": "ストレージ設定はNookの動作するPCで開いてください"})
            else:
                self._send_json(200, {"connections": self.storage.describe()})
            return
        try:
            item_path = _query_value(query, "path")
            preview_routes = {
                "/api/file", "/api/thumb", "/api/thumb/detail", "/api/comic", "/api/comic/image", "/api/comic/page", "/api/info",
            }
            trash_preview = ""
            if item_path and url.path in preview_routes | {"/api/list", "/api/comic/images", "/api/video/repairable"}:
                with closing(open_ledger(self.ledger_path)) as connection:
                    identity = _query_value(query, "trash")
                    if identity and url.path in preview_routes:
                        trash_preview = _require_trash_preview(self.roots, connection, item_path, identity)
                    else:
                        _require_visible(self.roots, connection, item_path)
            if url.path == "/api/trash":
                with closing(open_ledger(self.ledger_path)) as connection:
                    self._send_json(200, {"entries": trash_entries(self.roots, connection)})
                return
            if url.path == "/api/event-trimmer":
                self._send_json(200, event_trimmer_status(self.roots, self.ledger_path))
                return
            if url.path == "/api/search/shared-groups":
                directory = self.ledger_path.parent / "similar-group-shares"
                try:
                    starred = starred_paths(load_stars(self.stars_path))
                    star_error = ""
                except RuntimeError as error:
                    starred, star_error = {}, str(error)
                view = load_shared_group_view(directory, _query_value(query, "id"), self.roots, self.ledger_path, starred)
                if star_error:
                    view["star_error"] = star_error
                self._send_json(200, view)
                return
            if url.path == "/api/search/shared-results":
                directory = self.ledger_path.parent / "search-result-shares"
                self._send_json(200, load_shared_search_result(
                    directory, _query_value(query, "id"), self.roots, self.ledger_path,
                ))
                return
            if url.path == "/api/tags":
                selected = query.get("tag", [])
                try:
                    data = tag_store.load(self.stars_path)
                except RuntimeError as error:
                    self._send_json(500, {"error": str(error)})
                    return
                with closing(open_visible_ledger(self.ledger_path)) as connection:
                    result = tag_view(self.roots, connection, data, selected, _query_value(query, "scope"))
                self._send_json(200, result)
                return
            if url.path in {"/api/list", "/api/stars", "/api/all"}:
                # ★の保存ファイルが読めなくても一覧は表示し、理由を添える。
                star_error = ""
                try:
                    stars = load_stars(self.stars_path)
                except RuntimeError as error:
                    stars, star_error = [], str(error)
                connection = open_visible_ledger(self.ledger_path)
                try:
                    if url.path == "/api/list":
                        data = list_directory(
                            self.roots, connection, _query_value(query, "path"), starred_paths(stars)
                        )
                        if self.storage and not data["path"]:
                            for entry, name in zip(data["entries"], self.storage.names()):
                                entry["name"] = name
                    elif url.path == "/api/all":
                        data = list_all_files(self.roots, connection, starred_paths(stars), _query_value(query, "scope"))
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
                file_path = resolve_target(self.roots, _query_value(query, "path"))
                if _query_value(query, "ebook") == "1":
                    self._check_ebook(file_path)
                self._serve_file(file_path)
                return
            if url.path == "/api/thumb":
                self._serve_thumb(item_path, _query_value(query, "variant"), previewing=trash_preview)
                return
            if url.path == "/api/thumb/detail":
                data = thumbnail_detail(self.roots, self.ledger_path, _query_value(query, "path"))
                cache_control = f"private, max-age={THUMB_CACHE_SECONDS}" if data and _query_value(query, "v") else "no-store"
                self._send_json(200, data, cache_control=cache_control)
                return
            if url.path == "/api/comic":
                path = _query_value(query, "path")
                if Path(path).suffix.casefold() == ".pdf":
                    source = resolve_target(self.roots, path)
                    self._send_json(200, {"pages": pdf_comic_info(source)})
                    return
                directory, pages = ensure_comic(
                    self.roots, path, self.comic_cache_path
                )
                self._send_json(200, {"pages": len(pages), "key": directory.name})
                return
            if url.path == "/api/comic/images":
                # 画像と同じフォルダーの画像の並び（★付きの情報込み）。★が読めなくても並びは返す。
                try:
                    stars = load_stars(self.stars_path)
                except RuntimeError:
                    stars = []
                connection = open_visible_ledger(self.ledger_path)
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
                found = locate_path(self.roots, _query_value(query, "path"))
                with closing(open_ledger(self.ledger_path)) as connection:
                    _require_visible(self.roots, connection, found["path"])
                self._send_json(200, found)
                return
            if url.path == "/api/info":
                # プレビューの情報ボタンに、ファイルに付いたタグの名前も添える。
                path = _query_value(query, "path")
                try:
                    stored = tag_store.load(self.stars_path)
                except RuntimeError:
                    stored = {"stars": []}
                with closing(open_visible_ledger(self.ledger_path)) as connection:
                    tags = tag_view(self.roots, connection, stored, [])
                tag_ids = tags["assignments"].get(path, [])
                names = ", ".join(tag["name"] for tag in tags["tags"] if tag["id"] in tag_ids)
                connection = open_ledger(self.ledger_path)
                try:
                    data = file_info(self.roots, connection, {}, path)
                finally:
                    connection.close()
                for section in data.get("sections", []):
                    section["items"] = [("タグ", names or "なし") if label == "★" else (label, value)
                                        for label, value in section["items"]]
                self._send_json(200, data)
                return
            if url.path == "/api/video/repairable":
                self._send_json(200, video_repair_info(
                    self.roots, _query_value(query, "path"), motion=_query_value(query, "motion") == "1",
                ))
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
        if self.path == "/api/settings/video-decode":
            self._video_decode_settings(save=True)
            return
        if self.path == "/api/storage/connections":
            self._add_storage_connection()
            return
        if urlsplit(self.path).path in {"/api/uploads/file", "/api/uploads/index", "/api/uploads/undo"}:
            self._handle_dropped_files()
            return
        if self.path in {"/api/trash/empty", "/api/trash/restore", "/api/undo"}:
            self._handle_trash_action()
            return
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
        if self.path in {"/api/search/shared-groups", "/api/search/shared-results"}:
            try:
                if self.headers.get_content_type() != "application/json":
                    raise ExplorerError("JSONで共有する結果を指定してください", 415)
                result = self._read_json(max_size=SHARED_RESULT_BODY_SIZE)
                if self.path == "/api/search/shared-groups":
                    directory = self.ledger_path.parent / "similar-group-shares"
                    if "operations" in result:
                        result_id = result.get("id")
                        operations = result["operations"]
                        if not isinstance(result_id, str) or not isinstance(operations, list):
                            raise ExplorerError("類似グループの操作結果が不正です")
                        save_shared_group_operations(directory, result_id, operations)
                    else:
                        result_id = save_shared_group_result(directory, result)
                else:
                    result_id = save_shared_search_result(self.ledger_path.parent / "search-result-shares", result)
                self._send_json(200, {"id": result_id})
            except ExplorerError as error:
                self._send_json(error.status, {"error": str(error)})
            except OSError as error:
                self._send_json(500, {"error": _message(error)})
            return
        if self.path == "/api/event-trimmer/upload":
            self._handle_event_trimmer_upload()
            return
        if self.path == "/api/event-trimmer":
            try:
                if self.headers.get_content_type() != "application/json":
                    raise ExplorerError("Eventトリマーの操作はJSONで指定してください", 415)
                self._send_json(200, event_trimmer_action(
                    self.roots, self.ledger_path, self.rag_state_path, self._read_json(),
                ))
            except ExplorerError as error:
                self._send_json(error.status, {"error": str(error)})
            except ValueError as error:
                self._send_json(400, {"error": str(error)})
            except (OSError, sqlite3.Error) as error:
                self._send_json(500, {"error": _message(error)})
            return
        if self.path in {"/api/sync", "/api/rag/index"}:
            try:
                if self.storage:
                    self.storage.restore()
                options = {"full_roots": self.storage.remote_roots()} if self.storage else {}
                self._send_json(200, start_sync(self.roots, self.ledger_path, self.rag_state_path, **options))
            except ExplorerError as error:
                self._send_json(error.status, {"error": str(error)})
            except OSError:
                self._send_json(503, {"error": "ストレージの接続を確認できないため、同期を開始できません"})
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
                    with closing(open_visible_ledger(self.ledger_path)) as connection:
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
                path = str(self._read_json().get("path", ""))
                with closing(open_ledger(self.ledger_path)) as connection:
                    _require_visible(self.roots, connection, path)
                windows_path = open_in_windows(self.roots, path)
                self._send_json(200, {"windows_path": windows_path})
            except ExplorerError as error:
                self._send_json(error.status, {"error": str(error)})
            except OSError as error:
                self._send_json(500, {"error": _message(error)})
            return
        if self.path not in {
            "/api/delete", "/api/duplicates/delete", "/api/paste", "/api/move", "/api/rename",
            "/api/stars", "/api/tags", "/api/video/repair", "/api/mkdir",
        }:
            self.send_error(404)
            return
        # 操作中は同期が書き込みを待つ（同期は約0.5秒ごとに確定するので、操作の書き込みもすぐ通る）。
        change_lock = nullcontext() if self.path in {"/api/video/repair", "/api/tags", "/api/stars"} else _DROP_FILES_LOCK
        with ledger_operation(), change_lock:
            connection = None
            try:
                body = self._read_json()
                connection = open_ledger(self.ledger_path)
                if self.path in {"/api/delete", "/api/paste", "/api/move"}:
                    batch = uuid.uuid4().hex
                    paths = _string_list(body.get("paths" if self.path == "/api/delete" else "sources"))
                    destination = str(body.get("destination", ""))
                    with _track_file_operation(body.get("progress_id"), len(paths)) as report:
                        if self.path == "/api/delete":
                            mode = "delete"
                            results = mark_trash(self.roots, connection, paths, batch, report)
                        elif self.path == "/api/paste":
                            mode = "copy"
                            results = paste_entries(
                                self.roots, connection, paths, destination, self.rag_state_path,
                                report_progress=report,
                            )
                        else:
                            mode = "move"
                            results = move_entries(
                                self.roots, connection, paths, destination, self.stars_path, self.rag_state_path,
                                report_progress=report,
                            )
                    saved = any(item["ok"] for item in results) if mode == "delete" else _record_transfer_undo(
                        self.roots, connection, batch, mode, destination, results,
                    )
                    self._send_json(200, {"results": results, "undo": {"batch": batch, "mode": mode} if saved else None})
                elif self.path == "/api/duplicates/delete":
                    ticket_id = body.get("comparison_id")
                    batch = uuid.uuid4().hex
                    cancelled = False
                    try:
                        with _comparison_checkpoint(ticket_id, check_after=False) as check_cancelled:
                            results = delete_duplicate_files(
                                self.roots, connection, str(body.get("token", "")), self.stars_path, self.rag_state_path,
                                check_cancelled=check_cancelled, report_progress=_comparison_reporter(ticket_id),
                                trash_batch=batch,
                            )
                    except _ComparisonCancelled as error:
                        cancelled = True
                        results = error.results or []
                    self._send_json(200, {"cancelled": cancelled, "results": results,
                                          "undo": {"batch": batch, "mode": "delete"} if any(item["ok"] for item in results) else None})
                elif self.path == "/api/tags":
                    self._send_json(200, tag_action(self.roots, connection, self.stars_path, body))
                elif self.path == "/api/stars":
                    _require_visible(self.roots, connection, str(body.get("path", "")))
                    update_star(
                        self.roots, connection, self.stars_path,
                        str(body.get("action", "")), str(body.get("path", "")), body.get("level"),
                    )
                    self._send_json(200, {"ok": True})
                elif self.path == "/api/mkdir":
                    _require_visible(self.roots, connection, str(body.get("path", "")))
                    new_path = create_folder(
                        self.roots, connection, str(body.get("path", "")), str(body.get("name", ""))
                    )
                    self._send_json(200, {"path": new_path})
                elif self.path == "/api/video/repair":
                    _require_visible(self.roots, connection, str(body.get("path", "")))
                    repair_video(self.roots, connection, str(body.get("path", "")), expected_kind=str(body.get("kind", "")))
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

    def _local_storage_request(self) -> bool:
        """ストレージ管理はサーバーPCのローカルURLで受け付ける。"""
        port = self.server.server_port
        host = self.headers.get("Host", "").lower()
        return host in {f"localhost:{port}", f"127.0.0.1:{port}", f"[::1]:{port}"}

    def _video_decode_settings(self, *, save: bool = False) -> None:
        """動画登録時に使う復号スレッド数を取得・保存する。"""
        try:
            if (not self.storage or not self._local_storage_request()
                    or (save and self.headers.get("Origin") != f"http://{self.headers.get('Host')}")):
                raise ExplorerError("設定はNookの動作するPCで開いてください", 403)
            if save:
                if self.headers.get_content_type() != "application/json":
                    raise ExplorerError("操作をJSONで指定してください", 415)
                body = self._read_json()
                if "threads" not in body:
                    raise ExplorerError("スレッド数を指定してください", 400)
                settings = self.storage.save_video_decode_threads(body["threads"])
            else:
                settings = env_file.video_decode_settings(self.storage.config_path)
            self._send_json(200, settings)
        except ExplorerError as error:
            self._send_json(error.status, {"error": str(error)})
        except (OSError, ValueError) as error:
            self._send_json(400 if save else 500, {"error": _message(error)})

    def _add_storage_connection(self) -> None:
        """認証済みの追加要求を処理し、既存ルートの順序を維持する。"""
        try:
            if (not self.storage or not self._local_storage_request()
                    or self.headers.get("Origin") != f"http://{self.headers.get('Host')}"):
                raise ExplorerError("ストレージ設定はNookの動作するPCで開いてください", 403)
            if self.headers.get_content_type() != "application/json":
                raise ExplorerError("操作をJSONで指定してください", 415)
            body = self._read_json()
            if not self.storage.authorized(body.get("code")):
                raise ExplorerError("管理用コードが一致しません", 403)
            index = self.storage.add(body)
            type(self).roots = self.storage.roots()
            self._send_json(201, {"root": str(index), "names": self.storage.names()})
        except ExplorerError as error:
            self._send_json(error.status, {"error": str(error)})
        except (OSError, ValueError) as error:
            self._send_json(400, {"error": _message(error)})

    def _handle_trash_action(self) -> None:
        """確認済みの完全削除、または取り消しを実行する。"""
        try:
            if self.headers.get_content_type() != "application/json":
                raise ExplorerError("操作をJSONで指定してください", 415)
            body = self._read_json()
            with ledger_operation():
                lock = rag_job._try_lock(rag_job.lock_path(self.rag_state_path), wait=True) if self.rag_state_path else None
                try:
                    with _DROP_FILES_LOCK, closing(open_ledger(self.ledger_path)) as connection:
                        if self.path == "/api/trash/empty":
                            ids = _string_list(body.get("ids"))
                            with _track_file_operation(body.get("progress_id"), len(ids)) as report:
                                data = {"results": empty_trash(self.roots, connection, ids, self.stars_path, self.rag_state_path, report)}
                        elif self.path == "/api/trash/restore":
                            data = restore_trash(self.roots, connection, _string_list(body.get("ids")))
                        else:
                            batch = _drop_batch(body.get("batch"))
                            mode = body.get("mode")
                            if mode not in ("upload", "delete", "copy", "move"):
                                raise ExplorerError("取り消す操作が不正です")
                            data = undo_file_action(self.roots, connection, batch, mode, self.stars_path, self.rag_state_path)
                            group = body.get("group")
                            if isinstance(group, str) and SHARED_RESULT_ID.fullmatch(group) and mode in ("move", "delete"):
                                operations = [{"path": item["path"], "operationStatus": ""} for item in data["results"] if item["ok"]]
                                if operations:
                                    try:
                                        save_shared_group_operations(self.ledger_path.parent / "similar-group-shares", group, operations)
                                    except (ExplorerError, OSError) as error:
                                        data["warning"] = _message(error)
                finally:
                    if lock is not None:
                        os.close(lock)
            self._send_json(200, data)
        except ExplorerError as error:
            self._send_json(error.status, {"error": str(error)})
        except (OSError, RuntimeError, sqlite3.Error) as error:
            self._send_json(500, {"error": _message(error)})

    def _handle_dropped_files(self) -> None:
        """外部からのファイル受信・検索登録・取り消しを処理する。"""
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        try:
            with ledger_operation():
                if url.path == "/api/uploads/file":
                    if self.headers.get_content_type() != "application/octet-stream":
                        raise ExplorerError("ファイルのデータを読み取れません", 415)
                    try:
                        length = int(self.headers.get("Content-Length", "-1"))
                    except ValueError as error:
                        raise ExplorerError("ファイルサイズが不正です") from error
                    self.connection.settimeout(60)
                    data = save_dropped_file(
                        self.roots, self.ledger_path, _query_value(query, "destination"), _query_value(query, "name"),
                        _query_value(query, "batch"), self.rfile, length, track_rag=self.rag_state_path is not None,
                    )
                else:
                    if self.headers.get_content_type() != "application/json":
                        raise ExplorerError("追加操作をJSONで指定してください", 415)
                    body = self._read_json()
                    batch = _drop_batch(body.get("batch"))
                    if url.path == "/api/uploads/index":
                        data = index_dropped_files(self.roots, self.ledger_path, self.rag_state_path, batch, body.get("progress_id"))
                    else:
                        lock = None
                        if self.rag_state_path is not None:
                            lock = rag_job._try_lock(rag_job.lock_path(self.rag_state_path), wait=True)
                        try:
                            with _DROP_FILES_LOCK, closing(open_ledger(self.ledger_path)) as connection:
                                data = undo_dropped_files(self.roots, connection, batch, self.stars_path, self.rag_state_path)
                        finally:
                            if lock is not None:
                                os.close(lock)
            self._send_json(200, data)
        except ExplorerError as error:
            self._send_json(error.status, {"error": str(error)})
        except (OSError, RuntimeError, sqlite3.Error) as error:
            self._send_json(500, {"error": _message(error)})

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
                connection = open_visible_ledger(self.ledger_path)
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
            connection = open_visible_ledger(self.ledger_path)
            scope = _query_value(query, "scope")
            if path == "/api/search/name":
                data = search_names(self.roots, connection, _query_value(query, "q"), scope, starred)
            elif self.rag_state_path is None:
                raise ExplorerError("内容検索は無効です", 503)
            elif path == "/api/search/groups":
                data = search_similar_groups(
                    self.roots, connection, _query_value(query, "path"), self.rag_state_path,
                )
            else:
                ticket_id = _query_value(query, "progress_id") or None
                with _comparison_checkpoint(ticket_id):
                    report = _comparison_reporter(ticket_id)
                    if path == "/api/search/content":
                        data = search_contents(
                            self.roots, connection, _query_value(query, "q"), scope, starred, self.rag_state_path,
                            report_progress=report, exact_epub_only=_query_value(query, "epub_exact") == "1",
                        )
                    else:
                        data = search_similar(
                            self.roots, connection, _query_value(query, "path"), scope, starred, self.rag_state_path,
                            report_progress=report,
                        )
            if star_error:
                data["star_error"] = star_error
            self._send_json(200, data)
        except ExplorerError as error:
            self._send_json(error.status, {"error": str(error)})
        except _ComparisonCancelled:
            self._send_json(409, {"error": "検索を中止しました"})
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
            with closing(open_visible_ledger(self.ledger_path)) as connection:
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

    def _handle_event_trimmer_upload(self) -> None:
        """PCから選択した見本を保存し、設定と一緒に確定する。"""
        from file_manager.content_search.indexer import file_kind

        uploaded = None
        try:
            if self.headers.get_content_type() != "application/octet-stream":
                raise ExplorerError("見本ファイルを読み取れません", 415)
            length = int(self.headers.get("Content-Length", "0"))
            if length > MAX_REFERENCE_BODY:
                raise ExplorerError("見本ファイルの上限は256 MiBです", 413)
            if length < 1:
                raise ExplorerError("見本ファイルに内容がありません")
            name = unquote(self.headers.get("X-Event-Filename", "")).replace("\\", "/").rsplit("/", 1)[-1]
            if not name or len(name) > 255 or any(ord(char) < 32 for char in name) or file_kind(name) is None:
                raise ExplorerError("類似検索に使える見本ファイルを選んでください")
            options = json.loads(unquote(self.headers.get("X-Event-Options", "")))
            if not isinstance(options, dict) or options.get("action") != "save":
                raise ExplorerError("Eventトリマーの設定を読み取れません")
            values = event_trimmer.settings_values({**options, "reference": name})
            if values["scope"] is not None:
                _event_scope(self.roots, values["scope"])
            uploaded = event_trimmer.store_reference(self.ledger_path, Path(name).suffix.casefold(), self.rfile, length)
            data = event_trimmer_action(self.roots, self.ledger_path, self.rag_state_path, options, upload=(uploaded, name))
            uploaded = None
            self._send_json(200, data)
        except ExplorerError as error:
            self._send_json(error.status, {"error": str(error)})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
        except (OSError, sqlite3.Error) as error:
            self._send_json(500, {"error": _message(error)})
        finally:
            _event_remove_reference_asset(self.ledger_path, uploaded)

    def _read_json(self, *, max_size: int = MAX_BODY_SIZE) -> dict:
        """JSON本文を読む。"""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError as error:
            raise ExplorerError("リクエストのサイズが不正です") from error
        if length < 0:
            raise ExplorerError("リクエストのサイズが不正です")
        if length > max_size:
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

    def _serve_thumb(self, virtual_path: str, variant: str = "", *, previewing: str = "") -> None:
        """サムネイルを（なければ作って）返す。URLに更新日時が入るのでブラウザにキャッシュさせる。"""
        connection = None
        try:
            try:
                connection = open_visible_ledger(self.ledger_path, previewing=previewing)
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
        content_type = {"png": "image/png", "svg": "image/svg+xml"}.get(thumb.suffix.lstrip("."), "image/jpeg")
        self.send_header("Content-Type", content_type)
        self.send_header("X-Content-Type-Options", "nosniff")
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
        path = _query_value(query, "path")
        if Path(path).suffix.casefold() == ".pdf":
            source = resolve_target(self.roots, path)
            body = pdf_comic_page(source, page, _query_value(query, "size"), self.comic_cache_path)
            self._send_comic_image(body, "image/jpeg")
            return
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
            page_path = comic_page(self.roots, path, page, self.comic_cache_path)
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
        self._send_comic_image(body, content_type or "application/octet-stream")

    def _send_comic_image(self, body: bytes, content_type: str) -> None:
        """コミックビュワーのページ画像を返す。"""
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", f"private, max-age={THUMB_CACHE_SECONDS}")
        self.end_headers()
        self.wfile.write(body)

    def _serve_ebook_reader(self) -> None:
        """電子書籍の内容を表示するフレームに、許可したスクリプトだけを読み込ませる。"""
        nonce = uuid.uuid4().hex
        body = read_ui_asset("ebook-reader.html").replace(b"__NOOK_NONCE__", nonce.encode("ascii"))
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", (
            f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'self' 'unsafe-inline' blob: data:; "
            "img-src blob: data:; font-src blob: data:; media-src blob: data:; frame-src blob:; connect-src blob: data:; "
            "frame-ancestors 'self'; base-uri 'none'; form-action 'none'"
        ))
        self.end_headers()
        self.wfile.write(body)

    def _check_ebook(self, path: Path) -> None:
        """電子書籍の拡張子とEPUBの暗号化設定を配信前に確認する。"""
        suffix = path.suffix.casefold()
        if not path.is_file() or suffix not in (".epub", ".azw3", ".mobi"):
            raise ExplorerError("電子書籍として開けない項目です", 404)
        if suffix == ".epub":
            from rag.ebook import check_epub_protection

            try:
                with zipfile.ZipFile(path) as archive:
                    check_epub_protection(archive)
            except (OSError, ValueError, SyntaxError, zipfile.BadZipFile) as error:
                raise ExplorerError(f"EPUBを読み込めません: {_message(error)}", 422) from error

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
        if content_type == "image/svg+xml":
            # アップロードされたSVGを直接開いても、Nookのオリジンでスクリプトを実行させない。
            self.send_header("Content-Security-Policy", "sandbox")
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
    global LOCAL_THUMB_CACHE
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    parser = argparse.ArgumentParser(description="共有フォルダーのファイルマネージャー")
    parser.add_argument("--host", default="127.0.0.1", help="待ち受けアドレス")
    parser.add_argument("--port", type=int, default=8766, help="待ち受けポート")
    parser.add_argument(
        "--roots", type=Path, default=ROOTS_CONFIG_PATH, help="共有フォルダーを書いた設定ファイル（nook.config.json）"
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
    # 登録ワーカーも、サーバーに指定された同じストレージ設定を使う。
    os.environ["NOOK_CONFIG_FILE"] = str(arguments.roots.resolve())

    LOCAL_THUMB_CACHE = local_thumb_cache(arguments.roots, arguments.ledger)
    initial_roots = load_roots(arguments.roots)
    storage = storage_connections.Connections(arguments.ledger.with_suffix(".storage"), initial_roots, arguments.roots)
    storage.restore()
    ExplorerRequestHandler.storage = storage
    ExplorerRequestHandler.roots = storage.roots()
    ExplorerRequestHandler.ledger_path = arguments.ledger
    ExplorerRequestHandler.stars_path = arguments.stars
    ExplorerRequestHandler.comic_cache_path = arguments.comic_cache
    ExplorerRequestHandler.rag_state_path = rag_state.current_state_path(arguments.rag_state)
    try:
        event_trimmer_status(ExplorerRequestHandler.roots, arguments.ledger)
    except (OSError, ValueError, sqlite3.Error):
        LOGGER.exception("Eventトリマーの中断状態を確認できません")
    server = ThreadingHTTPServer((arguments.host, arguments.port), ExplorerRequestHandler)
    server.daemon_threads = True
    print(f"ファイルマネージャー: http://localhost:{arguments.port}/")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
