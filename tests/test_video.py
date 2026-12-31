"""動画末尾の時刻差と、本来の抽出エラーの扱いを確認する。"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

# 定数: 対象実装とテスト用一時領域の基準。
RAG_ROOT = Path(__file__).resolve().parents[1]

# numpyは先に読み込んでおく（テストごとのpatch.dict(sys.modules)で消えると、次の読み込みが二重読み込みで失敗するため）。
try:
    import numpy  # noqa: F401
except ImportError:
    pass


def _module(name, **values):
    """外部依存を隔離するためのモジュールを作る。"""
    module = ModuleType(name)
    module.__dict__.update(values)
    return module


def _timecode(seconds):
    """シーン検出の時刻オブジェクトを代替する。"""
    return SimpleNamespace(get_seconds=lambda: seconds)


class VideoEndTests(unittest.TestCase):
    """正常終了して画像が出ない場合の補正と、異常時の停止を確認する。"""

    def setUp(self):
        """各テストの入力と、シーン検出の代替を用意する。"""
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=RAG_ROOT / "output")))
        self.manager = SimpleNamespace(
            add_detector=Mock(), detect_scenes=Mock(), get_scene_list=Mock(),
        )
        self.source = SimpleNamespace(duration=_timecode(61.0))
        module_name = "rag.video_eof_tests"
        spec = importlib.util.spec_from_file_location(module_name, RAG_ROOT / "src/rag/video.py")
        self.video = importlib.util.module_from_spec(spec)
        self.enterContext(patch.dict(sys.modules, {
            module_name: self.video,
            "rag.config": _module(
                "rag.config", TEMP_ROOT=self.root,
                VIDEO_SAMPLE_INTERVAL=5.0, VIDEO_SCENE_THRESHOLD=27.0,
            ),
            "scenedetect": _module(
                "scenedetect", FrameTimecode=lambda count, rate: _timecode(count / rate),
            ),
            "scenedetect.detectors": _module("scenedetect.detectors", ContentDetector=Mock()),
        }))
        spec.loader.exec_module(self.video)
        self.calls = []
        self.detected = []
        # 既定では場面検出を代替し、一括切り出しは使わず1枚ずつ切り出す経路を確認する。
        self.real_detect = self.video._detect_scenes
        self.real_write_once = self.video._write_frames_once
        self.enterContext(patch.object(
            self.video, "_detect_scenes",
            side_effect=lambda path, **_options: (self.detected, self.source.duration.get_seconds(), 30.0),
        ))
        self.batch = self.enterContext(patch.object(self.video, "_write_frames_once", return_value={}))

    def scenes(self, *ranges):
        """指定範囲をシーン検出の結果として返す。"""
        self.detected = [(float(start), float(end)) for start, end in ranges]

    def extraction(self, last_time, origin=0.0, fail=False):
        """末尾より後では画像を出さないFFmpegと、実フレーム情報を代替する。"""
        def run(command, **kwargs):
            """コマンド結果と、一時JPEGの有無を実際の処理へ渡す。"""
            self.calls.append(command)
            if command[0] == "ffprobe":
                data = {"format": {"start_time": str(origin)}, "frames": []}
                if last_time is not None:
                    data["frames"] = [{"best_effort_timestamp_time": str(last_time + origin)}]
                return subprocess.CompletedProcess(command, 0, json.dumps(data), "")
            if fail:
                return subprocess.CompletedProcess(command, 1, "", "decoder failure")
            time = float(command[command.index("-ss") + 1])
            if last_time is not None and time <= last_time:
                Path(command[-1]).write_bytes(b"test-image")
            return subprocess.CompletedProcess(command, 0, "", "")
        return self.enterContext(patch.object(self.video.subprocess, "run", side_effect=run))

    def test_normal_video_does_not_probe_or_change_samples(self):
        """通常動画では代表フレームと5秒間隔を維持し、追加走査をしない。"""
        self.scenes((0, 8))
        self.source.duration = _timecode(8)
        self.extraction(8)
        with self.video.extract_video_frames(Path("normal.mp4")) as frames:
            self.assertEqual([frame.time for frame in frames], [2.5, 4.0, 7.5])
            paths = [frame.path for frame in frames]
            self.assertTrue(all(path.is_file() for path in paths))
        self.assertTrue(all(not path.exists() for path in paths))
        self.assertFalse(any(command[0] == "ffprobe" for command in self.calls))

    def test_midpoint_only_extracts_one_frame_from_each_scene(self):
        """長いシーンも末尾の短いシーンも、中央の1枚だけを切り出す。"""
        self.scenes((0, 60), (60, 60.08))
        self.source.duration = _timecode(60.08)
        self.extraction(60.08)
        with self.video.extract_video_frames(Path("normal.mp4"), midpoint_only=True) as frames:
            self.assertEqual([(frame.time, frame.scene_start, frame.scene_end) for frame in frames],
                             [(30.0, 0.0, 60.0), (60.04, 60.0, 60.08)])
        self.assertEqual(self.batch.call_args.args[1], [30.0, 60.04])

    def test_metadata_overrun_uses_last_real_frame(self):
        """実際の障害と同じ末尾時刻の差を補正し、実際の抽出位置を記録する。"""
        self.scenes((0, 60.8), (60.8, 60.866667))
        self.source.duration = _timecode(60.866667)
        self.extraction(60.8)
        with self.video.extract_video_frames(Path("overrun.mp4")) as frames:
            self.assertEqual(frames[-1].time, 60.8)
            self.assertEqual(frames[-1].scene_start, 60.8)
        self.assertEqual(sum(command[0] == "ffprobe" for command in self.calls), 1)

    def test_corrected_samples_are_not_duplicated(self):
        """複数の候補が同じ最終フレームに補正されても一件だけ返す。"""
        self.scenes((0, 10))
        self.extraction(2.0)
        with self.video.extract_video_frames(Path("short.mp4")) as frames:
            self.assertEqual([frame.time for frame in frames], [2.0])
        self.assertEqual(sum(command[0] == "ffprobe" for command in self.calls), 1)
        self.assertEqual(sum(command[0] == "ffmpeg" for command in self.calls), 2)

    def test_single_frame_at_zero_is_usable(self):
        """最終フレームが0秒の一枚動画も、空の動画として扱わない。"""
        self.scenes((0, 1))
        self.source.duration = _timecode(1)
        self.extraction(0.0)
        with self.video.extract_video_frames(Path("single-frame.mp4")) as frames:
            self.assertEqual([frame.time for frame in frames], [0.0])

    def test_nonzero_start_and_submillisecond_last_frame(self):
        """開始時刻を除き、ミリ秒への丸めで末尾を超えないことを確認する。"""
        self.scenes((0, 6))
        self.extraction(2.333333, origin=10.0)
        with self.video.extract_video_frames(Path("offset.mp4")) as frames:
            self.assertEqual(len(frames), 1)
            self.assertLessEqual(frames[0].time, 2.333333)
            self.assertGreater(frames[0].time, 2.333)

    def test_decoder_failure_is_not_hidden(self):
        """FFmpeg自体の異常終了は、末尾の時刻差として扱わない。"""
        self.scenes((0, 8))
        self.extraction(8, fail=True)
        with self.assertRaisesRegex(RuntimeError, "decoder failure"):
            with self.video.extract_video_frames(Path("broken.mp4")):
                pass
        self.assertFalse(any(command[0] == "ffprobe" for command in self.calls))

    def test_empty_output_inside_valid_range_is_an_error(self):
        """実フレームの範囲内で画像が出ない場合はエラーを保持する。"""
        self.scenes((0, 8))
        self.extraction(8)
        with patch.object(self.video, "_write_frame", return_value=SimpleNamespace(returncode=0, stderr="")):
            with self.assertRaisesRegex(RuntimeError, "フレーム画像が出力されませんでした"):
                with self.video.extract_video_frames(Path("decode-gap.mp4")):
                    pass

    def test_single_frame_failure_is_skipped(self):
        """1枚だけ切り出せない場合は、その時刻を飛ばして残りのフレームで登録する。"""
        self.scenes((0, 8))
        self.source.duration = _timecode(8)
        self.extraction(8)

        def write(video_path, frame_path, time):
            """4秒の位置だけ画像を出さない切り出しを代替する。"""
            if abs(time - 4.0) > 0.001:
                Path(frame_path).write_bytes(b"test-image")
            return SimpleNamespace(returncode=0, stderr="")

        with patch.object(self.video, "_write_frame", side_effect=write):
            with self.video.extract_video_frames(Path("partial.mp4")) as frames:
                self.assertEqual([frame.time for frame in frames], [2.5, 7.5])

    def test_video_without_decodable_frames_is_an_error(self):
        """復号できる映像がない動画を登録成功にしない。"""
        self.scenes((0, 8))
        self.extraction(None)
        with self.assertRaisesRegex(RuntimeError, "復号可能なフレームがありません"):
            with self.video.extract_video_frames(Path("empty.mp4")):
                pass

    def test_undetected_range_is_sampled(self):
        """シーン検出が先頭1フレームで止まっても、残りの範囲を5秒間隔で抽出する。"""
        self.scenes((0, 0.033))
        self.source.duration = _timecode(20.0)
        self.extraction(20.0)
        with self.video.extract_video_frames(Path("undecoded.mp4")) as frames:
            times = [frame.time for frame in frames]
        self.assertEqual(times[0], 0.017)
        self.assertGreaterEqual(len(times), 5)
        self.assertGreater(times[-1], 15.0)

    def test_scene_gaps_are_filled(self):
        """先頭・途中・末尾の未検出範囲をシーンとして補う。"""
        self.assertEqual(
            self.video._fill_scene_gaps([(2.0, 4.0), (6.0, 8.0)], 10.0),
            [(0.0, 2.0), (2.0, 4.0), (4.0, 6.0), (6.0, 8.0), (8.0, 10.0)],
        )
        self.assertEqual(self.video._fill_scene_gaps([], 5.0), [(0.0, 5.0)])
        self.assertEqual(self.video._fill_scene_gaps([], 0.0), [])

    def test_batch_frames_are_used_without_per_frame_ffmpeg(self):
        """一括切り出しで揃ったフレームを使い、1枚ずつのFFmpegを起動しない。"""
        self.scenes((0, 8))
        self.source.duration = _timecode(8)
        self.extraction(8)

        def write_once(video_path, times, fps, directory):
            """要求された時刻ごとに画像を作る。"""
            result = {}
            for index, time in enumerate(sorted(set(times))):
                path = Path(directory) / f"batch_{index}.jpg"
                path.write_bytes(b"image")
                result[f"{time:.3f}"] = path
            return result

        self.batch.side_effect = write_once
        with self.video.extract_video_frames(Path("normal.mp4")) as frames:
            self.assertEqual([frame.time for frame in frames], [2.5, 4.0, 7.5])
            self.assertTrue(all(frame.path.is_file() for frame in frames))
        self.assertEqual(self.calls, [])

    def test_write_once_picks_nearest_frame_and_removes_extras(self):
        """一括切り出しは、時刻ごとに最も近い1枚を選び、余った画像を消す。"""
        directory = self.root / "once"
        directory.mkdir()

        def run(command, **kwargs):
            """showinfoの時刻を出力し、画像を3枚書き出すFFmpegを代替する。"""
            pattern = command[-1]
            for index in (1, 2, 3):
                Path(pattern.replace("%06d", f"{index:06d}")).write_bytes(b"image")
            stderr = "\n".join(
                f"[Parsed_showinfo_1 @ 0x1] n:{n} pts:{n} pts_time:{t}"
                for n, t in enumerate((0.98, 1.01, 3.0))
            )
            return subprocess.CompletedProcess(command, 0, "", stderr)

        with patch.object(self.video.subprocess, "run", side_effect=run):
            result = self.real_write_once(Path("v.mp4"), [2.0, 4.0], 10.0, directory)
        self.assertEqual(sorted(result), ["2.000", "4.000"])
        self.assertEqual(result["2.000"].name, "batch_0000_000002.jpg")
        self.assertEqual(result["4.000"].name, "batch_0000_000003.jpg")
        self.assertEqual(sorted(path.name for path in directory.iterdir()),
                         ["batch_0000_000002.jpg", "batch_0000_000003.jpg"])

    def test_write_once_failure_falls_back_to_empty(self):
        """一括切り出しのFFmpegが失敗したら何も返さず、途中の画像も残さない。"""
        directory = self.root / "failed"
        directory.mkdir()

        def run(command, **kwargs):
            """画像を1枚書いてから異常終了するFFmpegを代替する。"""
            Path(command[-1].replace("%06d", "000001")).write_bytes(b"image")
            return subprocess.CompletedProcess(command, 1, "", "error")

        with patch.object(self.video.subprocess, "run", side_effect=run):
            self.assertEqual(self.real_write_once(Path("v.mp4"), [1.0], 10.0, directory), {})
        self.assertEqual(list(directory.iterdir()), [])

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "numpyがない環境ではWSLで確認する")
    def test_scenes_are_detected_from_ffmpeg_pipe(self):
        """FFmpegのパイプから受け取ったフレームで場面を検出し、長さで区切る。"""
        import io

        size = self.video.DETECT_WIDTH * self.video.DETECT_HEIGHT * 3
        raw = b"\x00" * size * 15 + b"\x01" * size * 15

        class FakeDetector:
            """明るさが変わった最初のフレームを切り替わりとして返す。"""

            def __init__(self, threshold):
                """切り替わりを1回だけ返すための状態を持つ。"""
                self.cut = False

            def process_frame(self, timecode, frame):
                """フレームが変わった時刻を返す。"""
                if frame.max() > 0 and not self.cut:
                    self.cut = True
                    return [timecode]
                return []

            def post_process(self, timecode):
                """終了時の追加の切り替わりはない。"""
                return []

        process = SimpleNamespace(
            stdout=io.BytesIO(raw), stderr=io.BytesIO(b""), wait=Mock(return_value=0),
        )
        with patch.object(self.video, "_probe_video", return_value=(30.0, 3.0)), patch.object(
            self.video.subprocess, "Popen", return_value=process
        ) as popen, patch.object(self.video, "ContentDetector", FakeDetector), patch.object(
            self.video, "video_decode_settings", return_value={"effective": 12}
        ):
            scenes, duration, fps = self.real_detect(Path("v.mp4"), for_index=True)
        self.assertEqual((scenes, duration, fps), ([(0.0, 1.5), (1.5, 3.0)], 3.0, 30.0))
        command = popen.call_args.args[0]
        self.assertEqual(command[command.index("-threads") + 1], "12")
        self.assertEqual(command[command.index("-filter_threads") + 1], "1")

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "numpyがない環境ではWSLで確認する")
    def test_scene_detection_does_not_hang_on_error_output(self):
        """エラー出力を大量に出したまま止まるFFmpegでも詰まらず、時間の上限で止めてエラーにする。"""
        real_popen = subprocess.Popen

        def flooding_ffmpeg(command, **kwargs):
            """パイプの容量（64KB）を超えるエラー出力を書いてから、終わらずに待ち続ける代わりのFFmpeg。"""
            script = "import sys, time; sys.stderr.write('x' * 300000); sys.stderr.flush(); time.sleep(60)"
            return real_popen([sys.executable, "-c", script], **kwargs)

        with patch.object(self.video, "_probe_video", return_value=(30.0, 0.5)), patch.object(
            self.video, "DETECT_TIMEOUT_MIN", 2
        ), patch.object(self.video.subprocess, "Popen", side_effect=flooding_ffmpeg):
            with self.assertRaisesRegex(RuntimeError, "時間内に終わりませんでした"):
                self.real_detect(Path("v.mp4"))

    def test_phantom_trailing_scene_does_not_get_an_earlier_frame(self):
        """実際の末尾より後にあるシーンへ、別シーンの画像を割り当てない。"""
        self.scenes((0, 2), (2, 3))
        self.extraction(1.0)
        with self.video.extract_video_frames(Path("trailing-scene.mp4")) as frames:
            self.assertEqual(len(frames), 1)
            self.assertEqual(frames[0].scene_start, 0)
            self.assertEqual(frames[0].time, 1.0)


if __name__ == "__main__":
    unittest.main()
