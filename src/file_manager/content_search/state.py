"""ファイルマネージャーRAGの登録状態DB（台帳パス→内容ID）。標準ライブラリのみで動く。

LanceDBのポイントは内容ID（content_id）だけを持ち、パスはこのDBで引く。
そのため削除・移動・リネーム・コピーはこのDBの書き換えだけで済み、再ベクトル化しない。
参照されなくなった内容のポイントは、次の登録時にLanceDBから消す。
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Iterable

from file_manager.ledger import path_missing

# 定数: 登録状態DBの既定の保存先（旧RAGのindex_state.sqlite3とは別）。
STATE_SUFFIX = "_gemma2_256"
DEFAULT_STATE_PATH = Path(f"/home/nook/runtime/explorer_rag{STATE_SUFFIX}.sqlite3")
# 定数: 区切り文字の次の文字（「key＋区切り」で始まるパスの範囲検索の上限）。
_AFTER_SEP = chr(ord(os.sep) + 1)
# 定数: 状態DBのテーブル定義。
SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY,
    content_id TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS files_content ON files (content_id);
CREATE TABLE IF NOT EXISTS contents (
    content_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT NOT NULL DEFAULT '',
    point_count INTEGER NOT NULL DEFAULT 0,
    indexed_at TEXT NOT NULL
);
"""
# 定数: 書き込み待ちの上限（ミリ秒）。登録中の書き込みと操作の追従がぶつかっても失敗させない。
BUSY_TIMEOUT_MS = 30_000
# 定数: 旧ベクトルの登録済みフラグを再利用しないための版。
STATE_VERSION = 3


def current_state_path(path: Path) -> Path:
    """旧モデルや768次元の登録状態を、256次元の登録と分ける。"""
    if path.stem.endswith(STATE_SUFFIX):
        return path
    if path.is_file():
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            if connection.execute("PRAGMA user_version").fetchone()[0] == STATE_VERSION:
                return path
    elif not path.stem.endswith("_gemma2") and not path.with_suffix(".lancedb").exists():
        return path
    return path.with_name(f"{path.stem.removesuffix('_gemma2')}{STATE_SUFFIX}{path.suffix}")


def connect(state_path: Path = DEFAULT_STATE_PATH) -> sqlite3.Connection:
    """状態DBを開き、テーブルがなければ作る。"""
    state_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(state_path), timeout=BUSY_TIMEOUT_MS / 1000)
    connection.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.executescript(SCHEMA)
    if connection.execute("PRAGMA user_version").fetchone()[0] == 0:
        connection.execute(f"PRAGMA user_version={STATE_VERSION}")
    return connection


def under_condition(column: str = "path") -> str:
    """指定パス自身とその配下に絞るSQL条件（主キーの範囲検索になる）。"""
    return f"({column} = ? OR ({column} >= ? AND {column} < ?))"


def under_params(key: str) -> tuple[str, str, str]:
    """under_conditionへ渡す値を作る。"""
    return key, key + os.sep, key + _AFTER_SEP


def delete_under(connection: sqlite3.Connection, key: str) -> None:
    """指定パス自身とその配下の登録を外す（内容のポイントは次の登録時に掃除する）。"""
    connection.execute(f"DELETE FROM files WHERE {under_condition()}", under_params(key))


def rename_prefix(connection: sqlite3.Connection, old_key: str, new_key: str) -> None:
    """パスの先頭部分を置き換える（移動・リネーム）。"""
    delete_under(connection, new_key)
    connection.execute(
        f"UPDATE files SET path = ? || substr(path, ?) WHERE {under_condition()}",
        (new_key, len(old_key) + 1, *under_params(old_key)),
    )


def copy_prefix(
    connection: sqlite3.Connection, source_key: str, target_key: str, ledger: sqlite3.Connection
) -> None:
    """コピー元の登録を複製先のパスで複製する。大きさ・日時は台帳に入った複製先の値を使う。

    同じ内容なのでベクトルは共有する。台帳にない（複製できなかった）ファイルは登録しない。
    """
    rows = connection.execute(
        f"SELECT path, content_id FROM files WHERE {under_condition()}", under_params(source_key)
    ).fetchall()
    for path, content_id in rows:
        key = target_key + path[len(source_key):]
        stat = ledger.execute("SELECT size, mtime_ns FROM files WHERE path = ?", (key,)).fetchone()
        if stat is None:
            continue
        connection.execute(
            "INSERT OR REPLACE INTO files (path, content_id, size, mtime_ns) VALUES (?, ?, ?, ?)",
            (key, content_id, *stat),
        )


def sync_removed(connection: sqlite3.Connection, key: str, real_path: Path) -> None:
    """指定パス配下のうち、実ファイルが既にない登録を外す（途中で失敗した削除・移動の後始末）。"""
    rows = connection.execute(
        f"SELECT path FROM files WHERE {under_condition()}", under_params(key)
    ).fetchall()
    for (path,) in rows:
        if path_missing(str(real_path) + path[len(key):]):
            connection.execute("DELETE FROM files WHERE path = ?", (path,))


def content_ids_under(connection: sqlite3.Connection, keys: Iterable[str]) -> set[str]:
    """指定パス群の配下に登録された内容IDの集合を返す。"""
    found: set[str] = set()
    for key in keys:
        rows = connection.execute(
            f"SELECT DISTINCT content_id FROM files WHERE {under_condition()}", under_params(key)
        )
        found.update(row[0] for row in rows)
    return found


def paths_for_contents(
    connection: sqlite3.Connection, content_ids: Iterable[str], keys: Iterable[str]
) -> dict[str, list[tuple[str, int, int]]]:
    """内容IDごとに、範囲内の登録パスと登録時のサイズ・更新日時を返す。"""
    keys = list(keys)
    result: dict[str, list[str]] = {}
    for content_id in content_ids:
        rows = connection.execute("SELECT path, size, mtime_ns FROM files WHERE content_id = ?", (content_id,))
        paths = [
            (path, size, mtime_ns) for path, size, mtime_ns in rows
            if any(path == key or path.startswith(key + os.sep) for key in keys)
        ]
        if paths:
            result[content_id] = paths
    return result


def orphan_contents(connection: sqlite3.Connection) -> list[str]:
    """どのパスからも参照されない内容IDを返す。"""
    rows = connection.execute(
        "SELECT content_id FROM contents WHERE content_id NOT IN (SELECT content_id FROM files)"
    )
    return [row[0] for row in rows]
