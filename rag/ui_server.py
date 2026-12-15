"""RAG検索テスト画面のローカルWebサーバー。"""

import argparse
import hashlib
import json
import logging
import mimetypes
import sys
import subprocess
import tempfile
import threading
import time
import uuid
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote

# 定数: src配下のRAG実装を読み込むためのパス。
PROJECT_DIRECTORY = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_DIRECTORY / "src"))

from rag_poc.archive import extract_archive, is_archive
from rag_poc.config import DATA_ROOTS, TEMP_ROOT, TEXT_CHUNK_OVERLAP, TEXT_CHUNK_SIZE
from rag_poc.duplicates import validate_delete_paths
from rag_poc.indexer import index_directory
from rag_poc.pdf import PDF_RENDER_LOCK
from rag_poc.searcher import search_many

# 定数: 検索APIの診断ログ。
LOGGER = logging.getLogger(__name__)

# 定数: 画面から検索クエリとして受け付ける拡張子。
ALLOWED_QUERY_EXTENSIONS = {
    ".txt",
    ".jpg",
    ".jpeg",
    ".png",
    ".mp4",
    ".mov",
    ".mkv",
    ".avi",
    ".webm",
    ".pdf",
    ".xlsx",
    ".zip",
    ".rar",
}
# 定数: 検索結果プレビューで配信する登録対象の拡張子。
ALLOWED_PREVIEW_EXTENSIONS = {
    ".pdf",
    ".txt",
    ".jpg",
    ".jpeg",
    ".png",
    ".mp4",
    ".mov",
    ".mkv",
    ".avi",
    ".webm",
}
# 定数: ブラウザー再生用に変換する動画拡張子。
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}
# 定数: ブラウザへ返す静的ファイルとMIMEタイプ。
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/ui.css": ("ui.css", "text/css; charset=utf-8"),
    "/ui.js": ("ui.js", "text/javascript; charset=utf-8"),
}
# 状態: インデックス更新ジョブの共有状態。
INDEX_JOB_STATE = {
    "status": "idle",
    "processed": 0,
    "total": 0,
    "current_file": "",
    # 今の工程（"check"=登録前の変更確認、"index"=登録）と、確認済みの件数。
    "phase": "",
    "checked": 0,
    "logs": [],
    "summary": None,
    "error": "",
}
# 状態: インデックス更新ジョブと重複処理ジョブの共有状態を保護するロック。
INDEX_JOB_LOCK = threading.Lock()
# 状態: 重複グルーピング・削除ジョブの共有状態（INDEX_JOB_LOCKで保護）。
DUPLICATE_JOB_STATE = {
    "status": "idle",
    "mode": "",
    "phase": "",
    "processed": 0,
    "total": 0,
    "percent": 0,
    "current_file": "",
    "logs": [],
    "groups": None,
    "summary": None,
    "error": "",
}
# 定数: 重複処理の進捗で各段階が占める割合（読み込み・比較・詳細取得・削除）。
DUPLICATE_PHASE_RANGES = {
    "load": (0, 80), "compare": (80, 95), "details": (95, 100), "delete": (0, 100),
}
# 状態: 動画の長さのキャッシュ（パス・サイズ・更新日時→秒数）。
DURATION_CACHE: dict[tuple[str, int, int], float | None] = {}
# 状態: 動画の長さキャッシュを保護するロック。
DURATION_CACHE_LOCK = threading.Lock()
# 定数: 画面から検索したときの表示件数。
UI_SEARCH_LIMIT = 100
# 定数: ★を付けた検索結果の保存先（TEMP_ROOTの親＝ランタイム領域。一時領域の掃除対象外）。
STARS_PATH = TEMP_ROOT.parent / "ui_stars.json"
# 状態: ★保存ファイルの読み書きを保護するロック。
STARS_LOCK = threading.Lock()
# 定数: JSONリクエスト本文の上限バイト数。
MAX_JSON_BODY_BYTES = 2 * 1024 * 1024
# 状態: 同時処理時も検索（GPU推論）を1件ずつ実行するためのロック。
SEARCH_LOCK = threading.Lock()
# 定数: サムネイルの最大辺（表示120pxの高解像度画面向けに2倍）。
THUMBNAIL_MAX_SIDE = 240
# 定数: サムネイル画像を作る拡張子。
THUMBNAIL_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}
# 定数: サムネイル生成方式の版。生成方法を変えたら更新してキャッシュを作り直す。
THUMBNAIL_VERSION = "v1"


def _render_thumbnail(source_path: Path, target_path: Path, time_value: float, page: int) -> None:
    """拡張子に応じて画像・動画フレーム・PDFページの縮小JPEGを作る。"""
    suffix = source_path.suffix.casefold()
    if suffix in THUMBNAIL_IMAGE_EXTENSIONS:
        from PIL import Image

        with Image.open(source_path) as image:
            image.thumbnail((THUMBNAIL_MAX_SIDE, THUMBNAIL_MAX_SIDE))
            with image.convert("RGB") as rgb:
                rgb.save(target_path, format="JPEG", quality=80)
        return
    if suffix in VIDEO_EXTENSIONS:
        command = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{max(time_value, 0.0):.3f}",
            "-i",
            str(source_path),
            "-frames:v",
            "1",
            "-vf",
            f"scale='min({THUMBNAIL_MAX_SIDE},iw)':-2",
            "-q:v",
            "5",
            "-f",
            "image2",
            str(target_path),
        ]
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        if completed.returncode != 0 or not target_path.is_file() or target_path.stat().st_size == 0:
            detail = completed.stderr.strip() or "フレームを取り出せませんでした"
            raise RuntimeError(f"動画のサムネイルを作れません: {detail}")
        return
    if suffix == ".pdf":
        import pypdfium2 as pdfium
        from contextlib import closing

        with PDF_RENDER_LOCK:
            try:
                with closing(pdfium.PdfDocument(str(source_path))) as document:
                    index = min(max(page, 1), len(document)) - 1
                    if index < 0:
                        raise RuntimeError("PDFにページがありません")
                    with closing(document[index]) as pdf_page:
                        width, height = pdf_page.get_size()
                        scale = THUMBNAIL_MAX_SIDE / max(width, height, 1)
                        with closing(pdf_page.render(scale=scale)) as bitmap:
                            with bitmap.to_pil() as image, image.convert("RGB") as rgb:
                                rgb.save(target_path, format="JPEG", quality=80)
            except pdfium.PdfiumError as error:
                raise RuntimeError(f"PDFのサムネイルを作れません: {error}") from error
        return
    raise ValueError("サムネイルに未対応の形式です")


def _thumbnail_for(
    source_path: Path, cache_identity: str, time_value: float, page: int
) -> Path:
    """サムネイルをキャッシュから返し、無ければ生成して保存する。"""
    cache_root = TEMP_ROOT / "thumbnail_cache"
    cache_root.mkdir(parents=True, exist_ok=True)
    cache_key = hashlib.sha256(
        f"{THUMBNAIL_VERSION}:{cache_identity}:{time_value:.3f}:{page}".encode("utf-8")
    ).hexdigest()
    cached_path = cache_root / f"{cache_key}.jpg"
    if cached_path.is_file() and cached_path.stat().st_size > 0:
        return cached_path
    temporary_path = cache_root / f"{cache_key}.{uuid.uuid4().hex}.tmp.jpg"
    try:
        _render_thumbnail(source_path, temporary_path, time_value, page)
        temporary_path.replace(cached_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return cached_path


def _star_key(path: str, archive_member: str | None) -> str:
    """★の記録単位（パス＋ZIP内ファイル名）を表すキーを作る。"""
    return f"{path}\n{archive_member or ''}"


def _load_stars() -> list[dict]:
    """★の一覧を読み込む。未作成なら空、壊れていればエラーにして上書きを防ぐ。"""
    if not STARS_PATH.is_file():
        return []
    try:
        data = json.loads(STARS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"★の保存ファイルを読み込めません: {error}") from error
    stars = data.get("stars") if isinstance(data, dict) else None
    if not isinstance(stars, list):
        raise RuntimeError("★の保存ファイルの形式が正しくありません")
    return stars


def _save_stars(stars: list[dict]) -> None:
    """★の一覧を一時ファイル経由で置き換え保存する。"""
    STARS_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = STARS_PATH.with_name(f"{STARS_PATH.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary_path.write_text(
            json.dumps({"version": 1, "stars": stars}, ensure_ascii=False),
            encoding="utf-8",
        )
        temporary_path.replace(STARS_PATH)
    finally:
        temporary_path.unlink(missing_ok=True)


def _update_stars(request: dict) -> list[dict]:
    """★の追加・解除を適用し、新しい順の一覧を返す。"""
    action = request.get("action")
    if action == "add":
        result = request.get("result")
        if not isinstance(result, dict) or not isinstance(result.get("path"), str) or not result["path"]:
            raise ValueError("★を付ける検索結果が正しくありません")
        key = _star_key(result["path"], result.get("archive_member"))
    elif action == "remove":
        path = request.get("path")
        if not isinstance(path, str) or not path:
            raise ValueError("★を外す対象が正しくありません")
        key = _star_key(path, request.get("archive_member"))
    else:
        raise ValueError("未対応の★操作です")

    with STARS_LOCK:
        stars = [star for star in _load_stars() if star.get("key") != key]
        if action == "add":
            stars.insert(
                0,
                {
                    "key": key,
                    "starred_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    "result": result,
                },
            )
        _save_stars(stars)
    return stars


def _record_index_progress(progress: dict) -> None:
    """インデクサの進捗とログを共有状態へ反映する。"""
    event = progress.get("event")
    message = str(progress.get("message", ""))
    with INDEX_JOB_LOCK:
        if event == "started":
            INDEX_JOB_STATE["processed"] = 0
            INDEX_JOB_STATE["total"] = int(progress.get("total", 0))
        elif event == "file_started":
            INDEX_JOB_STATE["current_file"] = Path(
                str(progress.get("path", ""))
            ).name
            INDEX_JOB_STATE["phase"] = "check" if progress.get("phase") == "check" else "index"
            if progress.get("phase") == "check":
                INDEX_JOB_STATE["checked"] = int(progress.get("checked", 0))
        elif event == "check_completed":
            INDEX_JOB_STATE["phase"] = "index"
            INDEX_JOB_STATE["current_file"] = ""
        elif event == "file_completed":
            INDEX_JOB_STATE["processed"] = int(progress.get("processed", 0))
            INDEX_JOB_STATE["total"] = int(progress.get("total", 0))
            INDEX_JOB_STATE["current_file"] = ""

        if message:
            level = "error" if progress.get("result") == "error" else "info"
            INDEX_JOB_STATE["logs"].append(
                {"message": message, "level": level}
            )


def _video_duration(path: Path, size: int, mtime_ns: int) -> float | None:
    """ffprobeで動画の長さ（秒）を取得し、パス・サイズ・更新日時でキャッシュする。"""
    cache_key = (str(path), size, mtime_ns)
    with DURATION_CACHE_LOCK:
        if cache_key in DURATION_CACHE:
            return DURATION_CACHE[cache_key]
    command = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path),
    ]
    duration = None
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, check=False, timeout=30
        )
        if completed.returncode == 0:
            value = float(completed.stdout.strip().splitlines()[0])
            if value >= 0:
                duration = value
        else:
            LOGGER.warning("duration.failed path=%s error=%s", path, completed.stderr.strip())
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired) as error:
        LOGGER.warning("duration.failed path=%s error=%s", path, error)
    with DURATION_CACHE_LOCK:
        DURATION_CACHE[cache_key] = duration
    return duration


def _resolve_in_data_roots(value: str) -> Path:
    """パスを正規化し、検索対象フォルダーのどれかの配下であることを確認する。"""
    path = Path(value).resolve(strict=True)
    for data_root in DATA_ROOTS:
        try:
            path.relative_to(data_root.resolve(strict=True))
            return path
        except (OSError, ValueError):
            continue
    raise ValueError("検索対象フォルダー外のパスです")


def _with_file_details(result: dict) -> dict:
    """結果へ実ファイルのサイズと、動画（ZIP内を除く）の長さを付ける。"""
    details = {"size": None, "duration": None}
    try:
        path = _resolve_in_data_roots(str(result.get("path") or ""))
        if path.is_file():
            stat = path.stat()
            details["size"] = stat.st_size
            if result.get("type") == "video" and not result.get("archive_member"):
                details["duration"] = _video_duration(path, stat.st_size, stat.st_mtime_ns)
    except (OSError, RuntimeError, ValueError):
        pass
    return {**result, **details}


def _stars_with_details(stars: list[dict]) -> list[dict]:
    """★一覧の各結果へ、表示用のサイズと長さを付ける（保存内容は変えない）。"""
    return [
        {**star, "result": _with_file_details(star["result"])}
        if isinstance(star.get("result"), dict) else star
        for star in stars
    ]


def _job_running_locked() -> bool:
    """インデックス更新・重複処理のどちらかが実行中か返す。INDEX_JOB_LOCK取得中に呼ぶ。"""
    return INDEX_JOB_STATE["status"] == "running" or DUPLICATE_JOB_STATE["status"] == "running"


def _record_duplicate_progress(progress: dict) -> None:
    """重複処理の段階別進捗を、0〜100%の全体進捗として共有状態へ反映する。"""
    phase = str(progress.get("phase", ""))
    processed = int(progress.get("processed", 0))
    total = int(progress.get("total", 0))
    start, end = DUPLICATE_PHASE_RANGES.get(phase, (0, 100))
    ratio = processed / total if total > 0 else 0.0
    with INDEX_JOB_LOCK:
        DUPLICATE_JOB_STATE.update(
            {
                "phase": phase,
                "processed": processed,
                "total": total,
                "percent": min(100, int(start + (end - start) * ratio)),
                "current_file": str(progress.get("current_file", "")),
            }
        )
        if phase == "delete" and progress.get("path"):
            error = str(progress.get("error", ""))
            name = Path(str(progress["path"])).name
            DUPLICATE_JOB_STATE["logs"].append(
                {
                    "message": f"削除失敗: {name} - {error}" if error else f"削除完了: {name}",
                    "level": "error" if error else "info",
                }
            )


def _finish_duplicate_job(status: str, message: str, level: str, **values: object) -> None:
    """重複処理ジョブの終了状態とログを記録する。"""
    with INDEX_JOB_LOCK:
        DUPLICATE_JOB_STATE.update({"status": status, "current_file": "", **values})
        if status != "failed":
            DUPLICATE_JOB_STATE["percent"] = 100
        DUPLICATE_JOB_STATE["logs"].append({"message": message, "level": level})


def _run_grouping_job() -> None:
    """登録済みファイルを読み込み、似たファイル同士のグループを作る。"""
    try:
        from rag_poc.config import COLLECTION_NAME
        from rag_poc.duplicates import group_duplicates
        from rag_poc.storage import open_client

        client = open_client()
        try:
            groups, file_count = group_duplicates(
                client, COLLECTION_NAME, progress=_record_duplicate_progress
            )
        finally:
            client.close()
        # 表示用に、グループ内の各ファイルへサイズと動画の長さを付ける。
        detail_total = sum(len(group["files"]) for group in groups)
        detail_count = 0
        _record_duplicate_progress({"phase": "details", "processed": 0, "total": detail_total})
        for group in groups:
            for position, item in enumerate(group["files"]):
                group["files"][position] = _with_file_details(item)
                detail_count += 1
                _record_duplicate_progress({
                    "phase": "details", "processed": detail_count, "total": detail_total,
                    "current_file": item.get("name", ""),
                })
    except Exception as error:
        LOGGER.exception("duplicates.group.failed")
        _finish_duplicate_job(
            "failed", f"グルーピングに失敗しました: {error}", "error", error=str(error)
        )
        return
    _finish_duplicate_job(
        "completed",
        f"グルーピング完了: 対象 {file_count}件、グループ {len(groups)}件",
        "info",
        groups=groups,
    )


def _remove_stars_for_paths(paths: list[str]) -> None:
    """削除したファイル（ZIP内メンバー含む）の★を外す。"""
    removed = set(paths)
    with STARS_LOCK:
        stars = _load_stars()
        kept = [
            star for star in stars
            if (star.get("result") or {}).get("path") not in removed
        ]
        if len(kept) != len(stars):
            _save_stars(kept)


def _run_delete_job(paths: list[Path], requested_paths: list[str]) -> None:
    """選択ファイルを削除し、インデックスと★からも外す。"""
    try:
        from rag_poc.config import INDEX_STATE_PATH
        from rag_poc.duplicates import delete_files
        from rag_poc.indexer import _source_id
        from rag_poc.storage import delete_source_points, open_client

        client = open_client()
        try:
            summary = delete_files(
                paths,
                INDEX_STATE_PATH,
                lambda source_id: delete_source_points(client, source_id),
                _source_id,
                _record_duplicate_progress,
            )
        finally:
            client.close()
        # 画面から送られたパスと正規化後のパスの両方で★を照合する。
        deleted = set(summary["deleted"])
        resolved_by_request = {
            value: str(Path(value).resolve()) for value in requested_paths
        }
        deleted_requested = [
            value for value, resolved in resolved_by_request.items() if resolved in deleted
        ]
        _remove_stars_for_paths([*summary["deleted"], *deleted_requested])
    except Exception as error:
        LOGGER.exception("duplicates.delete.failed")
        _finish_duplicate_job(
            "failed", f"削除に失敗しました: {error}", "error", error=str(error)
        )
        return
    error_count = len(summary["errors"])
    _finish_duplicate_job(
        "completed_with_errors" if error_count else "completed",
        f"削除完了: 削除 {len(summary['deleted'])}件"
        + (f"、エラー {error_count}件" if error_count else ""),
        "error" if error_count else "info",
        summary=summary,
    )


def _run_index_job() -> None:
    """検索対象フォルダーの新規・変更ファイルを登録し、消えたファイルの登録を削除する。"""
    try:
        summary = index_directory(
            root=DATA_ROOTS,
            rebuild=False,
            progress_callback=_record_index_progress,
            prune_missing=True,
        )
    except Exception as error:
        with INDEX_JOB_LOCK:
            INDEX_JOB_STATE["status"] = "failed"
            INDEX_JOB_STATE["current_file"] = ""
            INDEX_JOB_STATE["phase"] = ""
            INDEX_JOB_STATE["error"] = str(error)
            INDEX_JOB_STATE["logs"].append(
                {"message": f"更新に失敗しました: {error}", "level": "error"}
            )
        return

    error_count = len(summary.get("errors", []))
    if error_count:
        result_message = (
            f"更新完了（一部エラー）: 登録 {summary['indexed']}件、"
            f"変更なし {summary['skipped']}件、登録削除 {summary.get('removed', 0)}件、"
            f"エラー {error_count}件"
        )
    else:
        result_message = (
            f"更新完了: 登録 {summary['indexed']}件、"
            f"変更なし {summary['skipped']}件、登録削除 {summary.get('removed', 0)}件"
        )
    with INDEX_JOB_LOCK:
        INDEX_JOB_STATE["status"] = (
            "completed_with_errors" if error_count else "completed"
        )
        INDEX_JOB_STATE["current_file"] = ""
        INDEX_JOB_STATE["phase"] = ""
        INDEX_JOB_STATE["summary"] = summary
        INDEX_JOB_STATE["logs"].append(
            {
                "message": result_message,
                "level": "error" if error_count else "info",
            }
        )


def _extract_text_query(path: Path) -> str:
    """TXT・XLSXから検索用の文字列を抽出する。"""
    suffix = path.suffix.casefold()
    if suffix == ".txt":
        return path.read_text(encoding="utf-8-sig", errors="replace")
    if suffix == ".xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(filename=path, read_only=True, data_only=True)
        try:
            rows = []
            for worksheet in workbook.worksheets:
                rows.append(worksheet.title)
                for row in worksheet.iter_rows(values_only=True):
                    values = [
                        str(value)
                        for value in row
                        if value is not None and str(value).strip()
                    ]
                    if values:
                        rows.append("\t".join(values))
            return "\n".join(rows)
        finally:
            workbook.close()
    raise ValueError(f"文字抽出に未対応の形式です: {path.name}")


def _split_text_query(text: str) -> list[str]:
    """長い文書クエリをEmbedding向けの重なり付きチャンクへ分割する。"""
    normalized_text = text.strip()
    if not normalized_text:
        return []
    if len(normalized_text) <= TEXT_CHUNK_SIZE:
        return [normalized_text]
    step = TEXT_CHUNK_SIZE - TEXT_CHUNK_OVERLAP
    return [
        normalized_text[start : start + TEXT_CHUNK_SIZE]
        for start in range(0, len(normalized_text), step)
    ]


def _filename(path: str) -> str:
    """Windows形式とLinux形式のパスから表示用ファイル名を取り出す。"""
    return path.replace("\\", "/").rsplit("/", 1)[-1]


def _create_webm_preview(source_path: Path, cache_identity: str = "") -> Path:
    """元動画をChromium再生用のVP9 WebMへ変換してキャッシュする。"""
    source_stat = source_path.stat()
    cache_root = TEMP_ROOT / "webm_preview_cache"
    cache_root.mkdir(parents=True, exist_ok=True)
    cache_identity = cache_identity or (
        f"{source_path}:{source_stat.st_size}:{source_stat.st_mtime_ns}"
    )
    cache_key = hashlib.sha256(cache_identity.encode("utf-8")).hexdigest()
    cached_path = cache_root / f"{cache_key}.webm"
    if cached_path.is_file() and cached_path.stat().st_size > 0:
        return cached_path

    temporary_path = cache_root / f"{cache_key}.{uuid.uuid4().hex}.tmp.webm"
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(source_path),
        "-map",
        "0:v:0",
        "-map",
        "0:a:0?",
        "-vf",
        "scale=w='min(1920,iw)':h=-2",
        "-c:v",
        "libvpx-vp9",
        "-deadline",
        "realtime",
        "-cpu-used",
        "8",
        "-crf",
        "32",
        "-b:v",
        "0",
        "-c:a",
        "libopus",
        "-b:a",
        "96k",
        "-f",
        "webm",
        str(temporary_path),
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0 or not temporary_path.is_file():
            detail = completed.stderr.strip() or "変換後ファイルがありません"
            raise RuntimeError(f"動画をWebMへ変換できませんでした: {detail}")
        temporary_path.replace(cached_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return cached_path


# 定数: 状態確認APIが1回に返すログの最大件数（画面の表示上限と同じ）。
STATUS_LOG_LIMIT = 1000


def _status_with_logs(state: dict, query: dict) -> dict:
    """状態と、since件目以降のログ（最大STATUS_LOG_LIMIT件）を返す。呼び出し側でロックを取る。"""
    logs = state["logs"]
    try:
        since = max(0, int(query.get("since", ["0"])[0]))
    except ValueError:
        since = 0
    # 新しいジョブでログが減ったときは先頭から、遅れが大きいときは最新分だけ返す。
    if since > len(logs):
        since = 0
    start = max(since, len(logs) - STATUS_LOG_LIMIT)
    payload = dict(state)
    payload["logs"] = [dict(log) for log in logs[start:]]
    payload["log_offset"] = start
    payload["log_count"] = len(logs)
    return payload


class RAGRequestHandler(BaseHTTPRequestHandler):
    """画面の静的ファイルと検索リクエストを処理する。"""

    def do_GET(self) -> None:
        """画面と静的ファイルを返す。"""
        request_path, _, query_string = self.path.partition("?")
        if request_path in ("/api/index/status", "/api/duplicates/status"):
            state = INDEX_JOB_STATE if request_path == "/api/index/status" else DUPLICATE_JOB_STATE
            with INDEX_JOB_LOCK:
                payload = _status_with_logs(state, parse_qs(query_string))
            self._send_json(200, payload)
            return
        if request_path == "/api/stars":
            try:
                with STARS_LOCK:
                    stars = _load_stars()
            except RuntimeError as error:
                self._send_json(500, {"error": str(error)})
                return
            self._send_json(200, {"stars": _stars_with_details(stars)})
            return
        if request_path == "/api/thumbnail":
            self._serve_thumbnail(parse_qs(query_string))
            return
        if request_path == "/api/file":
            query = parse_qs(query_string)
            file_path = query.get("path", [""])[0]
            preview_format = query.get("format", [""])[0]
            member_name = query.get("member", [""])[0]
            self._serve_data_file(file_path, preview_format, member_name)
            return

        file_info = STATIC_FILES.get(request_path)
        if file_info is None:
            self.send_error(404)
            return
        file_name, content_type = file_info
        content = (PROJECT_DIRECTORY / "ui" / file_name).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _serve_thumbnail(self, query: dict) -> None:
        """入力フォルダー配下のファイル（ZIP内含む）のサムネイルJPEGを返す。"""
        try:
            file_path = _resolve_in_data_roots(query.get("path", [""])[0])
            if not file_path.is_file():
                raise ValueError("ファイルではありません")
        except (OSError, RuntimeError, ValueError):
            self.send_error(404)
            return
        member_name = query.get("member", [""])[0]
        try:
            time_value = float(query.get("time", ["0"])[0] or 0)
            page = int(query.get("page", ["1"])[0] or 1)
        except ValueError:
            self.send_error(400)
            return

        try:
            source_stat = file_path.stat()
            cache_identity = (
                f"{file_path}:{source_stat.st_size}:{source_stat.st_mtime_ns}:{member_name}"
            )
            if member_name:
                if not is_archive(file_path):
                    self.send_error(404)
                    return
                with extract_archive(file_path, TEMP_ROOT, member_name) as members:
                    thumbnail_path = _thumbnail_for(
                        members[0].path, cache_identity, time_value, page
                    )
            else:
                thumbnail_path = _thumbnail_for(file_path, cache_identity, time_value, page)
            content = thumbnail_path.read_bytes()
        except ValueError:
            self.send_error(404)
            return
        except (OSError, RuntimeError) as error:
            LOGGER.warning("thumbnail.failed error=%s", error)
            self.send_error(500)
            return

        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "private, max-age=86400")
        self.end_headers()
        self.wfile.write(content)

    def _serve_data_file(
        self, path_value: str, preview_format: str = "", member_name: str = ""
    ) -> None:
        """設定済みの入力フォルダー配下にある検索結果ファイルを配信する。"""
        try:
            file_path = _resolve_in_data_roots(path_value)
        except (OSError, RuntimeError, ValueError):
            self.send_error(404)
            return

        if member_name:
            if not file_path.is_file() or not is_archive(file_path):
                self.send_error(404)
                return
            try:
                source_stat = file_path.stat()
                cache_identity = (
                    f"{file_path}:{source_stat.st_size}:{source_stat.st_mtime_ns}:{member_name}"
                )
                with extract_archive(file_path, TEMP_ROOT, member_name) as members:
                    member = members[0]
                    self._serve_preview_file(
                        member.path, preview_format, member.name.rsplit("/", 1)[-1],
                        cache_identity,
                    )
            except (OSError, ValueError) as error:
                self._send_json(400, {"error": str(error)})
            return

        self._serve_preview_file(file_path, preview_format, file_path.name)

    def _serve_preview_file(
        self, file_path: Path, preview_format: str, response_name: str,
        cache_identity: str = "",
    ) -> None:
        """通常ファイルとZIPから取り出したファイルを同じ方式で配信する。"""
        if (
            not file_path.is_file()
            or file_path.suffix.casefold() not in ALLOWED_PREVIEW_EXTENSIONS
        ):
            self.send_error(404)
            return

        if preview_format not in {"", "webm"}:
            self.send_error(400)
            return
        if preview_format == "webm":
            if file_path.suffix.casefold() not in VIDEO_EXTENSIONS:
                self.send_error(400)
                return
            try:
                file_path = _create_webm_preview(file_path, cache_identity)
            except (OSError, RuntimeError) as error:
                self._send_json(500, {"error": str(error)})
                return
            response_name = response_name.rsplit(".", 1)[0] + ".webm"

        file_size = file_path.stat().st_size
        start = 0
        end = file_size - 1
        range_header = self.headers.get("Range")
        is_partial = bool(range_header)
        if range_header:
            try:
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
                    start = max(file_size - suffix_length, 0)
                    end = file_size - 1
                if start < 0 or start >= file_size or end < start:
                    raise ValueError("Rangeがファイル範囲外です")
                end = min(end, file_size - 1)
            except ValueError:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

        content_length = max(0, end - start + 1)
        content_type, _ = mimetypes.guess_type(file_path.name)
        if preview_format == "webm":
            content_type = "video/webm"
        if file_path.suffix.casefold() == ".txt":
            content_type = "text/plain; charset=utf-8"
        self.send_response(206 if is_partial else 200)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(content_length))
        self.send_header(
            "Content-Disposition",
            f"inline; filename*=UTF-8''{quote(response_name)}",
        )
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        if is_partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.end_headers()

        with file_path.open("rb") as file_stream:
            file_stream.seek(start)
            remaining = content_length
            while remaining > 0:
                chunk = file_stream.read(min(64 * 1024, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def do_POST(self) -> None:
        """インデックス更新または検索を実行し、結果をJSONで返す。"""
        if self.path == "/api/index":
            self._start_index_job()
            return
        if self.path == "/api/stars":
            self._handle_stars_post()
            return
        if self.path == "/api/duplicates":
            self._start_duplicate_job("group")
            return
        if self.path == "/api/duplicates/delete":
            self._start_duplicate_job("delete")
            return
        if self.path != "/api/search":
            self.send_error(404)
            return
        request_id = uuid.uuid4().hex[:12]
        request_started = time.perf_counter()
        LOGGER.info(
            "search.request.started id=%s content_length=%s",
            request_id,
            self.headers.get("Content-Length", "unknown"),
        )
        with INDEX_JOB_LOCK:
            index_is_running = INDEX_JOB_STATE["status"] == "running"
        if index_is_running:
            LOGGER.warning(
                "search.request.rejected id=%s reason=index_running", request_id
            )
            self._send_json(
                409,
                {"error": "インデックス更新中は検索できません。完了後に再試行してください。"},
            )
            return
        try:
            query_text, uploaded_files = self._read_multipart()
            LOGGER.info(
                "search.multipart.parsed id=%s query_characters=%d file_count=%d",
                request_id,
                len(query_text),
                len(uploaded_files),
            )
            with tempfile.TemporaryDirectory(
                prefix="rag-ui-query-",
                dir=TEMP_ROOT,
            ) as temporary_directory:
                queries = []
                queries.extend(
                    ("text", chunk) for chunk in _split_text_query(query_text)
                )
                for file_index, (file_name, content) in enumerate(
                    uploaded_files, start=1
                ):
                    suffix = Path(file_name.replace("\\", "/")).suffix.casefold()
                    if suffix not in ALLOWED_QUERY_EXTENSIONS:
                        raise ValueError(f"未対応のファイル形式です: {file_name}")
                    temporary_path = (
                        Path(temporary_directory)
                        / f"{uuid.uuid4().hex}{suffix}"
                    )
                    temporary_path.write_bytes(content)
                    LOGGER.info(
                        "search.upload.saved id=%s file_index=%d extension=%s size_bytes=%d",
                        request_id,
                        file_index,
                        suffix,
                        len(content),
                    )
                    if suffix in {".zip", ".rar"}:
                        queries.append(("zip", str(temporary_path)))
                    elif suffix == ".pdf":
                        queries.append(("pdf", str(temporary_path)))
                    elif suffix in {".txt", ".xlsx"}:
                        extracted_text = _extract_text_query(temporary_path)
                        chunks = _split_text_query(extracted_text)
                        if not chunks:
                            raise ValueError(
                                f"検索語として抽出できる文字がありません: {file_name}"
                            )
                        queries.extend(("text", chunk) for chunk in chunks)
                    elif suffix in {".jpg", ".jpeg", ".png"}:
                        queries.append(("image", str(temporary_path)))
                    else:
                        queries.append(("video", str(temporary_path)))

                LOGGER.info(
                    "search.queries.ready id=%s query_count=%d query_kinds=%s",
                    request_id,
                    len(queries),
                    ",".join(query_kind for query_kind, _ in queries),
                )
                LOGGER.info("search.execute.started id=%s", request_id)
                search_started = time.perf_counter()
                with SEARCH_LOCK:
                    search_result = search_many(
                        queries,
                        limit=UI_SEARCH_LIMIT,
                        include_payload=True,
                        fill_limit=True,
                    )
                LOGGER.info(
                    "search.execute.completed id=%s result_count=%d elapsed_seconds=%.3f",
                    request_id,
                    len(search_result["results"]),
                    time.perf_counter() - search_started,
                )
                results = [
                    _with_file_details({
                        "name": _filename(result["path"]),
                        "path": result["path"],
                        "type": result["type"],
                        "score": result["score"],
                        "time": result.get("time"),
                        "start": result.get("start"),
                        "end": result.get("end"),
                        "width": result.get("width"),
                        "height": result.get("height"),
                        "chunk_index": result.get("chunk_index"),
                        "archive_member": result.get("archive_member"),
                        "page": result.get("page"),
                        "page_count": result.get("page_count"),
                        "payload": result.get("payload"),
                    })
                    for result in search_result["results"]
                    if result.get("path")
                ]
            self._send_json(200, {"results": results})
            LOGGER.info(
                "search.request.completed id=%s status=200 elapsed_seconds=%.3f",
                request_id,
                time.perf_counter() - request_started,
            )
        except ValueError as error:
            LOGGER.warning(
                "search.request.failed id=%s status=400 error_type=%s error=%s elapsed_seconds=%.3f",
                request_id,
                type(error).__name__,
                error,
                time.perf_counter() - request_started,
            )
            self._send_json(400, {"error": str(error)})
        except Exception as error:
            LOGGER.exception(
                "search.request.failed id=%s status=500 error_type=%s elapsed_seconds=%.3f",
                request_id,
                type(error).__name__,
                time.perf_counter() - request_started,
            )
            self._send_json(500, {"error": str(error)})

    def _handle_stars_post(self) -> None:
        """★の追加・解除リクエストを処理し、更新後の一覧を返す。"""
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
            if content_length < 1 or content_length > MAX_JSON_BODY_BYTES:
                raise ValueError("★のリクエストサイズが正しくありません")
            request = json.loads(self.rfile.read(content_length).decode("utf-8"))
            if not isinstance(request, dict):
                raise ValueError("★のリクエスト形式が正しくありません")
            stars = _update_stars(request)
        except (ValueError, UnicodeDecodeError) as error:
            self._send_json(400, {"error": str(error)})
            return
        except (OSError, RuntimeError) as error:
            LOGGER.exception("stars.update.failed")
            self._send_json(500, {"error": str(error)})
            return
        self._send_json(200, {"stars": _stars_with_details(stars)})

    def _start_duplicate_job(self, mode: str) -> None:
        """重複グルーピングまたはチェック済みファイルの削除ジョブを開始する。"""
        target = _run_grouping_job
        arguments: tuple = ()
        if mode == "delete":
            try:
                content_length = int(self.headers.get("Content-Length", "0"))
                if content_length < 1 or content_length > MAX_JSON_BODY_BYTES:
                    raise ValueError("削除リクエストのサイズが正しくありません")
                request = json.loads(self.rfile.read(content_length).decode("utf-8"))
                requested_paths = request.get("paths") if isinstance(request, dict) else None
                paths = validate_delete_paths(requested_paths, DATA_ROOTS)
            except (ValueError, UnicodeDecodeError, OSError) as error:
                self._send_json(400, {"error": str(error)})
                return
            target = _run_delete_job
            arguments = (paths, list(requested_paths))

        with INDEX_JOB_LOCK:
            if _job_running_locked():
                already_running = True
            else:
                already_running = False
                DUPLICATE_JOB_STATE.update(
                    {
                        "status": "running",
                        "mode": mode,
                        "phase": "",
                        "processed": 0,
                        "total": 0,
                        "percent": 0,
                        "current_file": "",
                        "logs": [
                            {
                                "message": "重複グルーピングを開始します。"
                                if mode == "group" else "チェック済みファイルの削除を開始します。",
                                "level": "info",
                            }
                        ],
                        "groups": None,
                        "summary": None,
                        "error": "",
                    }
                )
        if already_running:
            self._send_json(409, {"error": "別の処理が実行中です。完了後に再試行してください。"})
            return

        worker = threading.Thread(target=target, args=arguments, daemon=True)
        try:
            worker.start()
        except Exception as error:
            _finish_duplicate_job(
                "failed", f"処理を開始できませんでした: {error}", "error", error=str(error)
            )
            self._send_json(500, {"error": str(error)})
            return
        self._send_json(202, {"status": "running"})

    def _start_index_job(self) -> None:
        """インデックスの差分更新ジョブを開始する。"""
        with INDEX_JOB_LOCK:
            if _job_running_locked():
                already_running = True
            else:
                already_running = False
                INDEX_JOB_STATE.update(
                    {
                        "status": "running",
                        "processed": 0,
                        "total": 0,
                        "current_file": "",
                        "phase": "check",
                        "checked": 0,
                        "logs": [
                            {"message": "インデックス更新（差分）を開始します。", "level": "info"}
                        ],
                        "summary": None,
                        "error": "",
                    }
                )

        if already_running:
            self._send_json(
                409,
                {"error": "インデックス更新または重複処理が実行中です。"},
            )
            return

        worker = threading.Thread(target=_run_index_job, daemon=True)
        try:
            worker.start()
        except Exception as error:
            with INDEX_JOB_LOCK:
                INDEX_JOB_STATE["status"] = "failed"
                INDEX_JOB_STATE["error"] = str(error)
                INDEX_JOB_STATE["logs"].append(
                    {"message": f"更新を開始できませんでした: {error}", "level": "error"}
                )
            self._send_json(500, {"error": str(error)})
            return
        self._send_json(202, {"status": "running"})

    def _read_multipart(self) -> tuple[str, list[tuple[str, bytes]]]:
        """ブラウザのmultipartリクエストからテキストとファイルを読む。"""
        content_type = self.headers.get("Content-Type", "")
        content_length = int(self.headers.get("Content-Length", "0"))
        if not content_type.startswith("multipart/form-data") or content_length < 1:
            raise ValueError("検索入力を読み取れません")
        message = BytesParser(policy=policy.default).parsebytes(
            (
                f"Content-Type: {content_type}\r\n"
                "MIME-Version: 1.0\r\n\r\n"
            ).encode("ascii")
            + self.rfile.read(content_length)
        )
        if not message.is_multipart():
            raise ValueError("ファイル入力の形式が正しくありません")

        query_text = ""
        uploaded_files = []
        for part in message.iter_parts():
            field_name = part.get_param("name", header="content-disposition")
            file_name = part.get_filename()
            content = part.get_payload(decode=True) or b""
            if field_name == "query":
                charset = part.get_content_charset() or "utf-8"
                query_text = content.decode(charset, errors="replace")
            elif field_name == "files" and file_name:
                uploaded_files.append((file_name, content))
        return query_text, uploaded_files

    def _send_json(self, status: int, payload: dict) -> None:
        """UTF-8のJSONレスポンスを返す。"""
        content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)


def main() -> int:
    """ローカルのRAG検索画面サーバーを起動する。"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    parser = argparse.ArgumentParser(description="RAG検索テスト画面")
    parser.add_argument("--host", default="127.0.0.1", help="待ち受けアドレス")
    parser.add_argument("--port", type=int, default=8765, help="待ち受けポート")
    arguments = parser.parse_args()

    # 複数要求（サムネイル・プレビュー・検索）を同時に処理する。
    server = ThreadingHTTPServer((arguments.host, arguments.port), RAGRequestHandler)
    server.daemon_threads = True
    print(f"RAG検索テスト画面: http://localhost:{arguments.port}/")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
