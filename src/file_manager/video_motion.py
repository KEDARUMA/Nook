"""30fpsの映像に含まれる3コマ周期の動きの偏りを調べ、補間する区間を決める。"""

import re
import subprocess
from pathlib import Path
from statistics import median

# 定数: 動きの位相が変わっても追従できるよう、90コマずつ調べる。
BLOCK_FRAMES = 90
# 定数: 輝度の変化量としてFFmpegが出力する値。
LUMA_DELTA = re.compile(r"^lavfi\.signalstats\.YDIF=([0-9.]+)$", re.MULTILINE)


def read_frame_motion(path: Path, timeout: float) -> list[float]:
    """縮小映像で、直前のコマとの差をコマ順に読む。"""
    try:
        result = subprocess.run(
            ["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", str(path), "-map", "0:v:0", "-an",
             "-vf", "scale=320:180,signalstats,metadata=mode=print:key=lavfi.signalstats.YDIF:file=-",
             "-fps_mode", "passthrough", "-f", "null", "-"],
            capture_output=True, text=True, timeout=timeout, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return [float(value) for value in LUMA_DELTA.findall(result.stdout)]


def block_profile(deltas: list[float]) -> tuple[float, ...]:
    """周囲と比べた変化量の中央値を3つの位相ごとに返す。"""
    if median(deltas) < 0.2:
        return ()
    phases: list[list[float]] = [[], [], []]
    for index in range(3, len(deltas) - 3):
        local = sum(deltas[index - 3:index + 4]) / 7
        if local >= 0.2:
            phases[index % 3].append(deltas[index] / local)
    return tuple(median(values) for values in phases) if min(map(len, phases)) >= 10 else ()


def motion_regions(values: list[float]) -> tuple[tuple[int, int, int], ...]:
    """偏りが続く区間を、先頭コマ・終了コマ・動きが小さい間隔の位相で返す。"""
    regions: list[tuple[int, int, int]] = []
    for start in range(0, len(values) - 1, BLOCK_FRAMES):
        end = min(start + BLOCK_FRAMES, len(values) - 1)
        profile = block_profile(values[start + 1:end + 1])
        if not profile:
            continue
        phase = min(range(3), key=profile.__getitem__)
        ordered = sorted(profile)
        if ordered[0] > 0.82 or ordered[1] < 1.02 or ordered[2] - ordered[1] > 0.3:
            continue
        if regions and regions[-1][1] == start and regions[-1][2] == phase:
            regions[-1] = (regions[-1][0], end, phase)
        else:
            regions.append((start, end, phase))
    if len(regions) > 300 or sum(end - start for start, end, _ in regions) < 2 * BLOCK_FRAMES:
        return ()
    return tuple(regions)


def motion_filter(regions: tuple[tuple[int, int, int], ...], frame_count: int) -> str:
    """偏りのある区間だけ時刻を調整し、両端のコマを含む30fpsの映像を作る。"""
    # 3コマ分の時間を維持し、動きの小さい間隔だけ短くして補間する。
    shifts = ((-0.35, -0.175), (0.175, -0.175), (0.175, 0.35))
    terms = [
        f"between(N,{start},{min(end - 1, frame_count - 2)})"
        f"*if(eq(mod(N,3),1),{shifts[phase][0]},if(eq(mod(N,3),2),{shifts[phase][1]},0))"
        for start, end, phase in regions
    ]
    offsets = "+".join(terms)
    # 後ろに複製したコマを渡し、補間に必要な先読みを満たしてから元の長さで切る。
    return (f"settb=1/90000,setpts='(N+{offsets})*3000',tpad=stop_mode=clone:stop=4,"
            f"minterpolate=fps=30:mi_mode=blend,trim=end_frame={frame_count}")
