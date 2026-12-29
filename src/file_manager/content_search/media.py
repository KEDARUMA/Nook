"""動画と音声をメモリーに収まる長さの区間に分ける。"""

from __future__ import annotations

import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

# 定数: 1秒あたりの動画フレーム数と、モデルへ一度に渡す区間長。
VIDEO_SECONDS = 12
AUDIO_SECONDS = 30
AUDIO_RATE = 16_000


def video_segments(path: Path) -> Iterator[tuple[float, float, object]]:
    """映像を秒間1フレームで読み、時間範囲とともに返す。"""
    import av
    import numpy as np

    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        origin = float(stream.start_time * stream.time_base) if stream.start_time is not None else None
        frames = []
        dimensions = None
        start = next_sample = end = 0.0
        for frame in container.decode(stream):
            if frame.time is None:
                continue
            if origin is None:
                origin = frame.time
            timestamp = max(0.0, frame.time - origin)
            end = max(end, timestamp)
            if timestamp < next_sample:
                continue
            if frames and timestamp >= start + VIDEO_SECONDS:
                yield start, timestamp, np.stack(frames)
                frames.clear()
            if not frames:
                start = timestamp
            if dimensions is None:
                scale = min(1.0, 512 / max(frame.width, frame.height))
                dimensions = (max(1, round(frame.width * scale)), max(1, round(frame.height * scale)))
            resized = frame.reformat(width=dimensions[0], height=dimensions[1], format="rgb24")
            frames.append(resized.to_ndarray())
            next_sample = timestamp + 1.0
        if frames:
            duration = float(stream.duration * stream.time_base) if stream.duration is not None else 0.0
            yield start, max(duration, end, start + 0.001), np.stack(frames)


def audio_segments(path: Path) -> Iterator[tuple[float, float, object]]:
    """音声をモノラル16 kHzへ変換し、30秒ずつ返す。"""
    import numpy as np

    command = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-map", "0:a:0",
               "-ac", "1", "-ar", str(AUDIO_RATE), "-f", "s16le", "pipe:1"]
    with tempfile.TemporaryFile() as errors, subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors) as process:
        position = 0
        try:
            while data := process.stdout.read(AUDIO_SECONDS * AUDIO_RATE * 2):
                samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
                start = position / AUDIO_RATE
                position += len(samples)
                yield start, position / AUDIO_RATE, samples
            if process.wait() != 0:
                errors.seek(0)
                raise ValueError(errors.read().decode(errors="replace").strip() or "音声を読み込めませんでした")
        finally:
            if process.poll() is None:
                process.terminate()
