"""長い動画の分割スクリプトの、予定作成・コマンド・削除条件を確認する。"""

import importlib
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

# 定数: 対象スクリプトとテスト用一時領域の基準。
RAG_ROOT = Path(__file__).resolve().parents[1]


def _load_script():
    """ハイフン入りの名前のスクリプトをモジュールとして読み込む。"""
    spec = importlib.util.spec_from_file_location("split_long_videos", RAG_ROOT / "scripts/split-long-videos.py")
    module = importlib.util.module_from_spec(spec)
    # dataclassが型注釈を解決できるよう、実行前にモジュールとして登録する。
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class SplitVideoTests(unittest.TestCase):
    """場面の結合、飛ばし・分割不要の判定、成功時だけの削除を確認する。"""

    def setUp(self):
        """一時フォルダーと動画ファイルの代わり、場面検出の代替を用意する。"""
        self.split = _load_script()
        # 分割の中身はfile_manager.video_splitにあるので、場面検出・FFmpegの代替はそちらへ差し込む。
        self.core = importlib.import_module("file_manager.video_split")
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=RAG_ROOT / "output")))
        self.source = self.root / "movie.mp4"
        self.source.write_bytes(b"video")
        self.detected = [(0.0, 300.0), (300.0, 305.0), (305.0, 700.0)]
        self.fake_video = SimpleNamespace(
            _probe_video=lambda path: (30.0, 700.0),
            _detect_scenes=lambda path, threshold: (self.detected, 700.0, 30.0),
        )
        self.enterContext(patch.object(self.core, "_video_module", return_value=self.fake_video))

    def fake_ffmpeg(self, count, returncode=0, empty=False):
        """分割ファイルをcount本書き出すFFmpegを代替する。"""
        def run(command, **kwargs):
            """出力パターンから連番のファイルを作る。"""
            pattern = command[-1]
            for number in range(1, count + 1):
                name = pattern.replace("%03d", f"{number:03d}").replace("%%", "%")
                Path(name).write_bytes(b"" if empty else b"part")
            return subprocess.CompletedProcess(command, returncode, "", "boom" if returncode else "")
        return patch.object(self.core.subprocess, "run", side_effect=run)

    def planned(self):
        """対象の動画の分割予定を作る。"""
        return self.split.plan_video(self.split.VideoPlan(self.source, 700.0))

    def test_short_scenes_are_merged_into_previous(self):
        """10秒未満の場面は直前へ、先頭が短いときは次へ結合する。"""
        merge = self.split.merge_short_scenes
        self.assertEqual(merge([(0, 300), (300, 305), (305, 700)]), [(0, 305), (305, 700)])
        self.assertEqual(merge([(0, 3), (3, 400), (400, 700)]), [(0, 400), (400, 700)])
        self.assertEqual(merge([(0, 700)]), [(0, 700)])

    def run_main(self, *extra):
        """台帳を使ってmainを実行する（子プロセスの代わりにスレッドで動かし、差し替えを効かせる）。"""
        from concurrent.futures import ThreadPoolExecutor

        self.detect_calls = 0
        original_detect = self.fake_video._detect_scenes

        def counting_detect(path, threshold):
            """場面検出の呼び出し回数を数える。"""
            self.detect_calls += 1
            return original_detect(path, threshold)

        self.fake_video._detect_scenes = counting_detect
        ledger_path = self.root / "ledger.sqlite3"
        with patch.object(self.split, "ProcessPoolExecutor", ThreadPoolExecutor), \
                patch.object(self.split.ledger, "probe_video", self.fake_probe), \
                patch("builtins.print"):
            code = self.split.main([str(self.data), "--ledger", str(ledger_path), *extra])
        self.fake_video._detect_scenes = original_detect
        return code, self.split.ledger.connect(ledger_path)

    def fake_probe(self, path):
        """ffprobeの代わりに、名前ごとの長さを返す。"""
        durations = {"movie.mp4": 700.0, "short.mkv": 599.0}
        return {"duration": durations.get(path.name, 0.0), "fps": 30.0, "width": 640, "height": 480,
                "codec": "h264", "error": None}

    def prepare_data(self):
        """台帳で扱う、対象と対象外の動画を置いたフォルダーを作る。"""
        self.data = self.root / "data"
        (self.data / "sub").mkdir(parents=True)
        (self.data / "movie.mp4").write_bytes(b"video")
        (self.data / "sub" / "short.mkv").write_bytes(b"v")
        (self.data / "archive.zip").write_bytes(b"z")

    def test_targets_come_from_ledger_and_scenes_are_reused(self):
        """10分以上の動画だけを台帳から選び、2回目は保存済みの場面検出を使う。"""
        self.prepare_data()
        code, connection = self.run_main()
        self.addCleanup(connection.close)
        self.assertEqual(code, 0)
        self.assertEqual(self.detect_calls, 1)
        saved = [row[0] for row in connection.execute("SELECT path FROM scenes")]
        self.assertEqual(saved, [str(self.data / "movie.mp4")])
        code, connection2 = self.run_main()
        self.addCleanup(connection2.close)
        self.assertEqual(self.detect_calls, 0)

    def test_execute_updates_ledger_with_segments(self):
        """本番で分割したら、台帳の元動画を分割ファイルへ置き換える。"""
        self.prepare_data()
        source = self.data / "movie.mp4"
        with self.fake_ffmpeg(2):
            code, connection = self.run_main("--execute")
        self.addCleanup(connection.close)
        self.assertEqual(code, 0)
        self.assertFalse(source.exists())
        paths = {row[0] for row in connection.execute("SELECT path FROM files")}
        self.assertNotIn(str(source), paths)
        self.assertIn(str(self.data / "movie" / "movie_001.mp4"), paths)

    def test_existing_directory_is_skipped(self):
        """同じ名前のフォルダーが既にある動画は飛ばす。"""
        (self.root / "movie").mkdir()
        self.assertEqual(self.planned().status, "飛ばし")

    def test_single_scene_is_not_split(self):
        """結合後に1本しかない動画は分割しない。"""
        self.detected = [(0.0, 700.0)]
        self.assertEqual(self.planned().status, "分割不要")

    def test_command_copies_video_and_audio_and_escapes_percent(self):
        """再エンコードなし・映像と音声だけで、名前の % をエスケープする。"""
        plan = self.split.VideoPlan(self.root / "50%off.mp4", 700.0, scenes=[(0, 305), (305, 700)])
        command = self.split.split_command(plan, self.root / "50%off")
        self.assertIn("copy", command)
        self.assertEqual(command[command.index("-segment_times") + 1], "305.000")
        self.assertTrue(command[-1].endswith("50%%off_%03d.mp4"))
        # フォルダー名の % もエスケープする（エスケープ漏れがあると書式として解釈される）。
        self.assertNotIn("50%off", command[-1])
        self.assertIn(str(self.root / "50%off").replace("%", "%%"), command[-1])
        maps = [command[index + 1] for index, value in enumerate(command) if value == "-map"]
        self.assertEqual(maps, ["0:v:0", "0:a?"])
        self.assertEqual(command[command.index("-map_chapters") + 1], "-1")

    def test_success_deletes_original(self):
        """予定どおりの本数が空でなく揃ったときだけ元動画を削除する。"""
        plan = self.planned()
        with self.fake_ffmpeg(2):
            result = self.split.split_video(plan)
        self.assertEqual(result.status, "完了")
        self.assertFalse(self.source.exists())
        self.assertEqual(sorted(p.name for p in (self.root / "movie").iterdir()), ["movie_001.mp4", "movie_002.mp4"])

    def test_failures_keep_original_and_directory(self):
        """異常終了・本数不足・空ファイルでは、元動画も作りかけのフォルダーも残す。"""
        for options in ({"count": 2, "returncode": 1}, {"count": 1}, {"count": 2, "empty": True}):
            with self.subTest(options=options):
                plan = self.planned()
                with self.fake_ffmpeg(**options):
                    result = self.split.split_video(plan)
                self.assertEqual(result.status, "失敗")
                self.assertTrue(self.source.exists())
                self.assertTrue((self.root / "movie").is_dir())
                for path in (self.root / "movie").iterdir():
                    path.unlink()
                (self.root / "movie").rmdir()

    def test_dry_run_changes_nothing(self):
        """確認だけモードではFFmpegの分割も削除も行わない。"""
        with patch.object(self.core.subprocess, "run") as run:
            result = self.split.process((self.split.VideoPlan(self.source, 700.0), False))
        run.assert_not_called()
        self.assertEqual(result.status, "分割予定")
        self.assertTrue(self.source.exists())
        self.assertFalse((self.root / "movie").exists())


if __name__ == "__main__":
    unittest.main()
