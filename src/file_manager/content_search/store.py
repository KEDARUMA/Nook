"""Nookの登録状態DBと同じ場所に置くLanceDBのベクトル操作。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from .embedder import VECTOR_SIZE

# 定数: ファイルマネージャーのベクトルテーブルとメンテナンス単位。
COLLECTION_NAME = "explorer_multimodal"
DELETE_BATCH = 256
INDEX_MIN_ROWS = 50_000
OPTIMIZE_EVERY = 256


@dataclass
class Point:
    """登録する内容の単位、または検索で返すヒット。"""

    id: str
    vector: list[float] | None
    payload: dict
    score: float = 0.0


def _literal(value: str) -> str:
    """LanceDBの条件式で文字列を安全に引用する。"""
    return "'" + value.replace("'", "''") + "'"


def content_filter(content_ids: list[str] | None, exclude: tuple[str, ...] = ()) -> str | None:
    """内容IDの許可リストと除外をLanceDBの事前絞り込み条件にする。"""
    clauses = []
    if content_ids is not None:
        clauses.append("content_id IN (" + ",".join(map(_literal, content_ids)) + ")" if content_ids else "FALSE")
    if exclude:
        clauses.append("content_id NOT IN (" + ",".join(map(_literal, exclude)) + ")")
    return " AND ".join(clauses) or None


def _point(row: dict) -> Point:
    """保存行を検索や比較で使う共通形式に戻す。"""
    return Point(row["id"], row.get("vector"),
                 json.loads(row["payload"]) if "payload" in row else {"content_id": row["content_id"]},
                 max(-1.0, min(1.0, 1.0 - row["_distance"])) if "_distance" in row else 0.0)


class VectorStore:
    """登録中に別プロセスからも参照できる、LanceDBテーブルへの接続。"""

    def __init__(self, table) -> None:
        self.table = table
        self.pending_writes = 0

    def close(self) -> None:
        """テーブルの参照を解放する。"""
        self.table = None

    def query_points(self, collection_name, query, query_filter, limit, with_payload, score_threshold=None):
        """コサイン類似度順に検索し、必要ならしきい値で結果を落とす。"""
        search = (self.table.search(query).distance_type("cosine").limit(limit)
                  .nprobes(32).ef(max(800, limit)).select(["id", "content_id", "payload", "_distance"]))
        if query_filter:
            search = search.where(query_filter, prefilter=True)
        rows = search.to_list()
        if query_filter and len(rows) < limit:
            rows = search.bypass_vector_index().to_list()
        points = [_point(row) for row in rows]
        if score_threshold is not None:
            points = [point for point in points if point.score >= score_threshold]
        return SimpleNamespace(points=points)

    def scroll(self, collection_name, scroll_filter, limit, offset, with_payload, with_vectors):
        """比較処理に行を小分けで渡す。次の取得では同じスキャンを続ける。"""
        if offset is None:
            columns = ["id", "content_id"]
            if with_payload is True:
                columns.append("payload")
            if with_vectors:
                columns.append("vector")
            query = self.table.search().select(columns)
            if scroll_filter:
                query = query.where(scroll_filter)
            offset = iter(query.to_batches(batch_size=limit))
        batch = next(offset, None)
        return ([_point(row) for row in batch.to_pylist()], offset) if batch is not None else ([], None)


def open_client(state_path: Path) -> VectorStore:
    """登録状態のパスに対応するLanceDBを開く。"""
    import lancedb
    import pyarrow as pa

    schema = pa.schema([
        ("id", pa.string()), ("content_id", pa.string()), ("payload", pa.string()),
        ("vector", pa.list_(pa.float32(), VECTOR_SIZE)),
    ])
    db = lancedb.connect(state_path.with_suffix(".lancedb"), read_consistency_interval=timedelta(0))
    table = db.create_table(COLLECTION_NAME, schema=schema, exist_ok=True)
    if table.schema.field("vector").type != schema.field("vector").type:
        raise RuntimeError(f"LanceDBのベクトル次元が{VECTOR_SIZE}と一致しません")
    return VectorStore(table)


def upsert_points(client: VectorStore, points: list[Point]) -> None:
    """同じポイントを再試行しても重複しないよう、安定IDで登録する。"""
    rows = [{"id": point.id, "content_id": point.payload["content_id"],
             "payload": json.dumps(point.payload, ensure_ascii=False), "vector": point.vector} for point in points]
    client.table.merge_insert("id").when_matched_update_all().when_not_matched_insert_all().execute(rows)
    client.pending_writes += 1
    if client.pending_writes >= OPTIMIZE_EVERY:
        client.table.optimize()
        client.pending_writes = 0


def delete_contents(client: VectorStore, content_ids: list[str]) -> None:
    """台帳から参照されなくなった内容のLanceDB行を削除する。"""
    for start in range(0, len(content_ids), DELETE_BATCH):
        client.table.delete(content_filter(content_ids[start : start + DELETE_BATCH]))


def content_vectors(client: VectorStore, content_id: str, limit: int) -> list[Point]:
    """指定内容から保存済みのベクトルとヒット位置を読み出す。"""
    rows = client.table.search().where(content_filter([content_id])).limit(limit).to_list()
    return [_point(row) for row in rows]


def prepare_write(client: VectorStore) -> None:
    """最初の登録前にIDと絞り込み用の索引を作る。"""
    from lancedb.index import BTree

    table = client.table
    names = {index.name for index in table.list_indices()}
    if "id_idx" not in names:
        table.create_index("id", config=BTree(), name="id_idx")
    if "content_id_idx" not in names:
        table.create_index("content_id", config=BTree(), name="content_id_idx")


def maintain(client: VectorStore) -> None:
    """登録後にANN索引を作成し、以降は追加・削除を索引へ反映する。"""
    from lancedb.index import IvfHnswFlat

    table = client.table
    names = {index.name for index in table.list_indices()}
    count = table.count_rows()
    if count >= INDEX_MIN_ROWS and "vector_idx" not in names:
        table.create_index("vector", config=IvfHnswFlat(distance_type="cosine", num_partitions=max(16, count // 2000)), name="vector_idx")
    else:
        table.optimize()
