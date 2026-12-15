"""ファイルマネージャーRAGの内容検索（テキスト・類似）。結果はファイル単位にまとめる。"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from . import state as rag_state
from .indexer import ExtractPages, build_points, content_id_of, file_kind

# 定数: 返すファイル数の上限。
MAX_CONTENT_RESULTS = 200
# 定数: 1つの検索ベクトルで取るポイント数（同じファイルのフレーム・ページが並ぶため多めに取る）。
QUERY_POINTS = 400
# 定数: Qdrant側で内容IDに絞る上限（超えたら絞らずに取り、後で範囲外を除く）。
SCOPE_FILTER_LIMIT = 5000
# 定数: 類似検索で使うベクトルの最大数（動画のフレーム・書庫のページから等間隔に選ぶ）。
MAX_QUERY_VECTORS = 24
# 定数: 登録済みベクトルを読み出す上限。
MAX_STORED_VECTORS = 2000
# 定数: 結果に残すペイロード項目（ヒット位置の表示と、その位置から開くため）。
HIT_FIELDS = ("type", "time", "scene_start", "scene_end", "page", "page_count", "member", "chunk_index", "text")


def _spread(items: list, count: int) -> list:
    """先頭を含めて等間隔にcount件選ぶ。"""
    if len(items) <= count:
        return items
    step = (len(items) - 1) / (count - 1)
    return [items[round(index * step)] for index in range(count)]


def _search_vectors(
    vectors: list, scope_keys: list[str], state_path: Path, exclude: str | None = None,
    *, threshold: float | None = None, allow_path: Callable[[str], bool] | None = None,
) -> list[dict]:
    """ベクトル群で検索し、範囲内のファイルごとに最高スコアのヒットを返す（スコア順）。"""
    from . import store

    connection = rag_state.connect(state_path)
    try:
        allowed = None
        if allow_path is not None:
            allowed = {}
            for scope in scope_keys:
                rows = connection.execute(
                    f"SELECT content_id, path, size, mtime_ns FROM files WHERE {rag_state.under_condition()}",
                    rag_state.under_params(scope),
                )
                for content_id, path, size, mtime_ns in rows:
                    if allow_path(path):
                        allowed.setdefault(content_id, {})[path] = (path, size, mtime_ns)
        scope_contents = set(allowed) if allowed is not None else rag_state.content_ids_under(connection, scope_keys)
        scope_contents.discard(exclude or "")
        if not scope_contents:
            return []
        if len(scope_contents) <= SCOPE_FILTER_LIMIT:
            scopes = [sorted(scope_contents)]
        elif threshold is None:
            scopes = [None]
        else:
            ids = sorted(scope_contents)
            scopes = [ids[i:i + SCOPE_FILTER_LIMIT] for i in range(0, len(ids), SCOPE_FILTER_LIMIT)]
        filters = [store.content_filter(scope, exclude) for scope in scopes]
        options = {} if threshold is None else {"score_threshold": threshold}
        best: dict[str, tuple[float, dict]] = {}
        client = store.open_client()
        try:
            for vector in vectors:
                values = vector.tolist() if hasattr(vector, "tolist") else list(vector)
                for query_filter in filters:
                    response = client.query_points(
                        collection_name=store.COLLECTION_NAME, query=values,
                        query_filter=query_filter, limit=QUERY_POINTS, with_payload=True, **options,
                    )
                    for point in response.points:
                        payload = point.payload or {}
                        content_id = payload.get("content_id")
                        if content_id not in scope_contents or (threshold is not None and point.score < threshold):
                            continue
                        current = best.get(content_id)
                        if current is None or point.score > current[0]:
                            best[content_id] = (point.score, payload)
        finally:
            client.close()
        ranked = sorted(best.items(), key=lambda item: item[1][0], reverse=True)
        paths = ({content_id: allowed[content_id].values() for content_id, _ in ranked} if allowed is not None else
                 rag_state.paths_for_contents(connection, [content_id for content_id, _ in ranked], scope_keys))
    finally:
        connection.close()
    results = []
    for content_id, (score, payload) in ranked:
        hit = {name: payload[name] for name in HIT_FIELDS if name in payload}
        for path, size, mtime_ns in paths.get(content_id, []):
            results.append({
                "path": path, "size": size, "mtime_ns": mtime_ns, "score": round(float(score), 4), "hit": hit,
            })
            if len(results) >= MAX_CONTENT_RESULTS:
                return results
    return results


def search_text(query: str, scope_keys: list[str], state_path: Path) -> list[dict]:
    """文章で内容を検索する。"""
    from .embedder import get_embedder

    vectors = list(get_embedder().embed_texts([query]))
    return _search_vectors(vectors, scope_keys, state_path)


def search_similar(
    real_path: Path, scope_keys: list[str], state_path: Path, extract_pages: ExtractPages
) -> list[dict]:
    """ファイルに似た内容を検索する。登録済みなら登録済みのベクトル、未登録ならその場で計算したベクトルを使う。"""
    from . import store

    if file_kind(real_path.name) is None:
        raise ValueError("類似検索できない種類のファイルです")
    content_id = content_id_of(real_path)
    with closing(store.open_client()) as client:
        vectors = _reference_vectors(client, real_path, content_id, extract_pages)
    return _search_vectors(vectors, scope_keys, state_path, exclude=content_id)


def _reference_vectors(client, path: Path, content_id: str, extract_pages: ExtractPages) -> list:
    """見本の登録済みベクトルを優先し、なければ一時的に計算する。"""
    from . import store
    from .embedder import get_embedder

    kind = file_kind(path.name)
    if kind is None:
        raise ValueError("類似検索できない種類のファイルです")
    points = store.content_vectors(client, content_id, MAX_STORED_VECTORS)
    if points:
        # IDの順は時刻・ページの順ではないので、時刻・ページで並べてから等間隔に選ぶ。
        points.sort(key=lambda point: ((point.payload or {}).get("time", 0), (point.payload or {}).get("page", 0)))
        return [point.vector for point in _spread(points, MAX_QUERY_VECTORS)]
    built = build_points(path, kind, content_id, get_embedder(), extract_pages)
    return [point.vector for point in _spread(built, MAX_QUERY_VECTORS)]


def search_references(
    references: list[Path], scope_keys: list[str], state_path: Path, extract_pages: ExtractPages,
    *, threshold: float, allow_path: Callable[[str], bool],
) -> list[dict]:
    """全見本の中で最も高い類似度を使って、しきい値以上のファイルを返す。"""
    from . import store

    vectors = []
    seen = set()
    with closing(store.open_client()) as client:
        for path in references:
            content_id = content_id_of(path)
            if content_id not in seen:
                seen.add(content_id)
                vectors.extend(_reference_vectors(client, path, content_id, extract_pages))
    if not vectors:
        raise ValueError("見本から検索に使える内容を取り出せません")
    return _search_vectors(vectors, scope_keys, state_path, threshold=threshold, allow_path=allow_path)
