"""PySceneDetect と FFmpeg による動画フレーム抽出。"""

import bisect
import json
import logging
import math
import re
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

from scenedetect import FrameTimecode
from scenedetect.detectors import ContentDetector

from .config import TEMP_ROOT, VIDEO_SAMPLE_INTERVAL, VIDEO_SCENE_THRESHOLD
from .env_file import video_decode_settings

# 定数: 抽出位置の補正を記録するログ。
LOGGER = logging.getLogger(__name__)
# 定数: 場面検出に渡す映像の大きさと、1秒あたりのフレーム数（復号はFFmpegで行う）。
DETECT_WIDTH = 256
DETECT_HEIGHT = 144
DETECT_FPS = 10.0
# 定数: 1つのFFmpegが使うスレッド数（8並列で24スレッドを使い切る想定）。
FFMPEG_THREADS = 3
# 定数: 場面検出の時間の上限の最低値（秒）。実際の上限はこれと動画の長さの長い方。
DETECT_TIMEOUT_MIN = 1800
# 定数: 1回のFFmpegでまとめて切り出す時刻の数と、切り出す画像の最大辺。
FRAME_BATCH_SIZE = 200
FRAME_MAX_SIDE = 512
# 定数: showinfoの出力から、各フレームの時刻を読み取る書式。
SHOWINFO_PATTERN = re.compile(r"Parsed_showinfo.*?\bn:\s*(\d+).*?\bpts_time:\s*(-?[\d.]+)")


@dataclass(frozen=True)
class VideoFrame:
    """抽出画像と、元動画上の時刻情報を保持する。"""

    path: Path
    time: float
    scene_start: float
    scene_end: float


def _scene_samples(start: float, end: float) -> list[float]:
    """代表フレームと一定間隔のサンプル時刻を返す。"""
    if end <= start:
        return []
    center = (start + end) / 2.0
    samples = {round(center, 3)}
    sample_time = start + VIDEO_SAMPLE_INTERVAL / 2.0
    while sample_time < end:
        samples.add(round(sample_time, 3))
        sample_time += VIDEO_SAMPLE_INTERVAL
    return sorted(samples)


def _fill_scene_gaps(
    scenes: list[tuple[float, float]], duration: float
) -> list[tuple[float, float]]:
    """シーン検出が覆っていない範囲（復号できず検出が途中で止まった部分など）もシーンとして補う。"""
    filled: list[tuple[float, float]] = []
    cursor = 0.0
    for start, end in sorted(scenes):
        if start > cursor:
            filled.append((cursor, start))
        filled.append((start, end))
        cursor = max(cursor, end)
    if duration > cursor:
        filled.append((cursor, duration))
    return filled


def _last_frame_time(video_path: Path) -> float:
    """実際に復号できる最終フレームの、入力先頭からの秒数を調べる。"""
    completed = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_frames", "-show_entries",
            "format=start_time:frame=best_effort_timestamp_time",
            "-of", "json", str(video_path),
        ],
        capture_output=True, text=True, check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"動画の最終フレームを確認できません ({video_path}): {completed.stderr.strip()}")
    data = json.loads(completed.stdout)
    origin = float(data.get("format", {}).get("start_time", 0))
    times = [
        float(frame["best_effort_timestamp_time"]) - origin
        for frame in data.get("frames", [])
        if "best_effort_timestamp_time" in frame
    ]
    times = [time for time in times if math.isfinite(time) and time >= 0]
    if not times:
        raise RuntimeError(f"動画に復号可能なフレームがありません: {video_path}")
    # FFmpegへ渡す際の丸めで最終フレーム時刻を超えないよう切り捨てる。
    return math.floor(max(times) * 1_000_000) / 1_000_000


def _write_frame(video_path: Path, frame_path: Path, time: float) -> subprocess.CompletedProcess:
    """指定時刻の先頭映像ストリームからJPEGを一枚抽出する。"""
    return subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-ss", f"{time:.6f}", "-i", str(video_path),
            "-map", "0:v:0", "-frames:v", "1", "-q:v", "2", str(frame_path),
        ],
        capture_output=True, text=True, check=False,
    )


def _probe_video(video_path: Path) -> tuple[float, float]:
    """先頭映像ストリームのフレームレートと、動画の長さ（秒、不明なら0）を返す。"""
    completed = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=avg_frame_rate,r_frame_rate:format=duration",
            "-of", "json", str(video_path),
        ],
        capture_output=True, text=True, check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"動画の情報を取得できません ({video_path}): {completed.stderr.strip()}")
    data = json.loads(completed.stdout or "{}")
    streams = data.get("streams") or []
    if not streams:
        raise RuntimeError(f"動画に映像ストリームがありません: {video_path}")
    fps = 0.0
    for key in ("avg_frame_rate", "r_frame_rate"):
        numerator, _, denominator = str(streams[0].get(key, "0/0")).partition("/")
        try:
            fps = float(numerator) / float(denominator or 1)
        except (ValueError, ZeroDivisionError):
            fps = 0.0
        if math.isfinite(fps) and fps > 0:
            break
    if not (math.isfinite(fps) and fps > 0):
        fps = 30.0
    try:
        duration = float(data.get("format", {}).get("duration", 0) or 0)
    except ValueError:
        duration = 0.0
    return fps, duration if math.isfinite(duration) and duration > 0 else 0.0


def _detect_scenes(
    video_path: Path, threshold: float = VIDEO_SCENE_THRESHOLD, progress: Callable[[float], None] | None = None,
    *, for_index: bool = False,
) -> tuple[list[tuple[float, float]], float, float]:
    """FFmpegで縮小・間引いた映像をContentDetectorへ渡し、(場面一覧, 長さ, fps)を返す。thresholdは場面判定のしきい値。

    FFmpegのエラー出力は一時ファイルへ書かせる（パイプだと読まない間に詰まり、FFmpegとこちらが互いを待って止まるため）。
    DETECT_TIMEOUT_MIN秒と動画の長さの長い方を過ぎても終わらなければ、止めてエラーにする。
    progressがあれば、調べ終えた時間÷長さ（0〜1）を随時渡す。
    """
    import numpy as np

    fps, duration = _probe_video(video_path)
    rate = min(DETECT_FPS, fps)
    decode_threads = video_decode_settings()["effective"] if for_index else FFMPEG_THREADS
    # 縮小と生フレーム出力は1スレッドに絞り、復号にCPUを使う。
    filter_options = ["-filter_threads", "1"] if for_index else []
    output_options = ["-threads:v", "1"] if for_index else []
    with tempfile.TemporaryFile() as error_output:
        process = subprocess.Popen(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-threads", str(decode_threads), *filter_options,
                "-i", str(video_path), "-map", "0:v:0",
                "-vf", f"fps={rate:.6f},scale={DETECT_WIDTH}:{DETECT_HEIGHT}",
                *output_options, "-f", "rawvideo", "-pix_fmt", "bgr24", "-",
            ],
            stdout=subprocess.PIPE, stderr=error_output,
        )
        timed_out = threading.Event()

        def stop() -> None:
            timed_out.set()
            process.kill()

        watchdog = threading.Timer(max(DETECT_TIMEOUT_MIN, duration), stop)
        watchdog.daemon = True
        watchdog.start()
        detector = ContentDetector(threshold=threshold)
        frame_bytes = DETECT_WIDTH * DETECT_HEIGHT * 3
        cuts: list[float] = []
        count = 0
        try:
            while len(buffer := process.stdout.read(frame_bytes)) == frame_bytes:
                frame = np.frombuffer(buffer, np.uint8).reshape(DETECT_HEIGHT, DETECT_WIDTH, 3)
                cuts += [cut.get_seconds() for cut in detector.process_frame(FrameTimecode(count, rate), frame)]
                count += 1
                # 1秒分（rate枚）ごとに進み具合を知らせる。
                if progress and duration > 0 and count % max(1, int(rate)) == 0:
                    progress(min(1.0, count / rate / duration))
            if count and not timed_out.is_set():
                cuts += [cut.get_seconds() for cut in detector.post_process(FrameTimecode(count - 1, rate))]
        finally:
            watchdog.cancel()
            process.stdout.close()
            process.wait()
            error_output.seek(0)
            stderr = error_output.read().decode("utf-8", errors="replace").strip()[-1000:]
    if timed_out.is_set():
        raise RuntimeError(f"場面検出が時間内に終わりませんでした: {video_path}")
    if count == 0:
        raise RuntimeError(f"動画に復号可能なフレームがありません: {video_path} {stderr}".strip())
    duration = duration or count / rate
    bounds = [0.0, *sorted(cut for cut in cuts if 0 < cut < duration), duration]
    return [(start, end) for start, end in zip(bounds, bounds[1:]) if end > start], duration, fps


def _write_frames_once(
    video_path: Path, times: list[float], fps: float, directory: Path
) -> dict[str, Path]:
    """指定時刻のフレームを、FRAME_BATCH_SIZE件ごとに1回のFFmpegで切り出す。

    戻り値は「時刻（小数3桁）→画像」。切り出せなかった時刻は含めず、呼び出し側で1枚ずつ切り出す。
    """
    targets = sorted(set(times))
    half = 0.5 / fps
    results: dict[str, Path] = {}
    for batch_number, start in enumerate(range(0, len(targets), FRAME_BATCH_SIZE)):
        batch = targets[start : start + FRAME_BATCH_SIZE]
        seek = max(0.0, batch[0] - 1.0)
        expression = "+".join(
            f"between(t\\,{time - seek - half:.6f}\\,{time - seek + half:.6f})" for time in batch
        )
        script = directory / f"select_{batch_number:04d}.txt"
        script.write_text(
            f"select='{expression}',showinfo,"
            f"scale='min({FRAME_MAX_SIDE},iw)':'min({FRAME_MAX_SIDE},ih)':"
            "force_original_aspect_ratio=decrease:flags=lanczos",
            encoding="utf-8",
        )
        pattern = directory / f"batch_{batch_number:04d}_%06d.jpg"
        completed = subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "info", "-nostats", "-y",
                "-threads", str(FFMPEG_THREADS), "-ss", f"{seek:.6f}",
                "-t", f"{batch[-1] - seek + half + 1.0:.6f}", "-i", str(video_path),
                "-map", "0:v:0", "-filter_script:v", str(script),
                "-fps_mode", "passthrough", "-q:v", "2", str(pattern),
            ],
            capture_output=True, text=True, check=False,
        )
        script.unlink(missing_ok=True)
        outputs = sorted(directory.glob(f"batch_{batch_number:04d}_*.jpg"))
        if completed.returncode != 0:
            LOGGER.warning(
                "動画フレームの一括切り出しに失敗したため1枚ずつ切り出します: file=%s %s",
                video_path, completed.stderr.strip()[-500:],
            )
            for output in outputs:
                output.unlink(missing_ok=True)
            continue
        frame_times = [float(pts_time) + seek for _number, pts_time in SHOWINFO_PATTERN.findall(completed.stderr)]
        # 各時刻に、許容範囲内で最も近い1枚を割り当てる。
        best: dict[float, tuple[float, Path]] = {}
        for output, frame_time in zip(outputs, frame_times):
            position = bisect.bisect_left(batch, frame_time)
            nearest = min(
                batch[max(0, position - 1) : position + 1], key=lambda time: abs(time - frame_time)
            )
            gap = abs(nearest - frame_time)
            if gap <= half + 0.001 and (nearest not in best or gap < best[nearest][0]):
                best[nearest] = (gap, output)
        chosen = {output for _, output in best.values()}
        for output in outputs:
            if output not in chosen:
                output.unlink(missing_ok=True)
        results.update({f"{time:.3f}": output for time, (_, output) in best.items()})
    return results


@contextmanager
def extract_video_frames(video_path: Path, *, midpoint_only: bool = False) -> Iterator[list[VideoFrame]]:
    """場面の中央を抽出し、既定では5秒間隔のフレームも追加する。"""
    scenes, duration, fps = _detect_scenes(video_path, for_index=midpoint_only)
    scenes = _fill_scene_gaps(scenes, duration)
    # 中央だけを使う場合は末尾の短い場面でも、その場面内の時刻を使う。
    samples = [
        (start, end, time)
        for start, end in scenes
        for time in ([(start + end) / 2.0] if midpoint_only else _scene_samples(start, end))
    ]

    frames: list[VideoFrame] = []
    last_frame_time = None
    # 状態: 最後に失敗したフレーム抽出の内容。1枚も取れなかったときの報告に使う。
    last_failure = None
    seen_times = set()
    with tempfile.TemporaryDirectory(
        prefix="video_frames_", dir=TEMP_ROOT
    ) as temporary_directory:
        temporary_root = Path(temporary_directory)
        # 先に全候補時刻を1回のFFmpegでまとめて切り出し、足りない分だけ1枚ずつ切り出す。
        candidates = [
            time if midpoint_only else max(0.0, min(time, max(0.0, duration - 0.05)))
            for _, _, time in samples
        ]
        batch_frames = _write_frames_once(video_path, candidates, fps, temporary_root) if candidates else {}
        frame_number = 0
        for (scene_start, scene_end, _), safe_time in zip(samples, candidates, strict=True):
            frame_path = temporary_root / f"frame_{frame_number:06d}.jpg"
            if last_frame_time is not None:
                if scene_start > last_frame_time + 0.001:
                    continue
                safe_time = min(safe_time, last_frame_time)
            if f"{safe_time:.3f}" in seen_times:
                continue
            batch_frame = batch_frames.pop(f"{safe_time:.3f}", None)
            if batch_frame is not None:
                batch_frame.replace(frame_path)
                completed = subprocess.CompletedProcess([], 0, "", "")
            else:
                completed = _write_frame(video_path, frame_path, safe_time)
            if completed.returncode == 0 and (
                not frame_path.is_file() or frame_path.stat().st_size == 0
            ):
                if last_frame_time is None:
                    last_frame_time = _last_frame_time(video_path)
                if safe_time > last_frame_time:
                    LOGGER.warning(
                        "動画末尾の抽出位置を補正します: file=%s requested=%.6f last_frame=%.6f",
                        video_path, safe_time, last_frame_time,
                    )
                    if scene_start > last_frame_time + 0.001:
                        continue
                    safe_time = last_frame_time
                    if f"{safe_time:.3f}" in seen_times:
                        continue
                    completed = _write_frame(video_path, frame_path, safe_time)
            if completed.returncode != 0 or not frame_path.is_file() or frame_path.stat().st_size == 0:
                message = completed.stderr.strip() or "フレーム画像が出力されませんでした"
                # 1枚の失敗では動画全体を捨てず、その時刻だけ飛ばす。1枚も取れなければ最後の失敗を報告する。
                last_failure = (
                    f"動画フレーム抽出失敗 ({video_path}, time={safe_time:.6f}, exit={completed.returncode}): {message}"
                )
                LOGGER.warning("%s（この時刻を飛ばします）", last_failure)
                frame_path.unlink(missing_ok=True)
                continue
            seen_times.add(f"{safe_time:.3f}")
            frames.append(
                VideoFrame(
                    path=frame_path,
                    time=safe_time,
                    scene_start=scene_start,
                    scene_end=scene_end,
                )
            )
            frame_number += 1
        if not frames:
            if last_failure is not None:
                raise RuntimeError(last_failure)
            raise RuntimeError(f"動画に抽出可能なフレームがありません: {video_path}")
        yield frames
