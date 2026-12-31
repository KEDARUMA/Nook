"""ファイル台帳をもとにした、ファイルマネージャーRAGの差分登録。

台帳の大きさ・日時が登録時と変わったファイルだけ内容IDを計算し、未登録の内容だけベクトル化する。
同じ内容のファイル（コピー）はベクトルを共有する。台帳から消えたファイルの登録は外し、
どこからも参照されない内容のポイントはLanceDBから消す。
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable

from . import state as rag_state

LOGGER = logging.getLogger(__name__)

# 定数: 拡張子ごとの登録の種類（書庫は漫画として画像ページを登録する）。
KIND_BY_SUFFIX = {
    ".txt": "text",
    **{suffix: "image" for suffix in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")},
    **{suffix: "video" for suffix in (".mp4", ".mov", ".mkv", ".avi", ".webm")},
    **{suffix: "audio" for suffix in (".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma")},
    ".pdf": "pdf",
    **{suffix: "archive" for suffix in (".zip", ".rar", ".7z", ".cbz", ".cbr")},
    ".epub": "ebook",
}
# 定数: 書庫の中の画像以外（TXT・PDF・動画）も登録する書庫の拡張子（旧RAGと同じ範囲）。
MEMBER_ARCHIVE_SUFFIXES = {".zip", ".rar"}
# 定数: 書庫の中で画像以外として登録する種類。
MEMBER_KINDS = {"text", "pdf", "video"}
# 定数: 分割RAR（ファイルマネージャーでも開けないので登録しない）。
SPLIT_RAR_PATTERN = re.compile(r"\.part0*\d+\.rar$", re.IGNORECASE)
# 定数: サムネイル置き場（登録しない）。
THUMB_DIR_NAME = ".thumb"
# 定数: 内容IDの計算で読む部分の大きさ（先頭・中央・末尾）。NASの大きな動画を全部読まずに済ませる。
FINGERPRINT_BLOCK = 1024 * 1024
# 定数: 内容IDの形式の版（計算方法を変えたら上げる）。
FINGERPRINT_VERSION = "v1"
# 定数: シーン中央を使う動画を旧登録と区別する接頭辞。
SCENE_CONTENT_PREFIX = "scene1:"
# 定数: TXTの分割幅と重なり。
TEXT_CHUNK_SIZE = 1000
TEXT_CHUNK_OVERLAP = 100
# 定数: TXTの抜粋としてペイロードに残す文字数（結果の補足表示用）。
TEXT_EXCERPT = 200
# 定数: bsdtarで書庫内の名前を扱うための環境変数。
BSDTAR_ENV = {**os.environ, "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8"}

# 型: 書庫を漫画ビュワーと同じ順で展開し、ページのファイル名一覧を返す関数（ファイルマネージャーから渡す）。
ExtractPages = Callable[[Path, Path], list[str]]


def file_kind(name: str) -> str | None:
    """名前から登録の種類を返す（対象外はNone）。"""
    if SPLIT_RAR_PATTERN.search(name):
        return None
    return KIND_BY_SUFFIX.get(PurePosixPath(name).suffix.casefold())


def content_id_of(path: Path) -> str:
    """大きさと先頭・中央・末尾の内容から内容IDを作る。"""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        digest.update(f"{FINGERPRINT_VERSION}:{size}:".encode())
        offsets = sorted({0, max(0, size // 2 - FINGERPRINT_BLOCK // 2), max(0, size - FINGERPRINT_BLOCK)})
        for offset in offsets:
            stream.seek(offset)
            digest.update(stream.read(FINGERPRINT_BLOCK))
    return _content_prefix(path.name) + digest.hexdigest()


def _content_prefix(name: str) -> str:
    """動画の内容IDには抽出方式の版を付ける。"""
    return SCENE_CONTENT_PREFIX if file_kind(name) == "video" else ""


def chunk_text(text: str) -> list[str]:
    """長いTXTを重なり付きで分割する。"""
    text = text.strip()
    if not text:
        return []
    if len(text) <= TEXT_CHUNK_SIZE:
        return [text]
    step = TEXT_CHUNK_SIZE - TEXT_CHUNK_OVERLAP
    return [text[start : start + TEXT_CHUNK_SIZE] for start in range(0, len(text), step)]


def _has_member_files(path: Path) -> bool:
    """書庫にTXT・PDF・動画が入っているか（画像だけの漫画なら二重に展開しない）。"""
    from rag.archive import MEMBER_TYPES

    if path.suffix.casefold() == ".zip":
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
    else:
        completed = subprocess.run(
            ["bsdtar", "-tf", str(path)], capture_output=True, env=BSDTAR_ENV, check=False
        )
        if completed.returncode != 0:
            return False
        names = completed.stdout.decode("utf-8", "replace").splitlines()
    return any(MEMBER_TYPES.get(PurePosixPath(name).suffix.casefold()) in MEMBER_KINDS for name in names)


def _point(content_id: str, point_type: str, unit: str, vector, payload: dict):
    """ポイントを作る。IDは内容ID・種類・単位から決まる。"""
    from .store import Point

    return Point(
        id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"explorer:{content_id}:{point_type}:{unit}")),
        vector=vector.tolist(),
        payload={"content_id": content_id, "type": point_type, **payload},
    )


def _single_points(path: Path, kind: str, content_id: str, embedder, member: str | None = None) -> list:
    """書庫以外の1ファイル（または書庫内の1ファイル）のポイントを作る。"""
    extra ={"member": member} if member else {}
    prefix = f"{member}:" if member else ""
    if kind == "text":
        chunks = chunk_text(path.read_text(encoding="utf-8-sig", errors="replace"))
        vectors = embedder.embed_texts(chunks)
        return [
            _point(content_id, "text", f"{prefix}{index}", vector,
                   {"chunk_index": index, "text": chunk[:TEXT_EXCERPT], **extra})
            for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
        ]
    if kind == "ebook":
        from rag.ebook import epub_chapters

        points = []
        for chapter, text in epub_chapters(path):
            chunks = chunk_text(text)
            if not chunks:
                continue
            vectors = embedder.embed_texts(chunks)
            points.extend(
                _point(content_id, "ebook_chapter", f"{chapter}:{index}", vector,
                       {"chapter": chapter, "text": chunk[:TEXT_EXCERPT]})
                for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
            )
        return points
    if kind == "image":
        vector = embedder.embed_images([path])[0]
        return [_point(content_id, "image", f"{prefix}image", vector, extra)]
    if kind == "pdf":
        from rag.config import TEMP_ROOT
        from rag.pdf import render_pdf_pages

        points = []
        with render_pdf_pages(path, TEMP_ROOT) as pages:
            for page in pages:
                vector = embedder.embed_images([page.path])[0]
                points.append(_point(
                    content_id, "pdf_page", f"{prefix}{page.number}", vector,
                    {"page": page.number, "page_count": page.page_count, **extra},
                ))
        return points
    if kind == "video":
        from rag.video import extract_video_frames

        with extract_video_frames(path, midpoint_only=True) as frames:
            vectors = embedder.embed_images([frame.path for frame in frames])
            return [
                _point(content_id, "video_frame", f"{prefix}{index}", vector,
                       {"time": frame.time, "scene_start": frame.scene_start, "scene_end": frame.scene_end, **extra})
                for index, (frame, vector) in enumerate(zip(frames, vectors, strict=True))
            ]
    from .media import audio_segments

    return [
        _point(content_id, "audio_segment", f"{prefix}{index}", embedder.embed_audio(samples),
               {"time": (start + end) / 2.0, "scene_start": start, "scene_end": end, **extra})
        for index, (start, end, samples) in enumerate(audio_segments(path))
    ]


def _archive_points(
    path: Path, content_id: str, embedder, extract_pages: ExtractPages,
    *, prefetch_images: bool = False,
) -> list:
    """書庫の画像を漫画ビュワーと同じページ順で、TXT・PDF・動画は書庫内の名前付きで登録する。"""
    from rag.archive import extract_archive
    from rag.config import TEMP_ROOT

    points = []
    page_error = None
    with tempfile.TemporaryDirectory(prefix="explorer-rag-", dir=TEMP_ROOT) as directory:
        output = Path(directory) / "pages"
        try:
            pages = extract_pages(path, output)
        except Exception as error:  # noqa: BLE001  画像がない書庫でも中のTXTなどは登録する
            pages, page_error = [], error
        if pages:
            image_paths = [output / page for page in pages]
            encode = embedder.embed_zip_images if prefetch_images else embedder.embed_images
            vectors = encode(image_paths)
            points.extend(
                _point(content_id, "comic_page", str(index), vector, {"page": index, "page_count": len(pages)})
                for index, vector in enumerate(vectors)
            )
        # 展開した画像と、失敗時に残った途中の画像を次の展開前に消す。
        if output.is_dir():
            shutil.rmtree(output)
        if path.suffix.casefold() in MEMBER_ARCHIVE_SUFFIXES:
            try:
                if _has_member_files(path):
                    with extract_archive(path, TEMP_ROOT) as members:
                        for member in members:
                            if member.kind in MEMBER_KINDS:
                                points.extend(_single_points(member.path, member.kind, content_id, embedder, member.name))
            except Exception as error:  # noqa: BLE001  中のTXTなどが読めなくても画像ページは登録する
                if not points:
                    raise
                LOGGER.warning("書庫内のTXT・PDF・動画を登録できませんでした: %s: %s", path, error)
    if not points:
        raise ValueError(f"書庫に登録できる内容がありません: {page_error or ''}")
    return points


def build_points(path: Path, kind: str, content_id: str, embedder, extract_pages: ExtractPages) -> list:
    """1ファイル分のポイント（ベクトル付き）を作る。"""
    if kind == "archive":
        return _archive_points(path, content_id, embedder, extract_pages)
    points = _single_points(path, kind, content_id, embedder)
    if not points:
        raise ValueError("登録できる内容がありません")
    return points


def ledger_targets(ledger: sqlite3.Connection, roots: Iterable[Path]) -> dict[str, tuple[int, int]]:
    """台帳から登録対象のファイル（台帳パス→（大きさ, 日時））を集める。"""
    targets: dict[str, tuple[int, int]] = {}
    for root in roots:
        key = str(Path(root))
        rows = ledger.execute(
            f"SELECT path, size, mtime_ns FROM files WHERE {rag_state.under_condition()}",
            rag_state.under_params(key),
        )
        for path, size, mtime_ns in rows:
            parts = path[len(key) + 1:].split(os.sep)
            if THUMB_DIR_NAME in parts or file_kind(parts[-1]) is None:
                continue
            targets[path] = (size, mtime_ns)
    return targets


def _pending_targets(
    ledger: sqlite3.Connection, roots: Iterable[Path], only_paths: set[str] | None = None,
) -> tuple[dict[str, tuple[int, int]], dict[str, bytes], bool]:
    """同期で変更されたパスから、最新の台帳情報と処理済み判定に使う版を取る。"""
    scopes = tuple(root.parts for root in roots)
    targets = {}
    revisions = {}
    has_supported_paths = False
    for path, revision, size, mtime_ns in ledger.execute(
        "SELECT p.path, p.revision, f.size, f.mtime_ns FROM rag_pending p"
        " LEFT JOIN files f ON f.path = p.path"
    ):
        if only_paths is not None and path not in only_paths:
            continue
        revisions[path] = revision
        parts = Path(path).parts
        if THUMB_DIR_NAME in parts or file_kind(parts[-1]) is None:
            continue
        has_supported_paths = True
        if size is not None and any(len(parts) > len(scope) and parts[:len(scope)] == scope for scope in scopes):
            targets[path] = (size, mtime_ns)
    return targets, revisions, has_supported_paths


def run_index(
    roots: list[Path],
    ledger_path: Path,
    state_path: Path,
    extract_pages: ExtractPages,
    progress: Callable[[dict], None] = lambda values: None,
    *,
    pending_only: bool = False,
    include_unregistered: bool = False,
    only_paths: set[str] | None = None,
    report_stage: Callable[[str, str], None] | None = None,
    purge_orphans: bool = True,
) -> dict:
    """台帳との差分を登録し、集計を返す。"""
    from .embedder import get_embedder
    from . import store

    track_pending = pending_only or include_unregistered
    mode = "rw" if track_pending else "ro"
    ledger = sqlite3.connect(f"file:{ledger_path}?mode={mode}", uri=True, timeout=30)
    connection = rag_state.connect(state_path)
    try:
        if track_pending:
            targets, revisions, has_supported_paths = _pending_targets(ledger, roots, only_paths)
        if pending_only:
            known = {}
            for path in revisions:
                stat = connection.execute("SELECT size, mtime_ns, content_id FROM files WHERE path = ?", (path,)).fetchone()
                if stat is not None:
                    known[path] = stat
        else:
            targets = ledger_targets(ledger, roots)
            known = {
                path: (size, mtime_ns, content_id)
                for path, size, mtime_ns, content_id in connection.execute("SELECT path, size, mtime_ns, content_id FROM files")
            }
        # 台帳から消えたファイル（共有フォルダー外になったものを含む）の登録を外す。
        removed = [path for path in known if path not in targets]
        todo = sorted(
            path for path, stat in targets.items()
            if path not in known or known[path][:2] != stat or not known[path][2].startswith(_content_prefix(path))
        )
        total = len(targets) if include_unregistered else len(todo)
        already_current = total - len(todo)
        elapsed_seconds = 0.0

        def report_progress(done: int, current: str = "") -> None:
            """同期では登録済みで変更のないファイルも進捗に含める。"""
            values = {"total": total, "done": already_current + done, "current": current}
            if include_unregistered:
                values["already_current"] = already_current
                values["elapsed_seconds"] = elapsed_seconds
            progress(values)

        # 自動登録では、処理に失敗しても上書き前のベクトルが検索に出ないようにする。
        invalidated = removed + (todo if track_pending else [])
        connection.executemany("DELETE FROM files WHERE path = ?", ((path,) for path in invalidated))
        connection.commit()
        result = {"targets": len(targets), "indexed": 0, "reused": 0, "failed": 0,
                  "removed": len(removed), "purged": 0, "errors": []}
        report_progress(0)
        if not track_pending or has_supported_paths or todo or removed:
            done = 0
            try:
                client = store.open_client(state_path)
                try:
                    store.prepare_write(client)
                    embedder = get_embedder() if todo else None
                    started = time.monotonic()
                    for path in todo:
                        report_progress(done, path)
                        saved = _index_one(
                            Path(path), targets[path], connection, client, embedder, extract_pages, result,
                            verify_stat=track_pending, report_stage=report_stage,
                        )
                        if track_pending and not saved:
                            revisions.pop(path, None)
                        done += 1
                        elapsed_seconds = time.monotonic() - started
                    if include_unregistered and todo:
                        report_progress(done)
                    # どこからも参照されない内容のポイントを消す。
                    orphans = rag_state.orphan_contents(connection) if purge_orphans else []
                    if orphans:
                        if report_stage is not None:
                            report_stage("indexing", "")
                        store.delete_contents(client, orphans)
                        connection.executemany("DELETE FROM contents WHERE content_id = ?", [(item,) for item in orphans])
                        connection.commit()
                    result["purged"] = len(orphans)
                    if result["indexed"] or orphans or include_unregistered or not track_pending:
                        store.maintain(client)
                finally:
                    client.close()
            except Exception as error:  # noqa: BLE001  同期の結果に処理できなかったパスを残す
                if not include_unregistered:
                    raise
                LOGGER.exception("同期中のRAG登録を継続できませんでした")
                result["error"] = str(error)
                for path in todo[done:]:
                    _record_index_error(result, path, error)
                return result
        if track_pending:
            ledger.executemany("DELETE FROM rag_pending WHERE path = ? AND revision = ?", revisions.items())
            ledger.commit()
        report_progress(len(todo))
        return result
    finally:
        connection.close()
        ledger.close()


def _verify_file_stat(path: Path, stat: tuple[int, int]) -> None:
    """同期後にファイルが変わっていたら、古い情報で登録せず次回の同期に回す。"""
    current = path.lstat()
    if (current.st_size, current.st_mtime_ns) != stat:
        raise ValueError("同期後にファイルが変更されました")


def _record_index_error(result: dict, path: str, error: Exception) -> None:
    """失敗件数とパスごとの理由を登録結果へ追加する。"""
    result["failed"] += 1
    result["errors"].append({"path": path, "error": str(error) or type(error).__name__})


def _index_one(
    path: Path, stat: tuple[int, int], connection, client, embedder, extract_pages, result, *, verify_stat: bool = False,
    report_stage: Callable[[str, str], None] | None = None,
) -> bool:
    """1ファイルを登録する。失敗したら登録を外し、次回の登録でやり直させる。"""
    from . import store

    key = str(path)
    try:
        if verify_stat:
            _verify_file_stat(path, stat)
        content_id = content_id_of(path)
        row = connection.execute("SELECT 1 FROM contents WHERE content_id = ?", (content_id,)).fetchone()
        if row is None:
            if report_stage is not None:
                report_stage("embedding", key)
            if path.suffix.casefold() == ".zip":
                points = _archive_points(path, content_id, embedder, extract_pages, prefetch_images=True)
            else:
                points = build_points(path, file_kind(path.name), content_id, embedder, extract_pages)
            if verify_stat:
                _verify_file_stat(path, stat)
            if report_stage is not None:
                report_stage("indexing", key)
            store.upsert_points(client, points)
            connection.execute(
                "INSERT OR REPLACE INTO contents (content_id, kind, status, error, point_count, indexed_at)"
                " VALUES (?, ?, 'ok', '', ?, ?)",
                (content_id, file_kind(path.name), len(points),
                 datetime.now(timezone.utc).isoformat(timespec="seconds")),
            )
        else:
            if report_stage is not None:
                report_stage("indexing", key)
        connection.execute(
            "INSERT OR REPLACE INTO files (path, content_id, size, mtime_ns) VALUES (?, ?, ?, ?)",
            (key, content_id, *stat),
        )
        connection.commit()
        result["indexed" if row is None else "reused"] += 1
        return True
    except Exception as error:  # noqa: BLE001  1件の失敗で登録全体を止めない
        connection.rollback()
        LOGGER.warning("登録できませんでした: %s: %s", key, error)
        connection.execute("DELETE FROM files WHERE path = ?", (key,))
        connection.commit()
        _record_index_error(result, key, error)
        return False
