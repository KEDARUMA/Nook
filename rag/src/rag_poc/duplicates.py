"""登録済みファイルを類似度でグループ分けし、選択ファイルを削除する処理。"""

import sqlite3
from collections import OrderedDict
from pathlib import Path
from typing import Callable, Iterable, Sequence

# 定数: 似たファイルとみなす類似度の下限。
DUPLICATE_SIMILARITY_THRESHOLD = 0.95
# 定数: 候補探しで、1点あたりに調べる近傍の数。
NEIGHBOR_LIMIT = 16
# 定数: 候補探しで「相手に近い点」とみなす類似度の下限。
CANDIDATE_SCORE_FLOOR = 0.90
# 定数: 全ポイントを読み込む1回あたりの件数。
SCAN_BATCH_SIZE = 256
# 定数: 一致度の計算でベクトルを保持しておくファイル数。
VECTOR_CACHE_FILES = 256
# 定数: 類似度行列を一度に計算する行・列の上限。
SIMILARITY_BLOCK_SIZE = 512
# 定数: Qdrantのポイント種別から画面表示用の種別への対応。
POINT_TYPE_NAMES = {
    "text": "text",
    "image": "image",
    "video_frame": "video",
    "pdf_page": "pdf",
}
# 定数: 代表ポイントの表示用に引き継ぐペイロード項目。
RECORD_FIELDS = ("page", "page_count", "time", "width", "height", "chunk_index")
# 定数: 代表ポイントに引き継がないZIP内メンバー固有の項目。
ZIP_MEMBER_FIELDS = (
    "archive_member", "page", "page_count", "time", "scene_start", "scene_end",
    "width", "height", "chunk_index", "text",
)

# 型: 進捗通知の呼び出し先。
ProgressCallback = Callable[[dict], None]


def _notify(progress: ProgressCallback | None, **details: object) -> None:
    """進捗を呼び出し元へ通知する。"""
    if progress is not None:
        progress(details)


def _file_type(payload: dict) -> str | None:
    """ポイントのペイロードからファイル単位の種別を返す。書庫（ZIP・RAR）は丸ごと1件。"""
    if payload.get("archive_member"):
        return "zip"
    return POINT_TYPE_NAMES.get(payload.get("type"))


def _representative_key(payload: dict) -> tuple:
    """代表ポイントを選ぶ順序（先頭ページ・先頭時刻・先頭チャンク）を返す。"""
    return (
        payload.get("page") or 0,
        payload.get("time") or 0.0,
        payload.get("chunk_index") or 0,
    )


def _display_record(entry: dict, score: float) -> dict:
    """グループ内の1ファイルを検索結果と同じ形式へ変換する。"""
    payload = entry["payload"]
    record = {
        "name": entry["path"].replace("\\", "/").rsplit("/", 1)[-1],
        "path": entry["path"],
        "type": entry["type"],
        "score": score,
        "file_hash": entry["file_hash"],
        "identical_color": None,
        "duplicate_group": True,
        "archive_member": None,
        "start": payload.get("scene_start"),
        "end": payload.get("scene_end"),
        "payload": dict(payload),
    }
    for key in RECORD_FIELDS:
        record[key] = payload.get(key) if entry["type"] != "zip" else None
    return record


def complete_link_clusters(
    count: int,
    edges: dict[tuple[int, int], float],
    hashes: Sequence[str] = (),
    *, check_cancelled: Callable[[], None] | None = None,
) -> list[list[int]]:
    """どの2件も辺（類似度がしきい値以上）で結ばれる場合だけクラスターを結合する。"""
    cluster_of = list(range(count))
    clusters: dict[int, list[int]] = {index: [index] for index in range(count)}

    def merge(left_id: int, right_id: int) -> None:
        """2つのクラスターを小さいIDの方へまとめる。"""
        keep, drop = min(left_id, right_id), max(left_id, right_id)
        for member in clusters[drop]:
            cluster_of[member] = keep
        clusters[keep].extend(clusters.pop(drop))

    # 内容が完全に同じファイルは、類似度に関係なく先にまとめる。
    first_by_hash: dict[str, int] = {}
    for index, file_hash in enumerate(hashes):
        if not file_hash:
            continue
        if file_hash in first_by_hash:
            left_id, right_id = cluster_of[first_by_hash[file_hash]], cluster_of[index]
            if left_id != right_id:
                merge(left_id, right_id)
        else:
            first_by_hash[file_hash] = index

    # 似ている組から順に、全ペアが条件を満たす場合だけ結合する（連鎖させない）。
    for (left, right), _score in sorted(edges.items(), key=lambda item: -item[1]):
        if check_cancelled is not None:
            check_cancelled()
        left_id, right_id = cluster_of[left], cluster_of[right]
        if left_id == right_id:
            continue
        if all(
            (min(a, b), max(a, b)) in edges
            for a in clusters[left_id]
            for b in clusters[right_id]
        ):
            merge(left_id, right_id)
    return list(clusters.values())


def _build_request(vector: Sequence[float]):
    """近傍検索1件分のQdrant検索リクエストを作る。"""
    from qdrant_client.models import QueryRequest

    return QueryRequest(
        query=list(vector),
        limit=NEIGHBOR_LIMIT + 1,
        score_threshold=CANDIDATE_SCORE_FLOOR,
        with_payload=["source_id", "type", "archive_member"],
    )


def _scan_neighbors(
    client,
    collection_name: str,
    progress: ProgressCallback | None = None,
    build_request: Callable[[Sequence[float]], object] = _build_request,
) -> tuple[dict[str, dict], dict[tuple[str, str], int]]:
    """全ポイントを読みながら近傍検索し、ファイル情報と「相手ファイルに近い点の数」を集める。

    ベクトル本体は保持せず、ファイルごとの点数・代表情報と、
    (自ファイル, 相手ファイル) ごとの「類似度が下限以上の近傍に相手が入った点の数」だけを持つ。
    """
    total = client.count(collection_name=collection_name, exact=True).count
    _notify(progress, phase="load", processed=0, total=total, current_file="")
    files: dict[str, dict] = {}
    hits: dict[tuple[str, str], int] = {}
    processed = 0
    offset = None
    while True:
        records, offset = client.scroll(
            collection_name=collection_name,
            limit=SCAN_BATCH_SIZE,
            offset=offset,
            with_payload=True,
            with_vectors=True,
        )
        batch = []
        for record in records:
            payload = record.payload or {}
            source_id = payload.get("source_id")
            file_type = _file_type(payload)
            if not source_id or not payload.get("file") or file_type is None or record.vector is None:
                continue
            entry = files.get(source_id)
            if entry is None:
                files[source_id] = {
                    "source_id": source_id,
                    "path": payload["file"],
                    "type": file_type,
                    "file_hash": payload.get("file_hash", ""),
                    "count": 1,
                    "payload": dict(payload),
                }
            else:
                entry["count"] += 1
                if file_type != "zip" and _representative_key(payload) < _representative_key(entry["payload"]):
                    entry["payload"] = dict(payload)
            batch.append((source_id, file_type, record.vector))
        if batch:
            responses = client.query_batch_points(
                collection_name=collection_name,
                requests=[build_request(vector) for _, _, vector in batch],
            )
            for (source_id, file_type, _vector), response in zip(batch, responses, strict=True):
                # 1点につき、近傍に入った相手ファイルを1回だけ数える。
                neighbors = set()
                for point in response.points:
                    neighbor_payload = point.payload or {}
                    neighbor_id = neighbor_payload.get("source_id")
                    if (
                        neighbor_id
                        and neighbor_id != source_id
                        and _file_type(neighbor_payload) == file_type
                    ):
                        neighbors.add(neighbor_id)
                for neighbor_id in neighbors:
                    hits[(source_id, neighbor_id)] = hits.get((source_id, neighbor_id), 0) + 1
        processed += len(records)
        _notify(
            progress,
            phase="load",
            processed=min(processed, total),
            total=total,
            current_file=Path(str((records[-1].payload or {}).get("file", ""))).name if records else "",
        )
        if offset is None:
            break
    for entry in files.values():
        if entry["type"] == "zip":
            for key in ZIP_MEMBER_FIELDS:
                entry["payload"].pop(key, None)
    return files, hits


def _candidate_pairs(
    files: dict[str, dict], hits: dict[tuple[str, str], int], threshold: float
) -> list[tuple[str, str]]:
    """一致度がしきい値に届きうる組（双方向とも近い点の割合が十分）だけを返す。

    一致度T以上なら、類似度が下限s未満の点の割合は (1-T)/(1-s) 以下になるため、
    近傍に相手が入った点の割合は (T-s)/(1-s) 以上が必要になる。
    """
    required = (threshold - CANDIDATE_SCORE_FLOOR) / (1.0 - CANDIDATE_SCORE_FLOOR)
    pairs = set()
    for (left, right), count in hits.items():
        if left >= right or left not in files or right not in files:
            continue
        reverse = hits.get((right, left), 0)
        if (
            count / files[left]["count"] >= required
            and reverse / files[right]["count"] >= required
        ):
            pairs.add((left, right))
    return sorted(pairs)


def _load_vectors(client, collection_name: str, source_id: str) -> list:
    """1ファイル分のベクトルをQdrantから読み込む。"""
    from qdrant_client.models import FieldCondition, Filter, MatchValue

    vectors = []
    offset = None
    while True:
        records, offset = client.scroll(
            collection_name=collection_name,
            scroll_filter=Filter(
                must=[FieldCondition(key="source_id", match=MatchValue(value=source_id))]
            ),
            limit=1024,
            offset=offset,
            with_payload=False,
            with_vectors=True,
        )
        vectors.extend(record.vector for record in records if record.vector is not None)
        if offset is None:
            return vectors


def normalize_vectors(vectors: Sequence):
    """コサイン類似度の計算に使えるよう各ベクトルを長さ1にする。"""
    import numpy as np

    matrix = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.where(norms == 0, 1, norms)


def normalized_pair_score(left, right, *, check_cancelled: Callable[[], None] | None = None) -> float:
    """各点の最高類似度の平均を両方向で求め、低い方をファイルの一致度にする。"""
    import numpy as np

    left_max = np.full(len(left), -np.inf, dtype=np.float32)
    right_max = np.full(len(right), -np.inf, dtype=np.float32)
    for row in range(0, len(left), SIMILARITY_BLOCK_SIZE):
        rows = slice(row, row + SIMILARITY_BLOCK_SIZE)
        for col in range(0, len(right), SIMILARITY_BLOCK_SIZE):
            if check_cancelled is not None:
                check_cancelled()
            cols = slice(col, col + SIMILARITY_BLOCK_SIZE)
            products = left[rows] @ right[cols].T
            np.maximum(left_max[rows], products.max(axis=1), out=left_max[rows])
            np.maximum(right_max[cols], products.max(axis=0), out=right_max[cols])
    return float(min(left_max.mean(), right_max.mean()))


def _numpy_pair_score(left: Sequence, right: Sequence) -> float:
    """2ファイルのベクトルを正規化して一致度を返す。"""
    return normalized_pair_score(normalize_vectors(left), normalize_vectors(right))


def group_duplicates(
    client,
    collection_name: str,
    threshold: float = DUPLICATE_SIMILARITY_THRESHOLD,
    progress: ProgressCallback | None = None,
    build_request: Callable[[Sequence[float]], object] = _build_request,
    load_vectors: Callable[[object, str, str], list] = _load_vectors,
    pair_score: Callable[[Sequence, Sequence], float] = _numpy_pair_score,
) -> tuple[list[dict], int]:
    """近傍検索で候補を絞り、候補の組だけ一致度を計算してグループを返す。

    戻り値は（グループ一覧, 対象ファイル数）。
    """
    files, hits = _scan_neighbors(client, collection_name, progress, build_request)
    pairs = _candidate_pairs(files, hits, threshold)
    # 内容が完全に同じファイル（同じハッシュ・同じ種類）は類似度の計算なしで候補にする。
    by_hash: dict[tuple[str, str], list[str]] = {}
    for source_id, entry in files.items():
        if entry["file_hash"]:
            by_hash.setdefault((entry["type"], entry["file_hash"]), []).append(source_id)
    identical = {
        (min(left, right), max(left, right))
        for members in by_hash.values()
        for index, left in enumerate(members)
        for right in members[index + 1 :]
    }

    involved = sorted({source_id for pair in [*pairs, *identical] for source_id in pair})
    # 削除・移動済みで実体の無い登録は、操作できないため対象外にする。
    involved = [source_id for source_id in involved if Path(files[source_id]["path"]).is_file()]
    position = {source_id: index for index, source_id in enumerate(involved)}

    edges: dict[tuple[int, int], float] = {}
    for left, right in identical:
        if left in position and right in position:
            edges[tuple(sorted((position[left], position[right])))] = 1.0
    compare_pairs = [
        pair for pair in pairs
        if pair[0] in position and pair[1] in position
        and tuple(sorted((position[pair[0]], position[pair[1]]))) not in edges
    ]
    _notify(progress, phase="compare", processed=0, total=len(compare_pairs), current_file="")
    # 同じファイルを続けて使う順に並べ、読み込んだベクトルを使い回す。
    cache: OrderedDict[str, list] = OrderedDict()

    def vectors_of(source_id: str) -> list:
        """ベクトルをキャッシュから返し、無ければQdrantから読み込む。"""
        if source_id in cache:
            cache.move_to_end(source_id)
            return cache[source_id]
        vectors = load_vectors(client, collection_name, source_id)
        cache[source_id] = vectors
        if len(cache) > VECTOR_CACHE_FILES:
            cache.popitem(last=False)
        return vectors

    for number, (left, right) in enumerate(compare_pairs, start=1):
        score = pair_score(vectors_of(left), vectors_of(right))
        if score >= threshold:
            edges[tuple(sorted((position[left], position[right])))] = min(score, 1.0)
        _notify(
            progress,
            phase="compare",
            processed=number,
            total=len(compare_pairs),
            current_file=Path(files[left]["path"]).name,
        )

    entries = [files[source_id] for source_id in involved]
    return _groups_from_edges(entries, edges), len(files)


def _groups_from_edges(entries: Sequence[dict], edges: dict[tuple[int, int], float]) -> list[dict]:
    """辺から連鎖しないグループを作り、類似度・完全一致の表示情報を付ける。"""
    hashes = [entry["file_hash"] for entry in entries]
    groups = []
    for cluster in complete_link_clusters(len(entries), edges, hashes):
        if len(cluster) < 2:
            continue
        # 各ファイルの類似度は、内容が同じファイルを除いた相手との最低値にする。
        # 内容が同じ相手しかいない場合は完全一致として扱う。
        files = []
        for position in cluster:
            scores = [
                edges[(min(position, other), max(position, other))]
                for other in cluster
                if other != position
                and not (hashes[position] and hashes[position] == hashes[other])
            ]
            record = _display_record(entries[position], min(scores) if scores else 1.0)
            record["identical_only"] = not scores
            files.append(record)
        files.sort(key=lambda item: item["path"])
        hash_counts: dict[str, int] = {}
        for item in files:
            if item["file_hash"]:
                hash_counts[item["file_hash"]] = hash_counts.get(item["file_hash"], 0) + 1
        colors: dict[str, int] = {}
        for item in files:
            file_hash = item["file_hash"]
            if file_hash and hash_counts[file_hash] >= 2:
                if file_hash not in colors:
                    colors[file_hash] = len(colors)
                item["identical_color"] = colors[file_hash]
        groups.append({"type": files[0]["type"], "files": files})
    groups.sort(key=lambda group: (-len(group["files"]), group["files"][0]["path"]))
    return groups


def validate_delete_paths(paths: Iterable, data_roots: Path | Sequence[Path]) -> list[Path]:
    """削除対象が検索対象フォルダー配下の実在ファイルか検査する。1件でも不正なら拒否する。"""
    if not isinstance(paths, (list, tuple)) or not paths:
        raise ValueError("削除するファイルが指定されていません")
    roots = [data_roots] if isinstance(data_roots, Path) else list(data_roots)
    resolved_roots = []
    for root in roots:
        try:
            resolved_roots.append(root.resolve(strict=True))
        except (OSError, RuntimeError):
            continue
    validated = []
    seen = set()
    for value in paths:
        if not isinstance(value, str) or not value:
            raise ValueError("削除するファイルのパスが正しくありません")
        try:
            path = Path(value).resolve(strict=True)
        except (OSError, RuntimeError) as error:
            raise ValueError(f"削除するファイルがありません: {value}") from error
        if not any(path.is_relative_to(root) for root in resolved_roots):
            raise ValueError(f"検索対象フォルダー外のファイルは削除できません: {value}")
        if not path.is_file():
            raise ValueError(f"ファイルではないため削除できません: {value}")
        if path not in seen:
            seen.add(path)
            validated.append(path)
    return validated


def delete_files(
    paths: Sequence[Path],
    state_path: Path,
    delete_points: Callable[[str], None],
    source_id_for: Callable[[Path], str],
    progress: ProgressCallback | None = None,
) -> dict:
    """実ファイル、Qdrantのポイント、登録台帳の行を1件ずつ削除する。"""
    summary = {"deleted": [], "errors": []}
    total = len(paths)
    _notify(progress, phase="delete", processed=0, total=total, current_file="")
    connection = sqlite3.connect(state_path)
    try:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS indexed_files ("
            "source_id TEXT PRIMARY KEY, file_path TEXT NOT NULL, file_hash TEXT NOT NULL, "
            "indexed_at TEXT NOT NULL, index_version TEXT NOT NULL DEFAULT '')"
        )
        for number, path in enumerate(paths, start=1):
            _notify(progress, phase="delete", processed=number - 1, total=total, current_file=path.name)
            error_message = ""
            try:
                source_id = source_id_for(path)
                path.unlink()
                delete_points(source_id)
                connection.execute("DELETE FROM indexed_files WHERE source_id = ?", (source_id,))
                connection.commit()
                summary["deleted"].append(str(path))
            except Exception as error:
                connection.rollback()
                error_message = str(error)
                summary["errors"].append({"path": str(path), "error": error_message})
            _notify(
                progress,
                phase="delete",
                processed=number,
                total=total,
                current_file="",
                path=str(path),
                error=error_message,
            )
    finally:
        connection.close()
    return summary
