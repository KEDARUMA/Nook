"""指定範囲の登録済み画像・動画を全組み合わせで比較する。"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import ExitStack, closing
from math import comb
from mmap import mmap
from pathlib import Path
from tempfile import TemporaryDirectory

from rag.duplicates import (
    DUPLICATE_SIMILARITY_THRESHOLD,
    complete_link_clusters,
    normalize_vectors,
    normalized_pair_score,
)
from . import state as rag_state
from .group_matrix import CUDA_FRAME_BLOCK, cuda_backend, pairs_to_verify, upload_block, vector_blocks

# 定数: 1回に取得するベクトル数。
VECTOR_PAGE_SIZE = 512
# 定数: 1つのLanceDBフィルターで絞り込む内容IDの件数。
VECTOR_CONTENT_BATCH_SIZE = 256
# 定数: 同点の組み合わせを処理する従来の並び順の単位。
LEGACY_COMPARE_BLOCK_SIZE = 16
# 定数: SQLiteに渡すパスの1回あたりの件数。
REGISTERED_PATH_BATCH_SIZE = 500
# 定数: メモリーに保持するベクトルの上限。大きい検索は一時ファイルを使う。
VECTOR_MEMORY_LIMIT = 128 * 1024 * 1024


def _registered_contents(
    files: dict[str, tuple[int, int]], state_path: Path, check_cancelled: Callable[[], None] | None,
) -> dict:
    """台帳とサイズ・更新日時が一致する登録を、種別と内容IDごとにまとめる。"""
    contents: dict[str, dict[str, tuple[int, list[str]]]] = {"image": {}, "video": {}}
    if not files or not state_path.is_file():
        return contents
    paths = sorted(files)
    with closing(rag_state.connect(state_path)) as db:
        for offset in range(0, len(paths), REGISTERED_PATH_BATCH_SIZE):
            if check_cancelled is not None:
                check_cancelled()
            batch = paths[offset:offset + REGISTERED_PATH_BATCH_SIZE]
            marks = ",".join("?" for _ in batch)
            rows = db.execute(
                "SELECT f.path, f.size, f.mtime_ns, f.content_id, c.kind, c.point_count "
                "FROM files AS f JOIN contents AS c USING (content_id) "
                f"WHERE f.path IN ({marks}) "
                "AND c.status = 'ok' AND c.kind IN ('image', 'video') AND c.point_count > 0 "
                "ORDER BY f.path",
                batch,
            )
            for path, size, mtime_ns, content_id, kind, points in rows:
                if files[path] == (size, mtime_ns):
                    contents[kind].setdefault(content_id, (points, []))[1].append(path)
    return contents


def _vector_array(shape, directory: Path, resources: ExitStack):
    """小さい配列はメモリーに確保し、大きい配列は一時ファイルに割り当てる。"""
    import numpy as np

    size = shape[0] * shape[1] * np.dtype(np.float32).itemsize
    if size <= VECTOR_MEMORY_LIMIT:
        return np.empty(shape, dtype=np.float32)
    temporary = Path(resources.enter_context(TemporaryDirectory(dir=directory)))
    backing = resources.enter_context((temporary / "vectors.bin").open("w+b"))
    backing.truncate(size)
    region = resources.enter_context(mmap(backing.fileno(), size))
    return np.ndarray(shape, dtype=np.float32, buffer=region)


def _read_group_vectors(client, store, counts, directory, resources, check_cancelled, report_progress):
    """内容IDをまとめて取得し、正規化したベクトルを一度だけ保存する。"""
    offsets = {}
    total = 0
    for content_id, count in counts.items():
        offsets[content_id] = total
        total += count
    received = dict.fromkeys(counts, 0)
    done = 0
    storage = None
    ids = list(counts)
    if report_progress is not None:
        report_progress("vectors", done, total)
    for start in range(0, len(ids), VECTOR_CONTENT_BATCH_SIZE):
        batch = ids[start:start + VECTOR_CONTENT_BATCH_SIZE]
        batch_ids = set(batch)
        query_filter = store.content_filter(batch)
        offset = None
        while True:
            if check_cancelled is not None:
                check_cancelled()
            points, offset = client.scroll(
                collection_name=store.COLLECTION_NAME, scroll_filter=query_filter, limit=VECTOR_PAGE_SIZE,
                offset=offset, with_payload=["content_id"], with_vectors=True,
            )
            positions = []
            page = []
            for point in points:
                content_id = (point.payload or {}).get("content_id")
                if content_id not in batch_ids or point.vector is None:
                    continue
                index = received[content_id]
                received[content_id] += 1
                if index < counts[content_id]:
                    positions.append(offsets[content_id] + index)
                    page.append(point.vector)
            if page:
                matrix = normalize_vectors(page)
                if storage is None:
                    storage = _vector_array((total, matrix.shape[1]), directory, resources)
                storage[positions] = matrix
                done += len(page)
                if report_progress is not None:
                    report_progress("vectors", done, total)
            if offset is None:
                break
    if storage is None:
        return {}
    return {content_id: storage[offset:offset + counts[content_id]] for content_id, offset in offsets.items()
            if received[content_id] == counts[content_id]}


def _compare_kind(by_id, vectors_by_id, threshold, check_cancelled, report_progress):
    """同種のファイルを総当たりで比較し、しきい値を満たす組のスコアを返す。"""
    members = list(by_id)
    available = [i for i, content_id in enumerate(members) if content_id in vectors_by_id]
    vectors = [vectors_by_id[members[i]] for i in available]
    file_counts = [len(by_id[members[i]][1]) for i in available]
    all_count = sum(len(paths) for _, paths in by_id.values())
    skipped = comb(all_count, 2) - comb(sum(file_counts), 2)
    # 同じ内容IDのファイルはベクトルを共有するため、ここでまとめて判定済みにする。
    report_progress(skipped + sum(comb(count, 2) for count in file_counts))
    if len(available) < 2:
        return {}, set(available)

    torch = cuda_backend(vectors)
    blocks = vector_blocks(vectors, CUDA_FRAME_BLOCK)
    block_counts = [sum(file_counts[i] for i in block) for block in blocks]
    edges = {}
    for block_index, left in enumerate(blocks):
        if check_cancelled is not None:
            check_cancelled()
        left_device = upload_block(torch, vectors, left)
        for right_index in range(block_index, len(blocks)):
            if check_cancelled is not None:
                check_cancelled()
            right = blocks[right_index]
            diagonal = right is left
            right_device = left_device if diagonal else (
                upload_block(torch, vectors, right) if left_device is not None else None
            )
            pairs, screened = pairs_to_verify(torch, left, right, left_device, right_device, threshold)
            if screened:
                if diagonal:
                    comparisons = comb(block_counts[block_index], 2) - sum(comb(file_counts[i], 2) for i in left)
                else:
                    comparisons = block_counts[block_index] * block_counts[right_index]
                report_progress(comparisons - sum(file_counts[i] * file_counts[j] for i, j in pairs))
            for i, j in pairs:
                score = normalized_pair_score(vectors[i], vectors[j], check_cancelled=check_cancelled)
                if score >= threshold:
                    edges[available[i], available[j]] = min(score, 1.0)
                report_progress(file_counts[i] * file_counts[j])
    # 同じスコアの組にも従来と同じ順序を与え、グループ結合の結果を揃える。
    original_order = sorted(edges, key=lambda pair: (pair[0] // LEGACY_COMPARE_BLOCK_SIZE, pair[1], pair[0]))
    return {pair: edges[pair] for pair in original_order}, set(available)


def registered_groups(
    files: dict[str, tuple[int, int]], state_path: Path, *, check_cancelled: Callable[[], None] | None = None,
    report_progress: Callable[[str, int, int], None] | None = None,
    threshold: float = DUPLICATE_SIMILARITY_THRESHOLD,
) -> list[list[str]]:
    """登録済みベクトルを総当たりで比較し、各組をファイルサイズの大きい順に返す。"""
    contents = [
        by_id for by_id in _registered_contents(files, state_path, check_cancelled).values()
        if sum(len(paths) for _, paths in by_id.values()) >= 2
    ]
    total = sum(comb(sum(len(paths) for _, paths in by_id.values()), 2) for by_id in contents)
    done = 0
    if not contents:
        if report_progress is not None:
            report_progress("compare", done, total)
        return []

    from . import store

    if check_cancelled is not None:
        check_cancelled()
    groups = []
    counts = {content_id: count for by_id in contents for content_id, (count, _) in by_id.items()}
    with ExitStack() as resources:
        with closing(store.open_client(state_path)) as client:
            vectors_by_id = _read_group_vectors(
                client, store, counts, state_path.parent, resources, check_cancelled, report_progress,
            )

        def count_comparisons(comparisons: int) -> None:
            """判定が確定したファイル組を、ブロック単位で進捗に反映する。"""
            nonlocal done
            done += comparisons
            if report_progress is not None:
                report_progress("compare", done, total)

        count_comparisons(0)
        for by_id in contents:
            edges, available = _compare_kind(by_id, vectors_by_id, threshold, check_cancelled, count_comparisons)
            if report_progress is not None and done == total:
                report_progress("finish", done, total)
            paths_by_member = [paths for _, paths in by_id.values()]
            for cluster in complete_link_clusters(len(paths_by_member), edges, check_cancelled=check_cancelled):
                paths = [path for i in cluster if i in available for path in paths_by_member[i]]
                if len(paths) >= 2:
                    groups.append(sorted(paths, key=lambda path: (-files[path][0], path)))
    groups.sort(key=lambda group: (-files[group[0]][0], group[0]))
    return groups
