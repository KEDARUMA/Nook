"""TXT・画像・動画・PDF・ZIPをQdrant Serverのfloat16へ登録する処理。"""

import hashlib
import os
import sqlite3
import stat as stat_module
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Iterator, Sequence

from qdrant_client.models import PointStruct

from .archive import extract_archive
from .config import (
    COLLECTION_NAME,
    DATA_ROOTS,
    INDEX_STATE_PATH,
    MODEL_ID,
    MODEL_REVISION,
    TEMP_ROOT,
)
from .embedding import EmbeddingProvider
from .pdf import render_pdf_pages
from .storage import (
    clear_collection,
    delete_old_source_points,
    delete_source_points,
    ensure_collection,
    open_client,
    source_hash_exists,
    upsert_points,
)
from .video import extract_video_frames

# 定数: エクスプローラーが各フォルダーに作るサムネイル置き場（索引から除外する）。
THUMB_DIR_NAME = ".thumb"
# 定数: Phase 1で登録するファイル形式。
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}
TYPE_NAMES = {
    "txt": "text",
    "text": "text",
    "image": "image",
    "video": "video",
    "zip": "zip",
    "pdf": "pdf",
}
# 定数: PDFを対象外にしていた旧ZIP登録を再処理するための版。
ZIP_INDEX_VERSION = "pdf-pages-v1"
# 定数: 準備（ハッシュ計算・書庫展開・動画フレーム抽出）を並列に進めるスレッド数。
PREPARE_WORKERS = 8
# 定数: 変更確認でファイル情報を並列に取得するスレッド数（共有フォルダーの応答待ちを重ねる）。
STAT_WORKERS = 16


def _file_hash(path: Path) -> str:
    """ファイル内容のSHA256を計算する。"""
    digest = hashlib.sha256()
    with path.open("rb") as file_stream:
        for block in iter(lambda: file_stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _source_id(path: Path) -> str:
    """絶対パスから、ファイル単位で安定した識別子を作る。"""
    return _source_id_for_resolved(path.resolve())


def _source_id_for_resolved(resolved: Path) -> str:
    """実パス（resolve済み）から、_source_idと同じ識別子を作る。"""
    normalized_path = resolved.as_posix().casefold()
    return str(uuid.uuid5(uuid.NAMESPACE_URL, normalized_path))


def _stat_source(path: Path) -> tuple[Path, os.stat_result] | Exception:
    """実パスとファイル情報を返す。失敗時は例外を返す（並列取得用）。

    走査で得たパスは実パスなので、シンボリックリンクでなければlstat 1回で済ませる。
    """
    try:
        info = os.lstat(path)
        if stat_module.S_ISLNK(info.st_mode):
            resolved = path.resolve()
            return resolved, resolved.stat()
        return path, info
    except Exception as error:
        return error


def _point_id(source_id: str, kind: str, unit_key: str) -> str:
    """ファイル内の単位に対応する安定したQdrant IDを作る。"""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{source_id}:{kind}:{unit_key}"))


def _chunk_text(text: str) -> list[str]:
    """長いTXTを重なり付きの文字チャンクへ分割する。"""
    from .config import TEXT_CHUNK_OVERLAP, TEXT_CHUNK_SIZE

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


def _file_kind(path: Path) -> str | None:
    """拡張子からPhase 1のファイル種別を返す。"""
    suffix = path.suffix.casefold()
    if suffix == ".txt":
        return "text"
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    if suffix in VIDEO_EXTENSIONS:
        return "video"
    # ZIPとRARは同じ「書庫」種別として扱う。
    if suffix in {".zip", ".rar"}:
        return "zip"
    if suffix == ".pdf":
        return "pdf"
    return None


def _selected_kinds(type_values: Iterable[str] | None) -> set[str]:
    """CLI指定を内部のファイル種別へ正規化する。"""
    if not type_values:
        return {"text", "image", "video", "zip", "pdf"}
    selected = set()
    for value in type_values:
        normalized = TYPE_NAMES.get(value.strip().casefold())
        if normalized:
            selected.add(normalized)
    return selected


def _base_payload(
    path: Path,
    source_id: str,
    file_hash: str,
    indexed_at: str,
) -> dict:
    """全ポイントで共通する検索用metadataを作る。"""
    stat = path.stat()
    return {
        "source_id": source_id,
        "type": "",
        "file": str(path.resolve()),
        "file_hash": file_hash,
        "modified_time": datetime.fromtimestamp(
            stat.st_mtime, tz=timezone.utc
        ).isoformat(),
        "embedding_model": MODEL_ID,
        "embedding_version": MODEL_REVISION,
        "indexed_at": indexed_at,
    }


def _prepare_source(path: Path, kind: str, stack: ExitStack) -> dict:
    """GPUを使わない準備（書庫の展開・動画フレーム抽出・画像サイズ取得・TXT分割）を行う。

    一時ファイルはstackを閉じるまで残す。PDFはページ描画のロックがスレッド単位のため、
    ここでは描画せず、計算時にメインスレッドで描画する。
    """
    if kind == "zip":
        members = stack.enter_context(extract_archive(path, TEMP_ROOT))
        return {
            "kind": "zip",
            "path": path,
            "members": [
                (member, _prepare_source(member.path, member.kind, stack)) for member in members
            ],
        }
    if kind == "text":
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        return {"kind": "text", "path": path, "chunks": _chunk_text(text)}
    if kind == "image":
        from PIL import Image

        with Image.open(path) as image:
            width, height = image.size
        return {"kind": "image", "path": path, "width": width, "height": height}
    if kind == "pdf":
        return {"kind": "pdf", "path": path}
    frames = stack.enter_context(extract_video_frames(path))
    return {"kind": "video", "path": path, "frames": frames}


def _image_inputs(prepared: dict) -> list[Path]:
    """まとめてEmbeddingする画像（単体画像と動画フレーム）のパスを返す。"""
    if prepared["kind"] == "image":
        return [prepared["path"]]
    if prepared["kind"] == "video":
        return [frame.path for frame in prepared["frames"]]
    return []


def _points_for(
    prepared: dict,
    source_id: str,
    file_hash: str,
    indexed_at: str,
    embedder: EmbeddingProvider,
    image_vectors: Iterator,
) -> list[PointStruct]:
    """書庫以外の1ファイル分のポイントを作る。画像・動画フレームはimage_vectorsから順に使う。"""
    path = prepared["path"]
    kind = prepared["kind"]
    base_payload = _base_payload(path, source_id, file_hash, indexed_at)
    vectors = []
    records = []

    if kind == "text":
        chunks = prepared["chunks"]
        vectors = embedder.embed_texts(chunks)
        records = [
            (
                "text",
                str(index),
                {"text": chunk, "chunk_index": index},
            )
            for index, chunk in enumerate(chunks)
        ]
    elif kind == "pdf":
        with render_pdf_pages(path, TEMP_ROOT) as pages:
            for page in pages:
                vectors.extend(embedder.embed_images([page.path]))
                records.append((
                    "pdf_page", f"{file_hash}:{page.number}",
                    {"page": page.number, "page_count": page.page_count},
                ))
    elif kind == "image":
        vectors = [next(image_vectors)]
        records = [
            (
                "image",
                "image",
                {"width": prepared["width"], "height": prepared["height"]},
            )
        ]
    else:
        frames = prepared["frames"]
        vectors = [next(image_vectors) for _ in frames]
        records = [
            (
                "video_frame",
                f"{frame.time:.3f}",
                {
                    "time": frame.time,
                    "scene_start": frame.scene_start,
                    "scene_end": frame.scene_end,
                },
            )
            for frame in frames
        ]

    points = []
    for vector, (point_kind, unit_key, extra_payload) in zip(
        vectors, records, strict=True
    ):
        payload = dict(base_payload)
        payload["type"] = point_kind
        payload.update(extra_payload)
        points.append(
            PointStruct(
                id=_point_id(source_id, point_kind, unit_key),
                vector=vector.tolist(),
                payload=payload,
            )
        )
    return points


def _build_points(
    prepared: dict,
    source_id: str,
    file_hash: str,
    indexed_at: str,
    embedder: EmbeddingProvider,
) -> list[PointStruct]:
    """準備済みの1ファイルをEmbeddingし、Qdrantポイントを作る。

    書庫内の画像と動画フレームは、1回のembed_imagesにまとめて渡す。
    """
    targets = prepared["members"] if prepared["kind"] == "zip" else [(None, prepared)]
    image_paths = [path for _, item in targets for path in _image_inputs(item)]
    image_vectors = iter(embedder.embed_images(image_paths) if image_paths else [])
    archive_payload = (
        _base_payload(prepared["path"], source_id, file_hash, indexed_at)
        if prepared["kind"] == "zip" else {}
    )
    points = []
    for member, item in targets:
        item_points = _points_for(item, source_id, file_hash, indexed_at, embedder, image_vectors)
        if member is not None:
            for point in item_points:
                point.id = _point_id(
                    source_id, "zip", f"{file_hash}:{member.name}:{point.id}"
                )
                point.payload.update(
                    {key: value for key, value in archive_payload.items() if key != "type"}
                )
                point.payload["archive_member"] = member.name
        points.extend(item_points)
    if next(image_vectors, None) is not None:
        raise RuntimeError("画像のEmbedding結果の件数が一致しません")
    if prepared["kind"] == "zip" and not points:
        raise ValueError("ZIP内に登録可能な内容がありません")
    return points


def _create_points(
    path: Path,
    kind: str,
    source_id: str,
    file_hash: str,
    indexed_at: str,
    embedder: EmbeddingProvider,
) -> list[PointStruct]:
    """1ファイルのEmbeddingとQdrantポイントを作る。"""
    with ExitStack() as stack:
        prepared = _prepare_source(path, kind, stack)
        return _build_points(prepared, source_id, file_hash, indexed_at, embedder)


def _prepare_file(path: Path, kind: str, prior_hash: str | None) -> tuple:
    """準備スレッドで、ハッシュ計算と登録の準備を行う。

    ハッシュが前回と同じなら準備を省き、(hash, None, None) を返す。
    準備した場合は (hash, prepared, stack) を返し、呼び出し側がstackを閉じる。
    """
    file_hash = _file_hash(path)
    if file_hash == prior_hash:
        return file_hash, None, None
    stack = ExitStack()
    try:
        prepared = _prepare_source(path, kind, stack)
    except BaseException:
        stack.close()
        raise
    return file_hash, prepared, stack


@dataclass(frozen=True)
class _WorkItem:
    """変更なしと判定できず、ハッシュ計算・登録が必要なファイル。"""

    path: Path
    kind: str
    source_id: str
    resolved: str
    size: int
    mtime_ns: int
    prior_hash: str | None


def _prepare_manifest(connection: sqlite3.Connection) -> None:
    """SQLiteにファイルごとの完了状態を用意する。"""
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS indexed_files (
            source_id TEXT PRIMARY KEY,
            file_path TEXT NOT NULL,
            file_hash TEXT NOT NULL,
            indexed_at TEXT NOT NULL,
            index_version TEXT NOT NULL DEFAULT ''
        )
        """
    )
    columns = {row[1] for row in connection.execute("PRAGMA table_info(indexed_files)")}
    if "index_version" not in columns:
        connection.execute("ALTER TABLE indexed_files ADD COLUMN index_version TEXT NOT NULL DEFAULT ''")
    # 差分更新で、サイズと更新日時が同じファイルのハッシュ計算を省くための列。
    if "file_size" not in columns:
        connection.execute("ALTER TABLE indexed_files ADD COLUMN file_size INTEGER")
    if "file_mtime_ns" not in columns:
        connection.execute("ALTER TABLE indexed_files ADD COLUMN file_mtime_ns INTEGER")
    connection.commit()


def _scan_files(
    roots: Sequence[Path], selected_kinds: set[str]
) -> tuple[list[Path], list[dict]]:
    """各フォルダーの対応ファイルを集める。一覧を読めないフォルダーは記録して続ける。"""
    files: list[Path] = []
    failures: list[dict] = []

    def record_failure(error: OSError) -> None:
        """一覧を読めなかったフォルダーと理由を記録する。"""
        failures.append({"path": str(error.filename or ""), "error": str(error)})

    for root in roots:
        for current, directory_names, file_names in os.walk(root, onerror=record_failure):
            # エクスプローラーのサムネイル置き場は索引しない。
            directory_names[:] = sorted(name for name in directory_names if name != THUMB_DIR_NAME)
            for name in file_names:
                path = Path(current) / name
                if _file_kind(path) in selected_kinds:
                    files.append(path)
    return sorted(files), failures


def _is_under(path: str, directories: Iterable[str]) -> bool:
    """パスが指定フォルダーのどれか（またはそのもの）の配下か返す。"""
    target = Path(path)
    return any(target.is_relative_to(Path(directory)) for directory in directories if directory)


def index_directory(
    root: Path | Sequence[Path] = DATA_ROOTS,
    type_values: Iterable[str] | None = None,
    rebuild: bool = False,
    progress_callback: Callable[[dict], None] | None = None,
    prune_missing: bool = False,
) -> dict:
    """対応ファイルを登録し、重複・更新状態を管理する。

    prune_missingがTrueなら、対象フォルダーから消えたファイルの登録を削除する。
    一覧を読めなかったフォルダー配下の登録は削除しない。
    """
    roots = [root] if isinstance(root, Path) else list(root)
    index_roots = [item.expanduser().resolve() for item in roots]
    for index_root in index_roots:
        if not index_root.is_dir():
            raise FileNotFoundError(f"入力ディレクトリがありません: {index_root}")

    selected_kinds = _selected_kinds(type_values)
    source_files, scan_failures = _scan_files(index_roots, selected_kinds)
    summary = {
        "root": str(index_roots[0]),
        "roots": [str(item) for item in index_roots],
        "indexed": 0,
        "skipped": 0,
        "removed": 0,
        "points": 0,
        "errors": list(scan_failures),
    }

    def report_progress(event: str, **details: object) -> None:
        """登録処理の進捗を呼び出し元へ通知する。"""
        if progress_callback is not None:
            progress_callback({"event": event, **details})

    report_progress(
        "started",
        processed=0,
        total=len(source_files),
        message=f"インデックス対象ファイル: {len(source_files)}件",
    )
    for failure in scan_failures:
        report_progress(
            "scan_error",
            result="error",
            message=f"フォルダーを読み取れません: {failure['path']} - {failure['error']}",
        )
    if not source_files and not rebuild and not prune_missing:
        return summary

    embedder = None
    client = open_client()
    connection = sqlite3.connect(INDEX_STATE_PATH)
    try:
        _prepare_manifest(connection)
        if rebuild:
            clear_collection(client)
            connection.execute("DELETE FROM indexed_files")
            connection.commit()
        else:
            ensure_collection(client)

        current_paths = set()
        processed = 0
        work: list[_WorkItem] = []

        def finish_file(path: Path, result: str, error_message: str) -> None:
            """1ファイルの処理結果を進捗として通知する。"""
            nonlocal processed
            processed += 1
            if result == "indexed":
                message = f"登録完了: {path.name}"
            elif result == "error":
                message = f"エラー: {path.name} - {error_message}"
            else:
                message = ""
            report_progress(
                "file_completed",
                processed=processed,
                total=len(source_files),
                path=str(path),
                result=result,
                error=error_message,
                message=message,
            )

        def record_error(path: Path, error: Exception) -> None:
            """1ファイルのエラーを記録し、処理を続ける。"""
            connection.rollback()
            summary["errors"].append({"path": str(path), "error": str(error)})
            finish_file(path, "error", str(error))

        # 1回目: サイズと更新日時が前回と同じファイルは、ハッシュ計算なしで飛ばす。
        # ファイル情報は共有フォルダーの応答待ちが長いので、STAT_WORKERS本で並列に取得する。
        stat_pool = ThreadPoolExecutor(max_workers=STAT_WORKERS, thread_name_prefix="index-stat")
        # 取得できた順（一覧の順）に受け取り、確認の進み具合を通知しながら判定する。
        stat_results = stat_pool.map(_stat_source, source_files)
        for checked, (path, stat_result) in enumerate(zip(source_files, stat_results), start=1):
            kind = _file_kind(path)
            report_progress(
                "file_started",
                phase="check",
                checked=checked,
                processed=processed,
                total=len(source_files),
                path=str(path),
                message="",
            )
            try:
                if isinstance(stat_result, Exception):
                    raise stat_result
                resolved, stat = stat_result
                current_paths.add(str(resolved))
                source_id = _source_id_for_resolved(resolved)
                prior = connection.execute(
                    "SELECT file_hash, index_version, file_size, file_mtime_ns "
                    "FROM indexed_files WHERE source_id = ?",
                    (source_id,),
                ).fetchone()
                version_ok = prior is not None and (kind != "zip" or prior[1] == ZIP_INDEX_VERSION)
                if (
                    version_ok
                    and prior[2] == stat.st_size
                    and prior[3] == stat.st_mtime_ns
                    and source_hash_exists(client, source_id, prior[0])
                ):
                    summary["skipped"] += 1
                    finish_file(path, "skipped", "")
                    continue
                work.append(_WorkItem(
                    path=path, kind=kind, source_id=source_id, resolved=str(resolved),
                    size=stat.st_size, mtime_ns=stat.st_mtime_ns,
                    prior_hash=prior[0] if version_ok else None,
                ))
            except Exception as error:
                record_error(path, error)
        stat_pool.shutdown(cancel_futures=True)

        check_errors = len(summary["errors"]) - len(scan_failures)
        report_progress(
            "check_completed",
            processed=processed,
            total=len(source_files),
            message=(
                f"変更確認が終わりました。登録が必要: {len(work)}件、変更なし: {summary['skipped']}件"
                + (f"、エラー: {check_errors}件" if check_errors else "")
            ),
        )

        # 2回目: 準備スレッドPREPARE_WORKERS本がハッシュ計算・展開を進め、準備が終わった順にEmbeddingする。
        pending: dict = {}
        with ThreadPoolExecutor(max_workers=PREPARE_WORKERS, thread_name_prefix="index-prepare") as preparer:
            next_index = 0

            def submit_next() -> None:
                """準備中・準備済みのファイルがPREPARE_WORKERS件になるまで準備スレッドへ渡す。"""
                nonlocal next_index
                while next_index < len(work) and len(pending) < PREPARE_WORKERS:
                    item = work[next_index]
                    future = preparer.submit(_prepare_file, item.path, item.kind, item.prior_hash)
                    pending[future] = (next_index, item)
                    next_index += 1

            try:
                submit_next()
                while pending:
                    done, _running = wait(pending, return_when=FIRST_COMPLETED)
                    # 準備が終わったものの中で、一覧の順番が早いものから処理する。
                    future = min(done, key=lambda candidate: pending[candidate][0])
                    _order, item = pending.pop(future)
                    submit_next()
                    report_progress(
                        "file_started",
                        phase="index",
                        processed=processed,
                        total=len(source_files),
                        path=str(item.path),
                        message="",
                    )
                    try:
                        file_hash, prepared, stack = future.result()
                        with stack or ExitStack() as cleanup:
                            if prepared is None:
                                if source_hash_exists(client, item.source_id, file_hash):
                                    # 内容は同じで更新日時だけ変わった場合は、記録だけ更新する。
                                    connection.execute(
                                        "UPDATE indexed_files SET file_size = ?, file_mtime_ns = ? "
                                        "WHERE source_id = ?",
                                        (item.size, item.mtime_ns, item.source_id),
                                    )
                                    connection.commit()
                                    summary["skipped"] += 1
                                    finish_file(item.path, "skipped", "")
                                    continue
                                # 登録が見つからない場合は、ここで準備して登録し直す。
                                prepared = _prepare_source(item.path, item.kind, cleanup)
                            if embedder is None:
                                embedder = EmbeddingProvider()
                            indexed_at = datetime.now(timezone.utc).isoformat()
                            points = _build_points(
                                prepared, item.source_id, file_hash, indexed_at, embedder
                            )
                        if not points:
                            summary["skipped"] += 1
                            finish_file(item.path, "skipped", "")
                            continue
                        upsert_points(client, points)
                        delete_old_source_points(client, item.source_id, file_hash)
                        connection.execute(
                            """
                            INSERT INTO indexed_files
                                (source_id, file_path, file_hash, indexed_at, index_version,
                                 file_size, file_mtime_ns)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(source_id) DO UPDATE SET
                                file_path = excluded.file_path,
                                file_hash = excluded.file_hash,
                                indexed_at = excluded.indexed_at,
                                index_version = excluded.index_version,
                                file_size = excluded.file_size,
                                file_mtime_ns = excluded.file_mtime_ns
                            """,
                            (item.source_id, item.resolved, file_hash, indexed_at,
                             ZIP_INDEX_VERSION if item.kind == "zip" else "",
                             item.size, item.mtime_ns),
                        )
                        connection.commit()
                        summary["indexed"] += 1
                        summary["points"] += len(points)
                        finish_file(item.path, "indexed", "")
                    except Exception as error:
                        record_error(item.path, error)
            finally:
                # 途中で終了した場合も、準備済みの一時ファイルを片付ける。
                for future in list(pending):
                    pending.pop(future)
                    try:
                        _hash, _prepared, stack = future.result()
                    except Exception:
                        continue
                    if stack is not None:
                        stack.close()

        if prune_missing and not rebuild:
            root_texts = [str(item) for item in index_roots]
            failed_texts = [failure["path"] for failure in scan_failures]
            stale = [
                (source_id, file_path)
                for source_id, file_path in connection.execute(
                    "SELECT source_id, file_path FROM indexed_files"
                ).fetchall()
                if _is_under(file_path, root_texts)
                and file_path not in current_paths
                and not _is_under(file_path, failed_texts)
                and _file_kind(Path(file_path)) in selected_kinds
            ]
            for source_id, file_path in stale:
                try:
                    delete_source_points(client, source_id)
                    connection.execute("DELETE FROM indexed_files WHERE source_id = ?", (source_id,))
                    connection.commit()
                    summary["removed"] += 1
                    report_progress("file_removed", message=f"登録削除（ファイルなし）: {Path(file_path).name}")
                except Exception as error:
                    connection.rollback()
                    summary["errors"].append({"path": file_path, "error": str(error)})
                    report_progress(
                        "file_removed", result="error",
                        message=f"登録削除に失敗: {Path(file_path).name} - {error}",
                    )
    finally:
        connection.close()
        client.close()
    return summary
