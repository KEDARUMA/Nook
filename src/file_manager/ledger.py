"""検索ルート以下の全ファイルを記録するファイル台帳（RAGのインデックスとは別のSQLite）。

ファイルのパス・サイズ・更新日時・種類を記録し、動画は長さ・解像度・コーデックも記録する。
サイズと更新日時が変わっていないファイルは調べ直さない。場面検出の結果もしきい値ごとに保存する。
フォルダーの更新日時も記録し、通常の更新では更新日時が変わったフォルダーの直下だけを読んで
ファイルの増減を反映する。中身だけの更新は全件走査か、呼び出し側が指定した既存ファイルの確認で拾う。
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from stat import S_ISDIR
from typing import Callable, Iterable, TypeVar

# 定数: 台帳の既定の保存先（RAGのindex_state.sqlite3とは別）。
DEFAULT_LEDGER_PATH = Path("/home/nook/runtime/file_ledger.sqlite3")
# 定数: ファイルマネージャーが各フォルダーに作るサムネイル置き場（台帳へ入れない）。
THUMB_DIR_NAME = ".thumb"
# 定数: 直下を読めなかったフォルダーに記録する更新日時（次回必ず読み直させる）。
FAILED_MTIME_NS = -1
# 定数: ファイル情報の取得と、動画の情報取得を並列に行う本数。
STAT_WORKERS = 16
PROBE_WORKERS = 16
# 定数: 台帳更新の書き込みを確定する間隔（秒）。長く確定しないと、他の書き込み（ファイルマネージャーの操作）を待たせるため。
COMMIT_INTERVAL = 0.5
# 定数: 拡張子からファイルの種類を決める対応表。
KIND_BY_SUFFIX = {
    **{suffix: "video" for suffix in (".mp4", ".mov", ".mkv", ".avi", ".webm")},
    **{suffix: "image" for suffix in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")},
    **{suffix: "archive" for suffix in (".zip", ".rar", ".cbz", ".cbr")},
    **{suffix: "ebook" for suffix in (".epub", ".azw3", ".mobi")},
    ".pdf": "pdf",
    ".txt": "text",
}
# 定数: 台帳のテーブル定義。
SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    kind TEXT NOT NULL,
    scanned_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS videos (
    path TEXT PRIMARY KEY,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    duration REAL,
    fps REAL,
    width INTEGER,
    height INTEGER,
    codec TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS scenes (
    path TEXT NOT NULL,
    threshold REAL NOT NULL,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    scenes_json TEXT NOT NULL,
    PRIMARY KEY (path, threshold)
);
CREATE TABLE IF NOT EXISTS dirs (
    path TEXT PRIMARY KEY,
    mtime_ns INTEGER NOT NULL
);
"""
# 定数: 同期で変わったパスを、台帳の変更と同じトランザクションに記録するSQL。
SYNC_RAG_SCHEMA = """
CREATE TABLE IF NOT EXISTS rag_pending (
    path TEXT PRIMARY KEY,
    revision BLOB NOT NULL
);
CREATE TEMP TRIGGER rag_pending_insert AFTER INSERT ON main.files BEGIN
    INSERT OR REPLACE INTO rag_pending VALUES (new.path, randomblob(16));
END;
CREATE TEMP TRIGGER rag_pending_update AFTER UPDATE OF size, mtime_ns ON main.files BEGIN
    INSERT OR REPLACE INTO rag_pending VALUES (new.path, randomblob(16));
END;
CREATE TEMP TRIGGER rag_pending_delete AFTER DELETE ON main.files BEGIN
    INSERT OR REPLACE INTO rag_pending VALUES (old.path, randomblob(16));
END;
"""


@dataclass
class VideoInfo:
    """台帳に記録した動画の情報。"""

    path: Path
    size: int
    mtime_ns: int
    duration: float


def file_kind(path: Path) -> str:
    """拡張子からファイルの種類（video・image・archive・pdf・text・other）を返す。"""
    return KIND_BY_SUFFIX.get(path.suffix.casefold(), "other")


def connect(ledger_path: Path = DEFAULT_LEDGER_PATH) -> sqlite3.Connection:
    """台帳を開き、テーブルがなければ作る。"""
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(ledger_path))
    connection.execute("PRAGMA journal_mode=WAL")
    connection.executescript(SCHEMA)
    return connection


def track_rag_changes(connection: sqlite3.Connection) -> None:
    """この同期の変更だけを、再試行できるよう台帳に記録する。"""
    connection.executescript(SYNC_RAG_SCHEMA)


def _under(column: str) -> str:
    """指定フォルダー以下のパスだけに絞るSQL条件（LIKEの特殊文字の影響を受けない）。"""
    return f"substr({column}, 1, length(?)) = ?"


def _prefix(folder: Path) -> str:
    """フォルダー以下を表すパスの先頭部分（末尾にOSの区切り文字を付ける）。"""
    return str(folder).rstrip("/\\") + os.sep


def probe_video(path: Path) -> dict:
    """ffprobeで動画の長さ・fps・解像度・コーデックを調べる。失敗時はerrorに理由を入れる。"""
    completed = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=codec_name,width,height,avg_frame_rate,r_frame_rate:format=duration",
            "-of", "json", str(path),
        ],
        capture_output=True, text=True, check=False,
    )
    if completed.returncode != 0:
        return {"error": completed.stderr.strip()[-300:] or f"ffprobe exit={completed.returncode}"}
    data = json.loads(completed.stdout or "{}")
    streams = data.get("streams") or []
    if not streams:
        return {"error": "映像ストリームがありません"}
    stream = streams[0]
    fps = 0.0
    for key in ("avg_frame_rate", "r_frame_rate"):
        numerator, _, denominator = str(stream.get(key, "0/0")).partition("/")
        try:
            fps = float(numerator) / float(denominator or 1)
        except (ValueError, ZeroDivisionError):
            fps = 0.0
        if fps > 0:
            break
    try:
        duration = float(data.get("format", {}).get("duration") or 0)
    except ValueError:
        duration = 0.0
    return {
        "duration": duration, "fps": fps, "width": stream.get("width"),
        "height": stream.get("height"), "codec": stream.get("codec_name"), "error": None,
    }


def _stat(path: Path) -> tuple[Path, os.stat_result | OSError | None]:
    """ファイル情報を取る。消失はNone、その他の読み取り失敗は理由を返す。"""
    try:
        return path, os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return path, None
    except OSError as error:
        return path, error


def _list_dir(path: Path) -> tuple[int, list[str], list[str]]:
    """フォルダーの更新日時を取ってから直下を読み、(更新日時, サブフォルダー名, ファイル名)を返す。

    先に更新日時を取るので、読んでいる間に起きた変化は次回の確認で拾える。
    os.walkと同じく、リンク先のフォルダーには入らない。サムネイル置き場も除く。
    """
    mtime_ns = os.stat(path).st_mtime_ns
    directories: list[str] = []
    files: list[str] = []
    with os.scandir(path) as entries:
        for entry in entries:
            try:
                is_dir = entry.is_dir()
            except OSError:
                is_dir = False
            if not is_dir:
                files.append(entry.name)
            elif not entry.is_symlink() and entry.name != THUMB_DIR_NAME:
                directories.append(entry.name)
    return mtime_ns, sorted(directories), sorted(files)


def _try_list_dir(path: Path) -> tuple[int, list[str], list[str]] | OSError:
    """_list_dirの結果を返す。読めなければ例外を返す（並列実行用）。"""
    try:
        return _list_dir(path)
    except OSError as error:
        return error


def _dir_mtime(path: str) -> int | None | OSError:
    """フォルダーの更新日時を返す。消えた（フォルダーでなくなった）ならNone、読めなければ例外を返す。"""
    try:
        stat = os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as error:
        return error
    return stat.st_mtime_ns if S_ISDIR(stat.st_mode) else None


def _walk(folder: Path, failed_dirs: list[str], dir_times: dict[str, int], summary: dict) -> list[Path]:
    """フォルダー以下をたどってファイルのパスを返し、各フォルダーの更新日時をdir_timesへ記録する。"""
    paths: list[Path] = []
    pending = [folder]
    while pending:
        current = pending.pop()
        try:
            mtime_ns, directories, files = _list_dir(current)
        except OSError as error:
            failed_dirs.append(_prefix(current))
            _record_sync_error(summary, current, error)
            dir_times[str(current)] = FAILED_MTIME_NS
            continue
        dir_times[str(current)] = mtime_ns
        pending.extend(current / name for name in reversed(directories))
        paths.extend(current / name for name in files)
    return paths


def path_missing(path: str | Path) -> bool:
    """通信や権限のエラーを、ファイルが消えた扱いにしない。"""
    try:
        os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return False
    return False


def _record_sync_error(summary: dict, path: str | Path, error: str | OSError) -> None:
    """同期結果に失敗したパスと理由を残す。"""
    summary["errors"].append({"path": str(path), "error": str(error)})


def _child_rows(connection: sqlite3.Connection, table: str, directory: str) -> set[str]:
    """台帳のtableから、フォルダー直下（孫以下を除く）のパスを返す。"""
    prefix = _prefix(Path(directory))
    return {
        row[0]
        for row in connection.execute(
            f"SELECT path FROM {table} WHERE {_under('path')} AND instr(substr(path, length(?) + 1), ?) = 0",
            (prefix, prefix, prefix, os.sep),
        )
    }


def _forget_file(connection: sqlite3.Connection, key: str) -> None:
    """消えたファイルの記録を台帳から消す。"""
    for table in ("files", "videos", "scenes"):
        connection.execute(f"DELETE FROM {table} WHERE path = ?", (key,))


def _forget_dir(connection: sqlite3.Connection, directory: str) -> int:
    """消えたフォルダーとその配下の記録を台帳から消し、消したファイル数を返す。"""
    prefix = _prefix(Path(directory))
    removed = connection.execute(f"DELETE FROM files WHERE {_under('path')}", (prefix, prefix)).rowcount
    for table in ("videos", "scenes"):
        connection.execute(f"DELETE FROM {table} WHERE {_under('path')}", (prefix, prefix))
    connection.execute(f"DELETE FROM dirs WHERE path = ? OR {_under('path')}", (directory, prefix, prefix))
    return removed


def _known_dirs(connection: sqlite3.Connection, folder: Path) -> dict[str, int]:
    """台帳に記録したフォルダー（folder自身を含む）と更新日時を返す。"""
    prefix = _prefix(folder)
    return dict(
        connection.execute(
            f"SELECT path, mtime_ns FROM dirs WHERE path = ? OR {_under('path')}", (str(folder), prefix, prefix)
        )
    )


class _Committer:
    """台帳更新の書き込みを一定間隔で確定し、確定のたびにpauseを呼んで他の書き込みへ譲る。"""

    def __init__(self, connection: sqlite3.Connection, pause: Callable[[], None] | None = None) -> None:
        self.connection = connection
        self.pause = pause
        self.last = time.monotonic()

    def tick(self) -> None:
        """前回の確定からCOMMIT_INTERVAL秒たっていれば確定する（途中で止まっても困らない所でだけ呼ぶ）。"""
        if time.monotonic() - self.last >= COMMIT_INTERVAL:
            self.commit()

    def commit(self) -> None:
        """確定し、他の書き込みが終わるのを待つ（pauseがあれば）。"""
        self.connection.commit()
        if self.pause is not None:
            self.pause()
        self.last = time.monotonic()


# 型: 件数を数える工程でも、元の項目の型を保持する。
_ProgressItem = TypeVar("_ProgressItem")
_ReportStage = Callable[[str, int, int | None], None]


def _track_sync(
    values: Iterable[_ProgressItem], total: int, stage: str, report: _ReportStage,
) -> Iterable[_ProgressItem]:
    """工程の開始・完了と、処理中は一定間隔で実測した件数を通知する。"""
    report(stage, 0, total)
    last = time.monotonic()
    for done, value in enumerate(values, 1):
        yield value
        now = time.monotonic()
        if done == total or now - last >= 0.5:
            report(stage, done, total)
            last = now


def _full_update(
    connection: sqlite3.Connection, folder: Path, summary: dict, now: str, progress: Callable[[str], None],
    committer: _Committer, report: _ReportStage, *, complete_only: bool = False,
) -> list[tuple[Path, int, int]]:
    """フォルダー以下を全件走査して台帳とフォルダーの記録を更新し、調べる動画を返す。

    ファイルの反映は途中でも確定する。フォルダーの記録は最後に置き換えるので、途中で止まっても次回は全件走査し直す。
    """
    prefix = _prefix(folder)
    failed_dirs: list[str] = []
    dir_times: dict[str, int] = {}
    report("scan", 0, None)
    paths = _walk(folder, failed_dirs, dir_times, summary)
    progress(f"台帳: {folder} のファイル {len(paths)}件を確認しています…")
    summary["walk_errors"] += len(failed_dirs)
    summary["scanned_dirs"] += len(dir_times)
    if complete_only and failed_dirs:
        # オブジェクトの一覧が途中で失敗した場合は以前の登録を使う。
        return []

    known = {
        row[0]: (row[1], row[2])
        for row in connection.execute(
            f"SELECT path, size, mtime_ns FROM files WHERE {_under('path')}", (prefix, prefix)
        )
    }
    video_rows = {
        row[0]: (row[1], row[2])
        for row in connection.execute(
            f"SELECT path, size, mtime_ns FROM videos WHERE {_under('path')}", (prefix, prefix)
        )
    }
    seen: set[str] = set()
    unreadable: set[str] = set()
    to_probe: list[tuple[Path, int, int]] = []
    with ThreadPoolExecutor(STAT_WORKERS) as pool:
        checks = _track_sync(pool.map(_stat, paths), len(paths), "files", report)
        if complete_only:
            checked = list(checks)
            failures = [(path, info) for path, info in checked if info is None or isinstance(info, OSError)]
            for path, error in failures:
                _record_sync_error(summary, path, error or "走査中にS3オブジェクトが変更されました")
            if failures:
                summary["walk_errors"] += len(failures)
                return []
            checks = iter(checked)
        for count, (path, stat) in enumerate(checks, 1):
            if count % 5000 == 0:
                progress(f"台帳: {count}/{len(paths)}件確認")
            if stat is None:
                continue
            key = str(path)
            if isinstance(stat, OSError):
                _record_sync_error(summary, path, stat)
                unreadable.add(key)
                dir_times[str(path.parent)] = FAILED_MTIME_NS
                continue
            seen.add(key)
            values = (stat.st_size, stat.st_mtime_ns)
            kind = file_kind(path)
            if known.get(key) != values:
                summary["added" if key not in known else "changed"] += 1
                connection.execute(
                    "INSERT OR REPLACE INTO files (path, size, mtime_ns, kind, scanned_at) VALUES (?, ?, ?, ?, ?)",
                    (key, *values, kind, now),
                )
                committer.tick()
            if kind == "video" and video_rows.get(key) != values:
                to_probe.append((path, *values))
    summary["files"] += len(seen)

    # 消えたファイルを台帳から消す（読めなかったフォルダー以下は残す）。
    report("ledger", 0, None)
    for key in set(known) - seen - unreadable:
        if any(key.startswith(failed) for failed in failed_dirs):
            continue
        _forget_file(connection, key)
        summary["removed"] += 1
        committer.tick()

    # フォルダーの記録を今回の走査結果に置き換える（読めなかったフォルダー以下は残す）。
    for key in set(_known_dirs(connection, folder)) - set(dir_times):
        if not any(_prefix(Path(key)).startswith(failed) for failed in failed_dirs):
            connection.execute("DELETE FROM dirs WHERE path = ?", (key,))
    connection.executemany("INSERT OR REPLACE INTO dirs (path, mtime_ns) VALUES (?, ?)", dir_times.items())
    committer.commit()
    return to_probe


def _refresh_file_stats(
    connection: sqlite3.Connection, folder: Path, summary: dict, now: str, progress: Callable[[str], None],
    committer: _Committer, check_modified: Callable[[str], bool], report: _ReportStage,
) -> None:
    """指定された既存ファイルの上書きを検出し、台帳のサイズと日時を更新する。"""
    prefix = _prefix(folder)
    known = {
        path: (size, mtime_ns)
        for path, size, mtime_ns in connection.execute(
            f"SELECT path, size, mtime_ns FROM files WHERE {_under('path')}", (prefix, prefix)
        )
        if check_modified(Path(path).name)
    }
    if known:
        progress(f"台帳: {folder} の登録対象ファイル {len(known)}件の更新を確認しています…")
    with ThreadPoolExecutor(STAT_WORKERS) as pool:
        for path, stat in _track_sync(pool.map(_stat, map(Path, known)), len(known), "files", report):
            if isinstance(stat, OSError):
                _record_sync_error(summary, path, stat)
                continue
            if stat is None or S_ISDIR(stat.st_mode):
                continue
            key = str(path)
            old = known[key]
            values = (stat.st_size, stat.st_mtime_ns)
            if values == old:
                continue
            summary["changed"] += connection.execute(
                "UPDATE files SET size = ?, mtime_ns = ?, scanned_at = ? WHERE path = ? AND size = ? AND mtime_ns = ?",
                (*values, now, key, *old),
            ).rowcount
            committer.tick()


def _dir_update(
    connection: sqlite3.Connection, folder: Path, summary: dict, now: str, progress: Callable[[str], None],
    committer: _Committer, check_modified: Callable[[str], bool] | None, report: _ReportStage,
) -> list[tuple[Path, int, int]]:
    """記録したフォルダーの更新日時を比べ、変わったフォルダーの直下だけ読んでファイルの増減を反映する。

    フォルダーの更新日時は、そのフォルダーのファイルを反映し終えてから記録する（途中で止まっても次回読み直す）。
    """
    if check_modified is not None:
        _refresh_file_stats(connection, folder, summary, now, progress, committer, check_modified, report)
        committer.commit()
    known_dirs = _known_dirs(connection, folder)
    progress(f"台帳: {folder} のフォルダー {len(known_dirs)}件の更新日時を確認しています…")
    pending: list[Path] = []
    with ThreadPoolExecutor(STAT_WORKERS) as pool:
        checks = zip(known_dirs, pool.map(_dir_mtime, known_dirs))
        for key, current in _track_sync(checks, len(known_dirs), "folders", report):
            if isinstance(current, OSError):
                summary["walk_errors"] += 1
                _record_sync_error(summary, key, current)
            elif current is None:
                summary["removed"] += _forget_dir(connection, key)
                committer.tick()
            elif current != known_dirs[key]:
                pending.append(Path(key))

        # 変わったフォルダーの直下を読み、新しいサブフォルダーは続けて読む。
        while pending:
            progress(f"台帳: 更新されたフォルダー {len(pending)}件の中身を確認しています…")
            listings = list(_track_sync(pool.map(_try_list_dir, pending), len(pending), "listings", report))
            summary["scanned_dirs"] += len(pending)
            next_pending: list[Path] = []
            new_paths: list[Path] = []
            # 読み終えたフォルダーの更新日時（ファイルを反映してから記録する）。
            dir_times: dict[str, int] = {}
            for directory, listing in zip(pending, listings):
                key = str(directory)
                if isinstance(listing, OSError):
                    summary["walk_errors"] += 1
                    _record_sync_error(summary, directory, listing)
                    # 新しいフォルダーは記録だけ作って次回読み直す（既存フォルダーの記録は変えない）。
                    connection.execute(
                        "INSERT OR IGNORE INTO dirs (path, mtime_ns) VALUES (?, ?)", (key, FAILED_MTIME_NS)
                    )
                    continue
                mtime_ns, directories, files = listing
                current_files = {str(directory / name) for name in files}
                recorded_files = _child_rows(connection, "files", key)
                for gone in recorded_files - current_files:
                    _forget_file(connection, gone)
                    summary["removed"] += 1
                    committer.tick()
                new_paths.extend(Path(path) for path in sorted(current_files - recorded_files))
                current_dirs = {str(directory / name) for name in directories}
                recorded_dirs = _child_rows(connection, "dirs", key)
                for gone in recorded_dirs - current_dirs:
                    summary["removed"] += _forget_dir(connection, gone)
                    committer.tick()
                next_pending.extend(Path(path) for path in sorted(current_dirs - recorded_dirs))
                dir_times[key] = mtime_ns
            checks = pool.map(_stat, new_paths)
            for path, stat in _track_sync(checks, len(new_paths), "new-files", report):
                if stat is None:
                    continue
                if isinstance(stat, OSError):
                    _record_sync_error(summary, path, stat)
                    dir_times[str(path.parent)] = FAILED_MTIME_NS
                    continue
                connection.execute(
                    "INSERT OR REPLACE INTO files (path, size, mtime_ns, kind, scanned_at) VALUES (?, ?, ?, ?, ?)",
                    (str(path), stat.st_size, stat.st_mtime_ns, file_kind(path), now),
                )
                summary["added"] += 1
                committer.tick()
            report("ledger", 0, None)
            connection.executemany("INSERT OR REPLACE INTO dirs (path, mtime_ns) VALUES (?, ?)", dir_times.items())
            committer.commit()
            pending = next_pending

    prefix = _prefix(folder)
    summary["files"] += connection.execute(
        f"SELECT COUNT(*) FROM files WHERE {_under('path')}", (prefix, prefix)
    ).fetchone()[0]
    # 新しく増えた動画（台帳に動画の情報がないもの）だけ調べる。
    return [
        (Path(path), size, mtime_ns)
        for path, size, mtime_ns in connection.execute(
            "SELECT f.path, f.size, f.mtime_ns FROM files f LEFT JOIN videos v ON v.path = f.path"
            f" WHERE f.kind = 'video' AND {_under('f.path')}"
            " AND (v.path IS NULL OR v.size != f.size OR v.mtime_ns != f.mtime_ns)",
            (prefix, prefix),
        ).fetchall()
    ]


def update_ledger(
    connection: sqlite3.Connection,
    folders: Iterable[Path],
    probe: Callable[[Path], dict] | None = None,
    progress: Callable[[str], None] = print,
    full: bool = False,
    pause: Callable[[], None] | None = None,
    check_modified: Callable[[str], bool] | None = None,
    report_progress: Callable[[Path, str, int, int | None], None] | None = None,
    full_folders: Iterable[Path] = (),
) -> dict:
    """フォルダー以下の台帳を差分更新し、件数の集計を返す。

    通常は記録したフォルダーの更新日時を比べ、変わったフォルダーの直下だけ読んでファイルの増減を反映する。
    check_modifiedが選んだ既存ファイルの上書きも反映する。初回とfull=Trueでは全件走査する。
    新しい・変わった動画だけffprobeで調べる。フォルダーを読めないエラーがあった場合は、
    消えたと誤判定しないよう、そのフォルダー以下の削除は行わない。
    書き込みは約COMMIT_INTERVAL秒ごとに確定し、そのたびにpause（他の書き込みが終わるまで待つ関数）を呼ぶ。
    """
    # 呼び出し時点のprobe_videoを使う（テストでの差し替えを効かせるため）。
    probe = probe or probe_video
    summary = {
        "files": 0, "added": 0, "changed": 0, "removed": 0, "probed": 0, "probe_errors": 0, "walk_errors": 0,
        "scanned_dirs": 0, "full_scans": 0, "errors": [],
    }
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    committer = _Committer(connection, pause)
    forced_full = set(full_folders)
    for folder in folders:
        folder = Path(folder)

        def report(stage: str, done: int, total: int | None) -> None:
            """現在の共有フォルダーと工程をまとめて通知する。"""
            if report_progress is not None:
                report_progress(folder, stage, done, total)

        report("prepare", 0, None)
        if full or folder in forced_full or str(folder) not in _known_dirs(connection, folder):
            summary["full_scans"] += 1
            to_probe = _full_update(connection, folder, summary, now, progress, committer, report,
                                    complete_only=folder in forced_full)
        else:
            to_probe = _dir_update(connection, folder, summary, now, progress, committer, check_modified, report)

        if to_probe:
            progress(f"台帳: 新しい・変わった動画 {len(to_probe)}本の情報を調べています…")
        with ThreadPoolExecutor(PROBE_WORKERS) as pool:
            results = pool.map(lambda item: (item, probe(item[0])), to_probe)
            checks = _track_sync(results, len(to_probe), "videos", report) if to_probe else results
            for count, ((path, size, mtime_ns), info) in enumerate(checks, 1):
                connection.execute(
                    "INSERT OR REPLACE INTO videos (path, size, mtime_ns, duration, fps, width, height, codec, error)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (str(path), size, mtime_ns, info.get("duration"), info.get("fps"), info.get("width"),
                     info.get("height"), info.get("codec"), info.get("error")),
                )
                summary["probed"] += 1
                if info.get("error"):
                    summary["probe_errors"] += 1
                    _record_sync_error(summary, path, info["error"])
                committer.tick()
                if count % 100 == 0:
                    progress(f"台帳: 動画の情報 {count}/{len(to_probe)}本")
        report("ledger", 0, None)
        committer.commit()
    return summary


def long_videos(connection: sqlite3.Connection, folder: Path, min_seconds: float) -> list[VideoInfo]:
    """台帳から、フォルダー以下で長さがmin_seconds以上の動画を取り出す（記録が最新のものだけ）。"""
    prefix = _prefix(folder)
    rows = connection.execute(
        "SELECT v.path, v.size, v.mtime_ns, v.duration FROM videos v"
        " JOIN files f ON f.path = v.path AND f.size = v.size AND f.mtime_ns = v.mtime_ns"
        f" WHERE {_under('v.path')} AND v.error IS NULL AND v.duration >= ? ORDER BY v.path",
        (prefix, prefix, min_seconds),
    )
    return [VideoInfo(Path(path), size, mtime_ns, duration) for path, size, mtime_ns, duration in rows]


def probe_errors(connection: sqlite3.Connection, folder: Path) -> list[tuple[Path, str]]:
    """台帳から、フォルダー以下で情報を取れなかった動画と理由を取り出す。"""
    prefix = _prefix(folder)
    rows = connection.execute(
        f"SELECT path, error FROM videos WHERE {_under('path')} AND error IS NOT NULL ORDER BY path",
        (prefix, prefix),
    )
    return [(Path(path), error) for path, error in rows]


def load_scenes(
    connection: sqlite3.Connection, video: VideoInfo, threshold: float
) -> list[tuple[float, float]] | None:
    """保存済みの場面検出結果を返す。ファイルが変わっていればNone。"""
    row = connection.execute(
        "SELECT scenes_json FROM scenes WHERE path = ? AND threshold = ? AND size = ? AND mtime_ns = ?",
        (str(video.path), threshold, video.size, video.mtime_ns),
    ).fetchone()
    return [tuple(scene) for scene in json.loads(row[0])] if row else None


def save_scenes(
    connection: sqlite3.Connection, video: VideoInfo, threshold: float, scenes: list[tuple[float, float]]
) -> None:
    """場面検出結果をしきい値ごとに保存する。"""
    connection.execute(
        "INSERT OR REPLACE INTO scenes (path, threshold, size, mtime_ns, scenes_json) VALUES (?, ?, ?, ?, ?)",
        (str(video.path), threshold, video.size, video.mtime_ns, json.dumps(scenes)),
    )
    connection.commit()


def record_split(connection: sqlite3.Connection, original: Path, segments: list[Path]) -> None:
    """分割後の状態を台帳へ反映する（元動画を消し、分割ファイルを追加する）。

    分割ファイルの動画情報は、次回の台帳更新で調べる。
    """
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for table in ("files", "videos", "scenes"):
        connection.execute(f"DELETE FROM {table} WHERE path = ?", (str(original),))
    for segment in segments:
        stat = os.lstat(segment)
        connection.execute(
            "INSERT OR REPLACE INTO files (path, size, mtime_ns, kind, scanned_at) VALUES (?, ?, ?, ?, ?)",
            (str(segment), stat.st_size, stat.st_mtime_ns, file_kind(segment), now),
        )
    connection.commit()
