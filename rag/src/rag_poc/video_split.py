"""長い動画を場面ごとに分割する中身（scripts/split-long-videos.pyとエクスプローラーの一括分割で共用する）。

場面の切れ目で、再エンコードなしに「動画名のフォルダー/元名_001.拡張子…」へ書き出し、
終了コード・本数・空でないことを確認できたときだけ元動画を削除する。台帳への反映は呼び出し側で行う。
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

# 定数: 分割対象にする最短の長さ（秒）。
MIN_VIDEO_SECONDS = 600.0
# 定数: 場面判定のしきい値。
SPLIT_THRESHOLD = 35.0
# 定数: これより短い場面は直前の場面へ結合する（秒）。
MIN_SCENE_SECONDS = 10.0


@dataclass
class VideoPlan:
    """1本の動画の分割予定と結果。"""

    path: Path
    duration: float
    size: int = 0
    mtime_ns: int = 0
    status: str = ""
    message: str = ""
    raw_scenes: list[tuple[float, float]] | None = None
    detected: bool = False
    scenes: list[tuple[float, float]] = field(default_factory=list)
    segments: list[Path] = field(default_factory=list)


def _video_module():
    """インデックスと同じ場面検出を使うため、rag_poc.videoを遅延読み込みする。"""
    from rag_poc import video

    return video


def output_directory(path: Path) -> Path:
    """分割ファイルを置くフォルダー（同じ階層、拡張子を除いた名前）を返す。"""
    return path.parent / path.stem


def segment_name(path: Path, number: int) -> str:
    """分割後のファイル名（元名_連番3桁.元の拡張子）を返す。"""
    return f"{path.stem}_{number:03d}{path.suffix}"


def merge_short_scenes(
    scenes: list[tuple[float, float]], min_seconds: float = MIN_SCENE_SECONDS
) -> list[tuple[float, float]]:
    """min_seconds未満の場面を直前の場面へ結合する。先頭が短いときは次の場面へ結合する。"""
    merged: list[tuple[float, float]] = []
    for start, end in scenes:
        if merged and end - start < min_seconds:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    if len(merged) > 1 and merged[0][1] - merged[0][0] < min_seconds:
        merged[1] = (merged[0][0], merged[1][1])
        merged.pop(0)
    return merged


def plan_video(plan: VideoPlan, progress: Callable[[float], None] | None = None) -> VideoPlan:
    """同名フォルダーの有無を確かめ、場面を（保存済みがなければ）検出して分割予定を決める。

    progressがあれば、場面検出の進み具合（0〜1）を随時渡す。
    """
    if os.path.lexists(output_directory(plan.path)):
        plan.status, plan.message = "飛ばし", "同じ名前のフォルダー（またはファイル）が既にあります"
        return plan
    if plan.raw_scenes is None:
        options = {"progress": progress} if progress else {}
        scenes, _duration, _fps = _video_module()._detect_scenes(plan.path, threshold=SPLIT_THRESHOLD, **options)
        plan.raw_scenes = [(float(start), float(end)) for start, end in scenes]
        plan.detected = True
    plan.scenes = merge_short_scenes(plan.raw_scenes)
    if len(plan.scenes) <= 1:
        plan.status, plan.message = "分割不要", "切れ目が見つからず1本にしかなりません"
    else:
        plan.status, plan.message = "分割予定", f"{len(plan.scenes)}本"
    return plan


def split_command(plan: VideoPlan, directory: Path) -> list[str]:
    """再エンコードなしで映像と音声だけを場面ごとに書き出すFFmpegコマンドを作る。"""
    times = ",".join(f"{start:.3f}" for start, _end in plan.scenes[1:])
    # FFmpegは出力パス全体を連番の書式として読むため、フォルダー名も含めて % をエスケープする。
    escaped = str(directory / segment_name(plan.path, 0)).replace("%", "%%")
    pattern = escaped[: -len(f"000{plan.path.suffix}")] + f"%03d{plan.path.suffix}"
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
        "-i", str(plan.path),
        "-map", "0:v:0", "-map", "0:a?", "-map_chapters", "-1", "-c", "copy",
        "-f", "segment", "-segment_times", times,
        "-reset_timestamps", "1", "-avoid_negative_ts", "make_zero",
        "-segment_start_number", "1", str(pattern),
    ]


def split_video(plan: VideoPlan) -> VideoPlan:
    """分割し、終了コード・本数・空でないことを確認できたときだけ元動画を削除する。"""
    directory = output_directory(plan.path)
    try:
        directory.mkdir()
    except FileExistsError:
        plan.status, plan.message = "飛ばし", "同じ名前のフォルダー（またはファイル）が既にあります"
        return plan
    completed = subprocess.run(split_command(plan, directory), capture_output=True, text=True, check=False)
    expected = [segment_name(plan.path, number) for number in range(1, len(plan.scenes) + 1)]
    actual = {path.name for path in directory.iterdir()}
    problem = ""
    if completed.returncode != 0:
        problem = f"ffmpegが異常終了しました (exit={completed.returncode}): {completed.stderr.strip()[-300:]}"
    elif actual != set(expected):
        problem = f"分割ファイルの本数が予定と違います（予定{len(expected)}本、実際{len(actual)}本）"
    elif any((directory / name).stat().st_size == 0 for name in expected):
        problem = "空の分割ファイルがあります"
    if problem:
        # 失敗時は元動画も作りかけのフォルダーも残す。
        plan.status, plan.message = "失敗", problem + "（元動画とフォルダーは残しています）"
        return plan
    try:
        plan.path.unlink()
    except OSError as error:
        plan.status, plan.message = "失敗", f"分割はできましたが元動画を削除できません: {error}"
        return plan
    plan.segments = [directory / name for name in expected]
    plan.status, plan.message = "完了", f"{len(expected)}本に分割し、元動画を削除しました"
    return plan


def process(item: tuple[VideoPlan, bool]) -> VideoPlan:
    """1本の動画について、予定作成と（executeなら）分割を行う。例外は結果に変換する。"""
    plan, execute = item
    try:
        plan = plan_video(plan)
        if execute and plan.status == "分割予定":
            plan = split_video(plan)
    except Exception as error:  # noqa: BLE001 - 1本の失敗で全体を止めない
        plan.status, plan.message = "エラー", str(error)
    return plan
