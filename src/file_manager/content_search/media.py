"""音声をメモリーに収まる長さの区間に分ける。"""

from __future__ import annotations

import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

# 定数: モデルへ渡す音声の区間長とサンプルレート。
AUDIO_SECONDS = 30
AUDIO_RATE = 16_000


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
