"""ファイルマネージャーRAG専用のQdrantコレクション（旧RAGとは別）の操作。"""

from __future__ import annotations

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Datatype,
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchAny,
    MatchValue,
    PayloadSchemaType,
    VectorParams,
    VectorParamsDiff,
)

from rag.config import QDRANT_URL, VECTOR_SIZE
from rag.env_file import load_env
from rag.qdrant_server import ensure_server

# 定数: 退避先の登録が既存のベクトルに影響しないよう、設定ごとに名前を指定できる。
COLLECTION_NAME = load_env().get("EXPLORER_RAG_COLLECTION") or "explorer_multimodal"
# 定数: 絞り込みに使うため索引を付けるペイロード項目。
INDEXED_PAYLOAD_FIELDS = ("content_id",)
# 定数: 一度に登録するポイント数。
UPSERT_BATCH = 128
# 定数: 一度に削除する内容IDの数。
DELETE_BATCH = 256


def open_client() -> QdrantClient:
    """専用WSLのQdrant Serverを（必要なら起動して）接続し、コレクションを用意する。"""
    ensure_server()
    client = QdrantClient(url=QDRANT_URL, timeout=60)
    try:
        ensure_collection(client)
        return client
    except Exception:
        client.close()
        raise


def ensure_collection(client: QdrantClient) -> None:
    """1024次元・float16・Cosineのコレクションを用意し、設定を検査する。"""
    if not client.collection_exists(COLLECTION_NAME):
        # ベクトルはメモリーに常駐させる（HDD上の仮想ディスクでは都度読み込みで検索がタイムアウトするため）。
        client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=VectorParams(
                size=VECTOR_SIZE, distance=Distance.COSINE, datatype=Datatype.FLOAT16, on_disk=False
            ),
        )
    vectors = client.get_collection(COLLECTION_NAME).config.params.vectors
    if (
        not isinstance(vectors, VectorParams)
        or vectors.size != VECTOR_SIZE
        or vectors.distance != Distance.COSINE
        or vectors.datatype != Datatype.FLOAT16
    ):
        raise RuntimeError("Qdrantのベクトル設定が1024次元・Cosine・float16と一致しません")
    if vectors.on_disk:
        # 既存のディスク置きコレクションはメモリー常駐へ切り替える。
        client.update_collection(collection_name=COLLECTION_NAME, vectors_config={"": VectorParamsDiff(on_disk=False)})
    schema = client.get_collection(COLLECTION_NAME).payload_schema or {}
    for name in INDEXED_PAYLOAD_FIELDS:
        if name not in schema:
            client.create_payload_index(
                collection_name=COLLECTION_NAME, field_name=name,
                field_schema=PayloadSchemaType.KEYWORD, wait=True,
            )


def upsert_points(client: QdrantClient, points: list) -> None:
    """ポイントをまとめて登録する。"""
    for offset in range(0, len(points), UPSERT_BATCH):
        client.upsert(
            collection_name=COLLECTION_NAME, points=points[offset : offset + UPSERT_BATCH], wait=True
        )


def delete_contents(client: QdrantClient, content_ids: list[str]) -> None:
    """内容IDのポイントを消す。"""
    for offset in range(0, len(content_ids), DELETE_BATCH):
        client.delete(
            collection_name=COLLECTION_NAME,
            points_selector=FilterSelector(
                filter=Filter(must=[FieldCondition(
                    key="content_id", match=MatchAny(any=content_ids[offset : offset + DELETE_BATCH])
                )])
            ),
            wait=True,
        )


def content_filter(content_ids: list[str] | None, exclude: str | None = None) -> Filter | None:
    """内容IDで絞る条件（Noneなら絞らない）と、除外する内容IDの条件を作る。"""
    must = [FieldCondition(key="content_id", match=MatchAny(any=content_ids))] if content_ids is not None else []
    must_not = [FieldCondition(key="content_id", match=MatchValue(value=exclude))] if exclude else []
    if not must and not must_not:
        return None
    return Filter(must=must or None, must_not=must_not or None)


def content_vectors(client: QdrantClient, content_id: str, limit: int) -> list:
    """内容IDの登録済みポイント（ベクトル・ペイロード付き）を最大limit件返す。"""
    points, _ = client.scroll(
        collection_name=COLLECTION_NAME,
        scroll_filter=Filter(must=[FieldCondition(key="content_id", match=MatchValue(value=content_id))]),
        limit=limit, with_vectors=True, with_payload=True,
    )
    return points
