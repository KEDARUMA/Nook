"""類似グループ用に複数ファイルのベクトルをGPUでまとめて比較する。"""

from itertools import combinations, product

# 定数: GPU上の類似度行列の一辺に載せるフレーム数の上限。
CUDA_FRAME_BLOCK = 4096
# 定数: 類似候補の抽出時に一度に扱うファイル数の上限。
CUDA_FILE_BLOCK = 512
# 定数: GPUとCPUのfloat32誤差を見込み、CPUで再判定する範囲を広げる幅。
CUDA_SCORE_MARGIN = 0.002
# 定数: GPUの初期化よりまとめ計算の効果が出やすいベクトル数。
CUDA_MIN_VECTORS = 1024


def cuda_backend(vectors):
    """十分な比較があり、通常精度のCUDAを使える場合にPyTorchを返す。"""
    if sum(map(len, vectors)) < CUDA_MIN_VECTORS or not vectors or vectors[0].shape[1] > 2048:
        return None
    try:
        import torch
    except (ImportError, OSError):
        return None
    if hasattr(torch, "segment_reduce") and torch.cuda.is_available() and torch.get_float32_matmul_precision() == "highest":
        return torch
    return None


def vector_blocks(vectors, frame_limit: int) -> list[list[int]]:
    """ファイル単位を保ちつつ、ブロックのベクトル数を制限する。"""
    blocks = []
    current = []
    frames = 0
    for index, vectors_of_file in enumerate(vectors):
        count = len(vectors_of_file)
        if current and (frames + count > frame_limit or len(current) >= CUDA_FILE_BLOCK):
            blocks.append(current)
            current = []
            frames = 0
        current.append(index)
        frames += count
    if current:
        blocks.append(current)
    return blocks


def upload_block(torch, vectors, block):
    """ファイルごとのフレーム数と、連結したベクトルをGPUに載せる。"""
    if torch is None:
        return None
    import numpy as np

    lengths = [len(vectors[index]) for index in block]
    if sum(lengths) > CUDA_FRAME_BLOCK:
        return None
    try:
        matrix = np.concatenate([vectors[index] for index in block])
        return torch.from_numpy(matrix).to("cuda"), torch.tensor(lengths, device="cuda")
    except torch.cuda.OutOfMemoryError:
        return None


def pairs_to_verify(torch, left, right, left_device, right_device, threshold: float):
    """GPUの結果からCPUで判定する組を選び、GPUが使えなければ全組を返す。"""
    diagonal = left is right
    if left_device is not None and right_device is not None:
        left_vectors, left_lengths = left_device
        right_vectors, right_lengths = right_device
        try:
            products = left_vectors @ right_vectors.T
            # ベクトルごとの相手側の最大値を取り、自分側のファイル単位で平均する。
            right_max = torch.segment_reduce(products.T.contiguous(), "max", lengths=right_lengths)
            left_scores = torch.segment_reduce(right_max.T.contiguous(), "mean", lengths=left_lengths)
            left_max = torch.segment_reduce(products, "max", lengths=left_lengths)
            right_scores = torch.segment_reduce(left_max.T.contiguous(), "mean", lengths=right_lengths).T
            scores = torch.minimum(left_scores, right_scores)
            possible = (scores >= threshold - CUDA_SCORE_MARGIN) | ~torch.isfinite(scores)
            if diagonal:
                possible = possible.triu(diagonal=1)
            indices = possible.nonzero().cpu().tolist()
        except torch.cuda.OutOfMemoryError:
            pass
        else:
            return [(left[row], right[col]) for row, col in indices], True
    return (combinations(left, 2) if diagonal else product(left, right)), False
