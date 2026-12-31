"""ファイルマネージャーRAGの内容検索（テキスト・類似）。結果はファイル単位にまとめる。"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from . import state as rag_state
from .indexer import SCENE_CONTENT_PREFIX, ExtractPages, build_points, content_id_of, file_kind

# 定数: 返すファイル数の上限。
MAX_CONTENT_RESULTS = 200
# 定数: 1つの検索ベクトルで取るポイント数（同じファイルのフレーム・ページが並ぶため多めに取る）。
QUERY_POINTS = 400
# 定数: 1回で扱う内容IDの上限。広い範囲は分割する。
SCOPE_FILTER_LIMIT = 5000
# 定数: 類似検索で使うベクトルの最大数（動画のフレーム・書庫のページから等間隔に選ぶ）。
MAX_QUERY_VECTORS = 24
# 定数: 登録済みベクトルを読み出す上限。
MAX_STORED_VECTORS = 2000
# 定数: 結果に残すペイロード項目（ヒット位置の表示と、その位置から開くため）。
HIT_FIELDS = ("type", "time", "scene_start", "scene_end", "page", "page_count", "member", "chunk_index", "chapter", "text")


def _ignore_progress(stage: str, done: int, total: int) -> None:
    """進捗を表示しない呼び出しでは通知を受け流す。"""


def _spread(items: list, count: int) -> list:
    """先頭を含めて等間隔にcount件選ぶ。"""
    if len(items) <= count:
        return items
    step = (len(items) - 1) / (count - 1)
    return [items[round(index * step)] for index in range(count)]


def _search_vectors(
    vectors: list, scope_keys: list[str], state_path: Path, exclude: str | None = None,
    *, threshold: float | None = None, allow_path: Callable[[str], bool] | None = None,
    report_progress: Callable[[str, int, int], None] = _ignore_progress,
) -> list[dict]:
    """ベクトル群で検索し、範囲内のファイルごとに最高スコアのヒットを返す（スコア順）。"""
    report_progress("scope", 0, 0)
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
        # 旧方式の登録が残る間も、見本自身と同じ内容は検索結果から外す。
        excluded_ids = (exclude, exclude.removeprefix(SCENE_CONTENT_PREFIX)) if exclude else ()
        scope_contents.difference_update(excluded_ids)
        if not scope_contents:
            return []
        if len(scope_contents) <= SCOPE_FILTER_LIMIT:
            scopes = [sorted(scope_contents)]
        elif threshold is None:
            scopes = [None]
        else:
            ids = sorted(scope_contents)
            scopes = [ids[i:i + SCOPE_FILTER_LIMIT] for i in range(0, len(ids), SCOPE_FILTER_LIMIT)]
        filters = [store.content_filter(scope, excluded_ids) for scope in scopes]
        options = {} if threshold is None else {"score_threshold": threshold}
        best: dict[str, tuple[float, dict]] = {}
        client = store.open_client(state_path)
        try:
            done = 0
            total = len(vectors) * len(filters)
            report_progress("compare", done, total)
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
                    done += 1
                    report_progress("compare", done, total)
        finally:
            client.close()
        report_progress("finish", 0, 0)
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


def search_text(
    query: str, scope_keys: list[str], state_path: Path,
    *, report_progress: Callable[[str, int, int], None] = _ignore_progress,
    allow_path: Callable[[str], bool] | None = None,
) -> list[dict]:
    """文章で内容を検索する。"""
    report_progress("model", 0, 0)
    from .embedder import get_embedder

    embedder = get_embedder()
    report_progress("embedding", 0, 0)
    vectors = list(embedder.embed_queries([query]))
    return _search_vectors(vectors, scope_keys, state_path, report_progress=report_progress, allow_path=allow_path)


def search_similar(
    real_path: Path, scope_keys: list[str], state_path: Path, extract_pages: ExtractPages,
    *, report_progress: Callable[[str, int, int], None] = _ignore_progress,
    allow_path: Callable[[str], bool] | None = None,
) -> list[dict]:
    """ファイルに似た内容を検索する。登録済みなら登録済みのベクトル、未登録ならその場で計算したベクトルを使う。"""
    report_progress("vectors", 0, 0)
    from . import store

    if file_kind(real_path.name) is None:
        raise ValueError("類似検索できない種類のファイルです")
    content_id = content_id_of(real_path)
    with closing(store.open_client(state_path)) as client:
        vectors = _reference_vectors(client, real_path, content_id, extract_pages, report_progress=report_progress)
    return _search_vectors(vectors, scope_keys, state_path, exclude=content_id, report_progress=report_progress,
                           allow_path=allow_path)


def _reference_vectors(
    client, path: Path, content_id: str, extract_pages: ExtractPages,
    *, report_progress: Callable[[str, int, int], None] = _ignore_progress,
) -> list:
    """見本の登録済みベクトルを優先し、なければ一時的に計算する。"""
    if file_kind(path.name) is None:
        raise ValueError("類似検索できない種類のファイルです")
    return registered_reference_vectors(client, content_id) or build_reference_vectors(
        path, content_id, extract_pages, report_progress=report_progress,
    )


def build_reference_vectors(
    path: Path, content_id: str, extract_pages: ExtractPages,
    *, report_progress: Callable[[str, int, int], None] = _ignore_progress,
) -> list:
    """見本から検索に使うベクトルを作成する。"""
    report_progress("model", 0, 0)
    from .embedder import get_embedder

    kind = file_kind(path.name)
    if kind is None:
        raise ValueError("類似検索できない種類のファイルです")
    embedder = get_embedder()
    report_progress("embedding", 0, 0)
    built = build_points(path, kind, content_id, embedder, extract_pages)
    return [point.vector for point in _spread(built, MAX_QUERY_VECTORS)]


def registered_reference_vectors(client, content_id: str) -> list:
    """登録済みの見本ベクトルを既存の検索と同じ順序・上限で取る。"""
    from . import store

    points = store.content_vectors(client, content_id, MAX_STORED_VECTORS)
    # IDの順は時刻・ページの順ではないので、時刻・ページで並べてから等間隔に選ぶ。
    points.sort(key=lambda point: ((point.payload or {}).get("time", 0), (point.payload or {}).get("page", 0)))
    return [point.vector for point in _spread(points, MAX_QUERY_VECTORS)]


def search_references(
    references: list[Path], scope_keys: list[str], state_path: Path, extract_pages: ExtractPages,
    *, threshold: float, allow_path: Callable[[str], bool],
) -> list[dict]:
    """全見本の中で最も高い類似度を使って、しきい値以上のファイルを返す。"""
    from . import store

    vectors = []
    seen = set()
    with closing(store.open_client(state_path)) as client:
        for path in references:
            content_id = content_id_of(path)
            if content_id not in seen:
                seen.add(content_id)
                vectors.extend(_reference_vectors(client, path, content_id, extract_pages))
    if not vectors:
        raise ValueError("見本から検索に使える内容を取り出せません")
    return _search_vectors(vectors, scope_keys, state_path, threshold=threshold, allow_path=allow_path)


def search_event_videos(
    reference_vectors: list, scope_keys: list[str], state_path: Path,
    *, threshold: float, allow_path: Callable[[str], bool], progress: Callable[[int, int], None],
) -> list[dict]:
    """登録済み動画の全ベクトルを照合し、表示用の件数上限なしで該当パスを返す。"""
    from rag.duplicates import normalize_vectors
    from . import store

    candidates: dict[str, dict[str, dict]] = {}
    counts = {}
    with closing(rag_state.connect(state_path)) as connection:
        for scope in scope_keys:
            rows = connection.execute(
                "SELECT f.content_id, f.path, f.size, f.mtime_ns, c.point_count "
                "FROM files AS f JOIN contents AS c USING(content_id) WHERE c.kind = 'video' "
                "AND c.status = 'ok' AND c.point_count > 0 AND "
                + rag_state.under_condition("f.path"), rag_state.under_params(scope),
            )
            for content_id, path, size, mtime, count in rows:
                if allow_path(path):
                    candidates.setdefault(content_id, {})[path] = {"path": path, "size": size, "mtime_ns": mtime}
                    counts[content_id] = count
    total = sum(counts.values())
    progress(0, total)
    if not candidates:
        return []

    matched = set()
    received = dict.fromkeys(counts, 0)
    done = 0
    ids = list(counts)
    if not reference_vectors:
        raise ValueError("事前に見本のエンベディングを行ってください")
    query = normalize_vectors(reference_vectors)
    with closing(store.open_client(state_path)) as client:
        for start in range(0, len(ids), SCOPE_FILTER_LIMIT):
            batch = ids[start:start + SCOPE_FILTER_LIMIT]
            query_filter = store.content_filter(batch)
            offset = None
            while True:
                points, offset = client.scroll(
                    collection_name=store.COLLECTION_NAME, scroll_filter=query_filter, limit=512,
                    offset=offset, with_payload=["content_id"], with_vectors=True,
                )
                if points:
                    scores = (normalize_vectors([point.vector for point in points]) @ query.T).max(axis=1)
                    for point, score in zip(points, scores):
                        content_id = point.payload["content_id"]
                        received[content_id] += 1
                        if float(score) >= threshold:
                            matched.add(content_id)
                done += len(points)
                progress(done, total)
                if offset is None:
                    break
    if received != counts:
        raise RuntimeError("登録済みベクトルの件数が一致しません。同期してから実行してください")
    return sorted((row for content_id in matched for row in candidates[content_id].values()), key=lambda row: row["path"])
