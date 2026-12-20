"""ファイル台帳の差分更新・動画の取り出し・場面検出結果の保存を確認する。"""

import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

# 定数: 対象実装とテスト用一時領域の基準。
RAG_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAG_ROOT / "src"))

from file_manager import ledger  # noqa: E402


class LedgerTests(unittest.TestCase):
    """変わっていないファイルは調べ直さず、変わったものと消えたものだけ反映することを確認する。"""

    def setUp(self):
        """一時フォルダーと台帳、動画情報の代替を用意する。"""
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=RAG_ROOT / "output")))
        self.folder = self.root / "data"
        (self.folder / "sub").mkdir(parents=True)
        (self.folder / "long.mp4").write_bytes(b"long")
        (self.folder / "sub" / "short.mkv").write_bytes(b"short")
        (self.folder / "photo.jpg").write_bytes(b"jpg")
        self.connection = ledger.connect(self.root / "ledger.sqlite3")
        self.addCleanup(self.connection.close)
        self.probed = []
        self.durations = {"long.mp4": 1200.0, "short.mkv": 300.0}

    def probe(self, path):
        """ffprobeの代わりに、名前ごとの長さを返す。"""
        self.probed.append(path.name)
        if path.name in self.durations:
            return {"duration": self.durations[path.name], "fps": 30.0, "width": 1920, "height": 1080,
                    "codec": "h264", "error": None}
        return {"error": "映像ストリームがありません"}

    def update(self, full=False):
        """台帳を更新して集計を返す。"""
        return ledger.update_ledger(
            self.connection, [self.folder], probe=self.probe, progress=lambda text: None, full=full
        )

    def paths(self):
        """台帳に記録したファイルのパスを返す。"""
        return {row[0] for row in self.connection.execute("SELECT path FROM files")}

    def touch_dir(self, directory):
        """フォルダーの更新日時を確実に変える（時刻の粒度に左右されないよう明示する）。"""
        os.utime(directory, ns=(1, directory.stat().st_mtime_ns + 1_000_000_000))

    def test_commits_often_and_yields_to_other_writers(self):
        """確定の間隔を0にすると、書き込みのたびに確定してpauseを呼び、その間は別の接続から書き込める。"""
        other = sqlite3.connect(self.root / "ledger.sqlite3", timeout=0)
        self.addCleanup(other.close)
        writes = []

        def pause():
            # 同期が確定した合間なら、他の接続がロックを待たずに書き込める。
            other.execute("INSERT OR REPLACE INTO dirs (path, mtime_ns) VALUES ('other', ?)", (len(writes),))
            other.commit()
            writes.append(True)

        with mock.patch.object(ledger, "COMMIT_INTERVAL", 0):
            summary = ledger.update_ledger(
                self.connection, [self.folder], probe=self.probe, progress=lambda text: None, pause=pause
            )
        self.assertEqual(summary["added"], 3)
        self.assertGreaterEqual(len(writes), 5)  # ファイル3件・動画2本の書き込みごとに確定
        # 途中で止まっても次回やり直せるよう、フォルダーの記録は最後に置き換わっている。
        self.assertIn(str(self.folder), dict(self.connection.execute("SELECT path, mtime_ns FROM dirs")))

    def test_first_update_records_all_files_and_probes_videos(self):
        """初回は全ファイルを記録し、動画だけ調べる。"""
        summary = self.update()
        self.assertEqual(summary["files"], 3)
        self.assertEqual(summary["added"], 3)
        self.assertEqual(sorted(self.probed), ["long.mp4", "short.mkv"])
        kinds = dict(self.connection.execute("SELECT path, kind FROM files"))
        self.assertEqual(kinds[str(self.folder / "photo.jpg")], "image")

    def test_unchanged_files_are_not_probed_again(self):
        """2回目はサイズと更新日時が同じ動画を調べ直さない。"""
        self.update()
        self.probed.clear()
        summary = self.update()
        self.assertEqual(self.probed, [])
        self.assertEqual((summary["added"], summary["changed"], summary["removed"]), (0, 0, 0))

    def test_changed_and_removed_files_are_reflected(self):
        """全件走査では、変わった動画だけ調べ直し、消えたファイルは台帳から消す。"""
        self.update()
        self.probed.clear()
        (self.folder / "long.mp4").write_bytes(b"longer!")
        os.utime(self.folder / "long.mp4", ns=(1, 1))
        (self.folder / "photo.jpg").unlink()
        summary = self.update(full=True)
        self.assertEqual(self.probed, ["long.mp4"])
        self.assertEqual((summary["changed"], summary["removed"]), (1, 1))
        self.assertNotIn(str(self.folder / "photo.jpg"), self.paths())

    def test_first_update_is_full_scan_and_records_dirs(self):
        """フォルダーの記録がなければ全件走査し、全フォルダーを記録する。"""
        summary = self.update()
        self.assertEqual(summary["full_scans"], 1)
        dirs = {row[0] for row in self.connection.execute("SELECT path FROM dirs")}
        self.assertEqual(dirs, {str(self.folder), str(self.folder / "sub")})

    def test_unchanged_dirs_are_not_listed(self):
        """2回目は更新日時が同じフォルダーを読まない。"""
        self.update()
        summary = self.update()
        self.assertEqual((summary["full_scans"], summary["scanned_dirs"]), (0, 0))
        self.assertEqual(summary["files"], 3)

    def test_added_and_removed_files_in_changed_dir(self):
        """更新日時が変わったフォルダーだけ直下を読み、増えた動画だけ調べる。"""
        self.update()
        self.probed.clear()
        (self.folder / "sub" / "new.mp4").write_bytes(b"new")
        (self.folder / "sub" / "short.mkv").unlink()
        self.touch_dir(self.folder / "sub")
        summary = self.update()
        self.assertEqual(summary["scanned_dirs"], 1)
        self.assertEqual((summary["added"], summary["removed"]), (1, 1))
        self.assertEqual(self.probed, ["new.mp4"])
        self.assertIn(str(self.folder / "sub" / "new.mp4"), self.paths())
        self.assertNotIn(str(self.folder / "sub" / "short.mkv"), self.paths())

    def test_unreadable_new_file_is_reported_and_retried(self):
        """情報を読めなかったファイルを報告し、次回は同じフォルダーを再確認する。"""
        self.update()
        new_file = self.folder / "new.txt"
        new_file.write_text("new", encoding="utf-8")
        self.touch_dir(self.folder)
        original_stat = ledger._stat

        def stat(path):
            """対象のファイルだけ読み取り失敗を返す。"""
            return (path, PermissionError("読み取れません")) if path == new_file else original_stat(path)

        with mock.patch.object(ledger, "_stat", stat):
            summary = self.update()
        self.assertEqual(summary["errors"], [{"path": str(new_file), "error": "読み取れません"}])
        self.assertNotIn(str(new_file), self.paths())
        self.assertEqual(self.update()["added"], 1)
        self.assertIn(str(new_file), self.paths())

    def test_content_change_is_ignored_without_full(self):
        """フォルダーが変わらない中身だけの更新は、通常の更新では拾わない。"""
        self.update()
        self.probed.clear()
        (self.folder / "long.mp4").write_bytes(b"longer!")
        os.utime(self.folder / "long.mp4", ns=(1, 1))
        summary = self.update()
        self.assertEqual((summary["changed"], summary["scanned_dirs"], self.probed), (0, 0, []))

    def test_new_and_removed_subdirs(self):
        """新しいサブフォルダーは配下まで読み、消えたフォルダーは配下ごと消す。"""
        self.update()
        nested = self.folder / "new" / "deep"
        nested.mkdir(parents=True)
        (nested / "a.jpg").write_bytes(b"a")
        (self.folder / "sub" / "short.mkv").unlink()
        (self.folder / "sub").rmdir()
        self.touch_dir(self.folder)
        summary = self.update()
        self.assertEqual((summary["added"], summary["removed"]), (1, 1))
        self.assertIn(str(nested / "a.jpg"), self.paths())
        dirs = {row[0] for row in self.connection.execute("SELECT path FROM dirs")}
        self.assertEqual(dirs, {str(self.folder), str(self.folder / "new"), str(nested)})

    def test_long_videos_and_scenes(self):
        """長い動画だけ取り出し、場面検出結果はファイルが変わると使わない。"""
        self.update()
        videos = ledger.long_videos(self.connection, self.folder, 600)
        self.assertEqual([video.path.name for video in videos], ["long.mp4"])
        ledger.save_scenes(self.connection, videos[0], 35.0, [(0.0, 600.0), (600.0, 1200.0)])
        self.assertEqual(ledger.load_scenes(self.connection, videos[0], 35.0), [(0.0, 600.0), (600.0, 1200.0)])
        self.assertIsNone(ledger.load_scenes(self.connection, videos[0], 27.0))
        changed = ledger.VideoInfo(videos[0].path, videos[0].size + 1, videos[0].mtime_ns, videos[0].duration)
        self.assertIsNone(ledger.load_scenes(self.connection, changed, 35.0))

    def test_prefix_does_not_match_sibling_folder(self):
        """data と data2 のように名前の先頭が同じ別フォルダーを混ぜない。"""
        sibling = self.root / "data2"
        sibling.mkdir()
        (sibling / "other.mp4").write_bytes(b"x")
        self.durations["other.mp4"] = 1200.0
        ledger.update_ledger(self.connection, [self.folder, sibling], probe=self.probe, progress=lambda text: None)
        self.assertEqual([v.path.name for v in ledger.long_videos(self.connection, self.folder, 600)], ["long.mp4"])

    def test_record_split_replaces_original_with_segments(self):
        """分割後は元動画の記録を消し、分割ファイルを追加する。"""
        self.update()
        directory = self.folder / "long"
        directory.mkdir()
        segments = [directory / "long_001.mp4", directory / "long_002.mp4"]
        for segment in segments:
            segment.write_bytes(b"part")
        ledger.record_split(self.connection, self.folder / "long.mp4", segments)
        paths = {row[0] for row in self.connection.execute("SELECT path FROM files")}
        self.assertNotIn(str(self.folder / "long.mp4"), paths)
        self.assertTrue({str(segment) for segment in segments} <= paths)
        self.assertEqual(ledger.long_videos(self.connection, self.folder, 600), [])


if __name__ == "__main__":
    unittest.main()
