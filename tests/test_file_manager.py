"""共有フォルダーファイルマネージャーの台帳からの一覧・削除・コピー・リネームと保護を確認する。"""

import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import unittest
from pathlib import Path
from unittest.mock import patch

# 定数: 対象実装の場所。
RAG_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAG_ROOT))
sys.path.insert(0, str(RAG_ROOT / "src"))

from file_manager import server as explorer  # noqa: E402
from file_manager import ledger  # noqa: E402


class ExplorerTests(unittest.TestCase):
    """一覧は台帳から作り、操作は実ファイルと台帳の両方へ反映することを確認する。"""

    def setUp(self):
        """2つの共有フォルダーと外部フォルダーを用意し、update-ledger.pyと同じ処理で台帳を作る。"""
        base = Path(self.enterContext(tempfile.TemporaryDirectory(dir=RAG_ROOT / "output")))
        self.share_a = base / "share_a"
        self.share_b = base / "share_b"
        self.outside = base / "outside"
        for folder in (self.share_a, self.share_b, self.outside):
            folder.mkdir()
        (self.share_a / "sub" / "deep").mkdir(parents=True)
        (self.share_a / "sub" / "photo.jpg").write_bytes(b"jpg")
        (self.share_a / "sub" / "deep" / "clip.mp4").write_bytes(b"mp4")
        (self.share_a / "memo.txt").write_text("memo", encoding="utf-8")
        (self.outside / "secret.txt").write_text("secret", encoding="utf-8")
        self.roots = [self.share_a, self.share_b]
        self.ledger_path = base / "ledger.sqlite3"
        self.connection = ledger.connect(self.ledger_path)
        self.addCleanup(self.connection.close)
        ledger.update_ledger(
            self.connection, self.roots, probe=lambda path: {"duration": 12.0}, progress=lambda text: None
        )
        self.connection.execute(
            "INSERT INTO scenes (path, threshold, size, mtime_ns, scenes_json) "
            "SELECT path, 0.3, size, mtime_ns, '[[0, 1]]' FROM videos"
        )
        self.connection.commit()

    def paths(self, table: str) -> set[str]:
        """台帳のテーブルに入っているパスを返す。"""
        return {row[0] for row in self.connection.execute(f"SELECT path FROM {table}")}

    def test_root_lists_shares(self):
        """ルートには共有フォルダーだけが並ぶ。"""
        data = explorer.list_directory(self.roots, self.connection, "")
        self.assertEqual([entry["name"] for entry in data["entries"]], ["share_a", "share_b"])
        self.assertTrue(all(entry["is_root"] for entry in data["entries"]))
        self.assertEqual([entry["has_subfolders"] for entry in data["entries"]], [True, False])

    def test_ui_language_uses_japanese_by_default_and_loads_complete_catalogs(self):
        """Cookieによる切り替えと、全言語で辞書の差し込み位置が一致することを確認する。"""
        self.assertEqual(explorer.read_ui_language(""), explorer.read_ui_language("nook-language=../en"))
        self.assertIn(b'NOOK_LOCALE = "ja"', explorer.read_ui_language(""))
        self.assertEqual(len(explorer.UI_LANGUAGES), 12)
        baseline = None
        for language in explorer.UI_LANGUAGES[1:]:
            with self.subTest(language=language):
                script = explorer.read_ui_language(f"nook-language={language}").decode("utf-8")
                self.assertIn(f'NOOK_LOCALE = "{language}"', script)
                messages = json.loads(script.split("NOOK_MESSAGES = ", 1)[1].rstrip().removesuffix(";"))
                self.assertIn("表示言語", messages)
                if baseline is None:
                    baseline = messages.keys()
                self.assertEqual(messages.keys(), baseline)
                for original, translated in messages.items():
                    self.assertTrue(translated)
                    self.assertEqual(sorted(re.findall(r"\{\{\d+\}\}", original)),
                                     sorted(re.findall(r"\{\{\d+\}\}", translated)))
    def test_list_comes_from_ledger(self):
        """一覧は台帳の内容で、台帳にないファイルは出ない。"""
        (self.share_a / "unindexed.txt").write_text("new", encoding="utf-8")
        data = explorer.list_directory(self.roots, self.connection, "0")
        names = {entry["name"]: entry for entry in data["entries"]}
        self.assertEqual(set(names), {"sub", "memo.txt"})
        self.assertTrue(names["sub"]["is_dir"])
        self.assertTrue(names["sub"]["has_subfolders"])
        self.assertEqual(names["memo.txt"]["kind"], "TXT")
        self.assertEqual(names["memo.txt"]["size"], 4)
        sub = explorer.list_directory(self.roots, self.connection, "0/sub")
        self.assertEqual({entry["name"] for entry in sub["entries"]}, {"deep", "photo.jpg"})
        self.assertFalse(next(entry for entry in sub["entries"] if entry["name"] == "deep")["has_subfolders"])

    def test_empty_share_and_missing_folder(self):
        """ファイルのない共有フォルダーは空一覧、台帳にないフォルダーは見つからない扱い。"""
        self.assertEqual(explorer.list_directory(self.roots, self.connection, "1")["entries"], [])
        with self.assertRaises(explorer.ExplorerError):
            explorer.list_directory(self.roots, self.connection, "0/nothing")

    def test_rejects_parent_traversal(self):
        """..を含むパスは拒否する。"""
        with self.assertRaises(explorer.ExplorerError):
            explorer.list_directory(self.roots, self.connection, "0/../outside")

    def test_rejects_symlink_escape(self):
        """共有フォルダー外を指すリンクの中は開けない。"""
        try:
            (self.share_a / "link").symlink_to(self.outside, target_is_directory=True)
        except OSError:
            self.skipTest("シンボリックリンクを作成できない環境")
        with self.assertRaises(explorer.ExplorerError):
            explorer.resolve_target(self.roots, "0/link/secret.txt")

    def test_delete_updates_ledger(self):
        """削除すると実ファイルと台帳（files・videos・scenes）の両方から消える。"""
        results = explorer.delete_entries(self.roots, self.connection, ["0/memo.txt", "0/sub"])
        self.assertTrue(all(result["ok"] for result in results))
        self.assertFalse((self.share_a / "memo.txt").exists())
        self.assertFalse((self.share_a / "sub").exists())
        for table in explorer.LEDGER_TABLES:
            # フォルダーの記録は共有フォルダー自身の分だけ残る。
            expected = {str(root) for root in self.roots} if table == "dirs" else set()
            self.assertEqual(self.paths(table), expected)

    def sync_duplicate_fixtures(self):
        """同一ファイル検索用に作ったファイルを台帳へ同期する。"""
        ledger.update_ledger(
            self.connection, self.roots, probe=lambda path: {"duration": 12.0}, progress=lambda text: None, full=True,
        )

    def test_duplicate_deletion_keeps_oldest_with_filename_tiebreak(self):
        """同時刻なら名前順で最初の1件を残し、配下の完全一致を台帳と実体から消す。"""
        old, tied, recent, different = (self.share_a / name for name in ("b.txt", "c.txt", "a.txt", "d.txt"))
        for file, content, time in (
            (old, b"same", 1_700_000_000), (tied, b"same", 1_700_000_000),
            (recent, b"same", 1_700_000_010), (different, b"diff", 1_700_000_010),
        ):
            file.write_bytes(content)
            os.utime(file, (time, time))
        nested = self.share_a / "sub" / "nested.txt"
        nested.write_bytes(b"same")
        os.utime(nested, (1_700_000_020, 1_700_000_020))
        self.sync_duplicate_fixtures()

        # ハッシュが衝突してもバイト照合で異なる内容を除外する。
        with patch.object(explorer, "_duplicate_file_digest", return_value=b"same-digest"):
            preview = explorer.preview_duplicate_files(self.roots, self.connection, "0")
        self.assertEqual(preview["groups"], [["b.txt", "c.txt", "a.txt", "sub/nested.txt"]])
        self.assertTrue(all(file.exists() for file in (old, tied, recent, different, nested)))

        results = explorer.delete_duplicate_files(self.roots, self.connection, preview["token"])
        self.assertEqual(results, [{"path": path, "ok": True} for path in ("0/c.txt", "0/a.txt", "0/sub/nested.txt")])
        self.assertTrue(all(file.exists() for file in (old, different)))
        self.assertTrue(all(not file.exists() and str(file) not in self.paths("files") for file in (tied, recent, nested)))
        with self.assertRaises(explorer.ExplorerError):
            explorer.delete_duplicate_files(self.roots, self.connection, preview["token"])

    def test_duplicate_deletion_compares_across_subfolders(self):
        """同じファイル名でも別々の相対パスで表示し、選んだフォルダーの外は対象にしない。"""
        scope = self.share_a / "sub"
        (scope / "branch").mkdir()
        (scope / "deep" / ".thumb").mkdir()
        keep = scope / "deep" / "same.txt"
        remove = scope / "branch" / "same.txt"
        thumb = scope / "deep" / ".thumb" / "same.txt"
        outside = self.share_a / "same.txt"
        for index, file in enumerate((outside, thumb, keep, remove)):
            file.write_bytes(b"duplicate")
            timestamp = 1_700_000_000 + index
            os.utime(file, (timestamp, timestamp))
        self.sync_duplicate_fixtures()
        preview = explorer.preview_duplicate_files(self.roots, self.connection, "0/sub")
        self.assertEqual(preview["groups"], [["deep/same.txt", "branch/same.txt"]])

        results = explorer.delete_duplicate_files(self.roots, self.connection, preview["token"])
        self.assertEqual(results, [{"path": "0/sub/branch/same.txt", "ok": True}])
        self.assertTrue(all(file.exists() for file in (outside, thumb, keep)))
        self.assertFalse(remove.exists())

    def test_duplicate_deletion_excludes_ds_store_at_every_depth(self):
        """同じ内容の通常ファイルがあっても、全階層の.DS_Storeを候補から除外する。"""
        folder = self.share_a / "sub"
        protected = [self.share_a / ".DS_Store", folder / "deep" / ".ds_store"]
        keep = self.share_a / "old.txt"
        remove = folder / "new.txt"
        for index, file in enumerate([*protected, keep, remove]):
            file.write_bytes(b"duplicate")
            timestamp = 1_700_000_000 + index
            os.utime(file, (timestamp, timestamp))
        self.sync_duplicate_fixtures()

        # 除外前の候補が渡っても、削除を実行しない。
        with patch.object(explorer, "_DS_STORE_NAME", ""):
            previous = explorer.preview_duplicate_files(self.roots, self.connection, "0")
        blocked = explorer.delete_duplicate_files(self.roots, self.connection, previous["token"])
        self.assertEqual(len(blocked), 3)
        self.assertFalse(any(result["ok"] for result in blocked))
        self.assertTrue(all(file.exists() for file in [*protected, keep, remove]))

        preview = explorer.preview_duplicate_files(self.roots, self.connection, "0")
        self.assertEqual(preview["groups"], [["old.txt", "sub/new.txt"]])
        results = explorer.delete_duplicate_files(self.roots, self.connection, preview["token"])
        self.assertEqual(results, [{"path": "0/sub/new.txt", "ok": True}])
        self.assertTrue(all(file.exists() for file in [*protected, keep]))
        self.assertFalse(remove.exists())

    def test_duplicate_deletion_respects_selection_across_shares(self):
        """選択とその配下だけで比較し、未選択のルートでは全共有を比較する。"""
        (self.share_b / "branch" / "deep").mkdir(parents=True)
        outside = self.share_a / "unselected.txt"
        keep = self.share_a / "sub" / "first.txt"
        remove = self.share_b / "branch" / "deep" / "second.txt"
        other_share_outside = self.share_b / "unselected.txt"
        for index, file in enumerate((outside, keep, other_share_outside, remove)):
            file.write_bytes(b"duplicate")
            timestamp = 1_700_000_000 + index
            os.utime(file, (timestamp, timestamp))

        self.sync_duplicate_fixtures()
        all_shares = explorer.preview_duplicate_files(self.roots, self.connection, "", [])
        self.assertEqual(all_shares["groups"], [[
            "0/unselected.txt", "0/sub/first.txt", "1/unselected.txt", "1/branch/deep/second.txt",
        ]])
        selected = ["0/sub/first.txt", "1/branch", "1/branch/deep/second.txt", "1/branch/deep"]
        preview = explorer.preview_duplicate_files(self.roots, self.connection, "0", selected)
        self.assertEqual(preview["groups"], [["0/sub/first.txt", "1/branch/deep/second.txt"]])

        results = explorer.delete_duplicate_files(self.roots, self.connection, preview["token"])
        self.assertEqual(results, [{"path": "1/branch/deep/second.txt", "ok": True}])
        self.assertFalse(remove.exists())
        self.assertTrue(all(file.exists() for file in (outside, keep, other_share_outside)))

    def test_duplicate_deletion_counts_overlapping_shares_once(self):
        """共有ルートとその配下が別の共有として設定されても、同じ実ファイルは1件だけ数える。"""
        nested = self.share_a / "sub"
        file = nested / "single.txt"
        file.write_bytes(b"single")
        self.sync_duplicate_fixtures()
        preview = explorer.preview_duplicate_files([self.share_a, nested], self.connection, "", [])
        self.assertEqual(preview, {"token": "", "groups": []})
        self.assertTrue(file.exists())

    def test_duplicate_deletion_rejects_file_as_folder_scope(self):
        """未選択時の検索先や共有ルートは、通常ファイルを指すと拒否する。"""
        file = self.share_a / "memo.txt"
        with self.assertRaises(explorer.ExplorerError):
            explorer.preview_duplicate_files(self.roots, self.connection, "0/memo.txt", [])
        with self.assertRaises(explorer.ExplorerError):
            explorer.preview_duplicate_files([file], self.connection, "", ["0"])

    def test_duplicate_deletion_skips_a_redirected_subfolder(self):
        """検索中はリンク先をたどらず、確認後にリンクへ差し替わったフォルダーも削除しない。"""
        scope = self.share_a / "sub"
        outside = self.share_a / "other"
        outside.mkdir()
        alias = scope / "alias"
        keep = scope / "a.txt"
        remove = scope / "deep" / "b.txt"
        redirected = outside / "b.txt"
        for file in (keep, remove, redirected):
            file.write_bytes(b"duplicate")
            os.utime(file, (1_700_000_000, 1_700_000_000))
        try:
            alias.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("シンボリックリンクを作成できない環境")
        self.sync_duplicate_fixtures()
        preview = explorer.preview_duplicate_files(self.roots, self.connection, "0/sub")
        self.assertEqual(preview["groups"], [["a.txt", "deep/b.txt"]])
        remove.parent.rename(scope / "moved")
        remove.parent.symlink_to(outside, target_is_directory=True)

        results = explorer.delete_duplicate_files(self.roots, self.connection, preview["token"])
        self.assertEqual([(result["path"], result["ok"]) for result in results], [("0/sub/deep/b.txt", False)])
        self.assertTrue(redirected.exists())
        self.assertTrue((scope / "moved" / "b.txt").exists())

    def test_duplicate_deletion_skips_a_changed_group(self):
        """プレビュー後に保持ファイルが変わった組を飛ばし、変化のない組だけを削除する。"""
        files = [self.share_b / f"{index}.txt" for index in range(4)]
        for index, file in enumerate(files):
            file.write_bytes(b"one" if index < 2 else b"two")
            os.utime(file, (1_700_000_000, 1_700_000_000 + index))
        self.sync_duplicate_fixtures()
        preview = explorer.preview_duplicate_files(self.roots, self.connection, "1")
        files[0].write_bytes(b"updated")

        results = explorer.delete_duplicate_files(self.roots, self.connection, preview["token"])
        self.assertEqual({result["path"]: result["ok"] for result in results}, {"1/1.txt": False, "1/3.txt": True})
        self.assertTrue(all(file.exists() for file in files[:3]))
        self.assertFalse(files[3].exists())

    def test_duplicate_deletion_handles_hardlinks(self):
        """削除によってctimeが変わるハードリンクの組も、1件を残して削除する。"""
        kept = self.share_b / "a.txt"
        kept.write_bytes(b"same")
        links = [self.share_b / name for name in ("b.txt", "c.txt")]
        for link in links:
            os.link(kept, link)
        self.sync_duplicate_fixtures()
        preview = explorer.preview_duplicate_files(self.roots, self.connection, "1")
        self.assertEqual(preview["groups"], [["a.txt", "b.txt", "c.txt"]])

        results = explorer.delete_duplicate_files(self.roots, self.connection, preview["token"])
        self.assertTrue(all(result["ok"] for result in results))
        self.assertTrue(kept.exists())
        self.assertTrue(all(not link.exists() for link in links))

    def test_duplicate_search_reads_real_sizes_only_for_ledger_candidates(self):
        """台帳でサイズが一意なら実ファイルを参照せず、候補のサイズ変更も照合前に見つける。"""
        kept, duplicate, changed, unique, missing, unindexed = [
            self.share_b / f"{name}.txt" for name in ("a", "b", "changed", "unique", "missing", "unindexed")
        ]
        for file in (kept, duplicate, changed, missing):
            file.write_bytes(b"same")
            os.utime(file, (1_700_000_000, 1_700_000_000))
        unique.write_bytes(b"unique size")
        self.sync_duplicate_fixtures()
        changed.write_bytes(b"larger file")
        missing.unlink()
        unindexed.write_bytes(b"same")
        progress = []

        with (
            patch.object(Path, "lstat", autospec=True, side_effect=Path.lstat) as stats,
            patch.object(explorer, "_open_duplicate_file", wraps=explorer._open_duplicate_file) as opened,
        ):
            preview = explorer.preview_duplicate_files(
                self.roots, self.connection, "1", report_progress=lambda *step: progress.append(step),
            )
        self.assertEqual(preview["groups"], [["a.txt", "b.txt"]])
        stat_paths = {call.args[0] for call in stats.call_args_list}
        self.assertTrue({kept, duplicate, changed, missing}.issubset(stat_paths))
        self.assertTrue({unique, unindexed}.isdisjoint(stat_paths))
        self.assertEqual({call.args[0] for call in opened.call_args_list}, {kept, duplicate})
        self.assertEqual([step[1:] for step in progress if step[0] == "compare"], [(2, 4), (3, 4), (4, 4)])
        self.assertEqual(progress[-1], ("finish", 4, 4))

    def test_duplicate_deletion_progress_can_cancel_remaining_files(self):
        """各ファイルの結果を確定してから進捗を進め、中止後は残りの削除を行わない。"""
        files = [self.share_b / f"{name}.txt" for name in ("a", "b", "c")]
        for file in files:
            file.write_bytes(b"same")
            os.utime(file, (1_700_000_000, 1_700_000_000))
        self.sync_duplicate_fixtures()
        preview = explorer.preview_duplicate_files(self.roots, self.connection, "1")
        ticket = explorer._new_comparison()
        snapshots = []

        with self.assertRaises(explorer._ComparisonCancelled) as stopped:
            with explorer._comparison_checkpoint(ticket, check_after=False) as check:
                reporter = explorer._comparison_reporter(ticket)

                def cancel_after_first_file(stage, done, total):
                    """1件目を確定した時点の進捗を取得し、中止を要求する。"""
                    reporter(stage, done, total)
                    snapshots.append(explorer._comparison_progress(ticket))
                    if done == 1:
                        explorer._cancel_comparison(ticket)

                explorer.delete_duplicate_files(
                    self.roots, self.connection, preview["token"], check_cancelled=check,
                    report_progress=cancel_after_first_file,
                )
        self.assertEqual(snapshots, [{"stage": "delete", "done": done, "total": 2} for done in (0, 1)])
        self.assertEqual(stopped.exception.results, [{"path": "1/b.txt", "ok": True}])
        self.assertIsNone(explorer._comparison_progress(ticket))
        self.assertTrue(files[0].exists() and files[2].exists())
        self.assertFalse(files[1].exists())
        self.assertNotIn(str(files[1]), self.paths("files"))

    def test_duplicate_hash_stops_on_cancellation_and_closes_file(self):
        """ハッシュ計算を中断し、ほかの検索のIDには影響しない。"""
        path = self.share_a / "memo.txt"
        file = explorer._DuplicateFile("0/memo.txt", path, path.lstat())
        ticket = explorer._new_comparison()
        other = explorer._new_comparison()

        class StoppingStream(io.BytesIO):
            """最初のチャンクの読み込み中に中止要求を届ける。"""

            def read(self, size=-1):
                """中止しても、すでに読み込んだチャンクは呼び出し元へ返す。"""
                explorer._cancel_comparison(ticket)
                return super().read(size)

        stream = StoppingStream(b"memo")
        with explorer._comparison_checkpoint(other) as check_other:
            with self.assertRaises(explorer._ComparisonCancelled):
                with explorer._comparison_checkpoint(ticket) as check, patch.object(
                    explorer, "_open_duplicate_file", return_value=stream,
                ):
                    explorer._duplicate_file_digest(file, check)
            check_other()
        self.assertTrue(stream.closed)
        self.assertFalse(explorer._cancel_comparison(ticket))

    def test_partial_delete_keeps_ledger_in_sync(self):
        """フォルダー削除が途中で失敗しても、消えたファイルだけ台帳から外れる。"""
        original_rmtree = explorer.shutil.rmtree

        def failing_rmtree(path, *args, **kwargs):
            """1ファイルだけ消して失敗する削除の代替。"""
            (Path(path) / "photo.jpg").unlink()
            raise PermissionError(13, "Permission denied")

        explorer.shutil.rmtree = failing_rmtree
        self.addCleanup(setattr, explorer.shutil, "rmtree", original_rmtree)
        results = explorer.delete_entries(self.roots, self.connection, ["0/sub"])
        self.assertFalse(results[0]["ok"])
        files = self.paths("files")
        self.assertNotIn(str(self.share_a / "sub" / "photo.jpg"), files)
        self.assertIn(str(self.share_a / "sub" / "deep" / "clip.mp4"), files)

    def test_partial_copy_keeps_ledger_in_sync(self):
        """フォルダーのコピーが途中で失敗しても、複製できたファイルは台帳に入る。"""
        original_copytree = explorer._copy_tree_lenient

        def failing_copytree(source, target, *args, **kwargs):
            """1ファイルだけ複製して失敗するコピーの代替。"""
            Path(target).mkdir()
            (Path(target) / "photo.jpg").write_bytes(b"jpg")
            raise explorer.shutil.Error([("x", "y", "copy failed")])

        explorer._copy_tree_lenient = failing_copytree
        self.addCleanup(setattr, explorer, "_copy_tree_lenient", original_copytree)
        results = explorer.paste_entries(self.roots, self.connection, ["0/sub"], "1")
        self.assertFalse(results[0]["ok"])
        self.assertIn(str(self.share_b / "sub" / "photo.jpg"), self.paths("files"))

    def test_delete_root_is_rejected(self):
        """共有フォルダー自体は削除できず、他の項目は続けて処理する。"""
        results = explorer.delete_entries(self.roots, self.connection, ["0", "0/memo.txt"])
        self.assertFalse(results[0]["ok"])
        self.assertTrue(results[1]["ok"])
        self.assertTrue(self.share_a.is_dir())

    def test_paste_with_duplicate_name(self):
        """同名がある場合は「名前 (2)」で貼り付け、台帳にも追加する。"""
        explorer.paste_entries(self.roots, self.connection, ["0/memo.txt"], "1")
        results = explorer.paste_entries(self.roots, self.connection, ["0/memo.txt", "0/sub"], "1")
        self.assertEqual([result["name"] for result in results], ["memo (2).txt", "sub"])
        results = explorer.paste_entries(self.roots, self.connection, ["0/sub"], "1")
        self.assertEqual(results[0]["name"], "sub (2)")
        self.assertEqual((self.share_b / "sub (2)" / "photo.jpg").read_bytes(), b"jpg")
        listed = explorer.list_directory(self.roots, self.connection, "1")
        self.assertEqual(
            {entry["name"] for entry in listed["entries"]}, {"memo.txt", "memo (2).txt", "sub", "sub (2)"}
        )
        copied_clip = str(self.share_b / "sub (2)" / "deep" / "clip.mp4")
        self.assertIn(copied_clip, self.paths("videos"))
        self.assertIn(copied_clip, self.paths("scenes"))

    def test_ledger_stays_consistent_after_copy(self):
        """コピー後に台帳を更新し直しても、追加・変更・再調査が発生しない。"""
        explorer.paste_entries(self.roots, self.connection, ["0/sub"], "1")
        summary = ledger.update_ledger(
            self.connection, self.roots, probe=lambda path: {"duration": 1.0}, progress=lambda text: None
        )
        self.assertEqual((summary["added"], summary["changed"], summary["probed"]), (0, 0, 0))

    def test_paste_to_root_is_rejected(self):
        """ルート階層には貼り付けできない。"""
        with self.assertRaises(explorer.ExplorerError):
            explorer.paste_entries(self.roots, self.connection, ["0/memo.txt"], "")

    def test_paste_folder_into_itself_is_rejected(self):
        """フォルダーを自分自身の配下へは貼り付けできない。"""
        results = explorer.paste_entries(self.roots, self.connection, ["0/sub"], "0/sub")
        self.assertFalse(results[0]["ok"])
        results = explorer.paste_entries(self.roots, self.connection, ["0"], "0/sub")
        self.assertFalse(results[0]["ok"])

    def test_paste_into_same_folder(self):
        """同じフォルダーへの貼り付けは別名の複製になる。"""
        results = explorer.paste_entries(self.roots, self.connection, ["0/sub"], "0")
        self.assertEqual(results[0]["name"], "sub (2)")

    def test_dropped_files_undo_only_unchanged_files_from_same_batch(self):
        """同名の元ファイルと、追加後に編集したファイルを残して取り消す。"""
        batch = "a" * 32
        self.prepare_stars()
        state_path = self.ledger_path.with_name("rag.sqlite3")
        for name, data in (("memo.txt", b"drop"), ("edited.txt", b"first")):
            explorer.save_dropped_file(
                self.roots, self.ledger_path, "0", name, batch, io.BytesIO(data), len(data), track_rag=True,
            )
        added = self.share_a / "memo (2).txt"
        edited = self.share_a / "edited.txt"
        with explorer.closing(explorer.rag_state.connect(state_path)) as rag:
            for path in (added, edited, self.share_a / "memo.txt"):
                info = path.stat()
                rag.execute("INSERT INTO files VALUES (?, ?, ?, ?)", (str(path), "example", info.st_size, info.st_mtime_ns))
            rag.commit()
        edited.write_bytes(b"changed")
        result = explorer.undo_dropped_files(self.roots, self.connection, batch, self.stars_path, state_path)
        outcomes = {item["path"]: item["ok"] for item in result["results"]}
        self.assertEqual(outcomes, {"0/edited.txt": False, "0/memo (2).txt": True})
        self.assertEqual(result["remaining"], 1)
        self.assertEqual((self.share_a / "memo.txt").read_bytes(), b"memo")
        self.assertEqual(edited.read_bytes(), b"changed")
        self.assertFalse(added.exists())
        self.assertNotIn(str(added), self.paths("files"))
        self.assertNotIn(str(added), self.paths("rag_pending"))
        with explorer.closing(explorer.rag_state.connect(state_path)) as rag:
            self.assertEqual({row[0] for row in rag.execute("SELECT path FROM files")}, {
                str(self.share_a / "memo.txt"), str(edited),
            })

    def test_interrupted_external_drop_does_not_publish_partial_file(self):
        """受信が途中で終わったファイルを共有フォルダーや台帳に公開しない。"""
        with self.assertRaises(explorer.ExplorerError):
            explorer.save_dropped_file(
                self.roots, self.ledger_path, "0", "partial.txt", "a" * 32,
                io.BytesIO(b"short"), 100, track_rag=True,
            )
        self.assertFalse((self.share_a / "partial.txt").exists())
        self.assertNotIn(str(self.share_a / "partial.txt"), self.paths("files"))
        self.assertEqual(list((self.share_a / ".thumb").iterdir()), [])

    def test_external_drop_indexes_only_paths_from_requested_batch(self):
        """登録対象を指定バッチの対応ファイルに絞り、別の追加や既存ベクトルを扱わない。"""
        from file_manager.content_search import indexer

        for name, batch in (("added.txt", "a" * 32), ("unsupported.bin", "a" * 32), ("other.txt", "b" * 32)):
            explorer.save_dropped_file(
                self.roots, self.ledger_path, "0", name, batch, io.BytesIO(b""), 0, track_rag=True,
            )
        state_path = self.ledger_path.with_name("rag.sqlite3")
        with patch.object(indexer, "run_index", return_value={"errors": []}) as run:
            result = explorer.index_dropped_files(self.roots, self.ledger_path, state_path, "a" * 32, None)
        self.assertEqual(run.call_args.kwargs["only_paths"], {str(self.share_a / "added.txt")})
        self.assertTrue(run.call_args.kwargs["pending_only"])
        self.assertFalse(run.call_args.kwargs["purge_orphans"])
        self.assertEqual(result["added"], 2)
        self.assertEqual(result["unsupported"], 1)
        self.assertEqual(result["errors"][0]["path"], "0/added.txt")

    def test_trash_hides_folder_without_deleting_file_or_vector_until_undo(self):
        """削除マークを付けたフォルダーの実体と登録済みパスを残して、一覧と検索から隠す。"""
        self.prepare_stars()
        batch = "c" * 32
        state_path = self.ledger_path.with_name("rag.sqlite3")
        photo = self.share_a / "sub" / "photo.jpg"
        info = photo.stat()
        with explorer.closing(explorer.rag_state.connect(state_path)) as rag:
            rag.execute("INSERT INTO files VALUES (?, ?, ?, ?)", (str(photo), "old-vector", info.st_size, info.st_mtime_ns))
            rag.commit()
        self.assertTrue(explorer.mark_trash(self.roots, self.connection, ["0/sub"], batch)[0]["ok"])
        self.assertTrue(photo.is_file())
        self.assertIn(str(photo), self.paths("files"))
        trash, = explorer.trash_entries(self.roots, self.connection)
        self.assertEqual((trash["name"], trash["location"], trash["is_dir"], trash["size"]), ("sub", "0", True, None))
        with explorer.closing(explorer.open_visible_ledger(self.ledger_path)) as visible:
            self.assertNotIn("sub", [item["name"] for item in explorer.list_directory(self.roots, visible, "0")["entries"]])
            self.assertEqual(explorer.search_names(self.roots, visible, "photo", "", {})["entries"], [])
        undone = explorer.undo_file_action(self.roots, self.connection, batch, "delete", self.stars_path, state_path)
        self.assertTrue(undone["results"][0]["ok"])
        with explorer.closing(explorer.open_visible_ledger(self.ledger_path)) as visible:
            self.assertEqual([item["path"] for item in explorer.search_names(self.roots, visible, "photo", "", {})["entries"]],
                             ["0/sub/photo.jpg"])
        with explorer.closing(explorer.rag_state.connect(state_path)) as rag:
            self.assertEqual(rag.execute("SELECT content_id FROM files WHERE path = ?", (str(photo),)).fetchone(), ("old-vector",))

    def test_empty_trash_deletes_only_confirmed_unchanged_items(self):
        """確認後に増えたマークを残し、外部から編集されたファイルも保持する。"""
        self.prepare_stars()
        sub = self.share_a / "sub"
        other = self.share_a / "later.txt"
        other.write_bytes(b"later")
        explorer.mark_trash(self.roots, self.connection, ["0/sub", "0/memo.txt"], "c" * 32)
        confirmed = [item["id"] for item in explorer.trash_entries(self.roots, self.connection)]
        explorer.mark_trash(self.roots, self.connection, ["0/later.txt"], "d" * 32)
        (self.share_a / "memo.txt").write_bytes(b"changed outside Nook")
        results = explorer.empty_trash(self.roots, self.connection, confirmed, self.stars_path, None, None)
        self.assertEqual({item["path"]: item["ok"] for item in results}, {"0/sub": True, "0/memo.txt": False})
        self.assertFalse(sub.exists())
        self.assertTrue(other.exists())
        self.assertTrue((self.share_a / "memo.txt").exists())

    def test_trash_preview_and_restore_are_scoped_to_selected_marks(self):
        """ゴミ箱のIDは別の項目のプレビューに使えず、選択した項目だけを復元する。"""
        batch = "c" * 32
        paths = ["0/sub/photo.jpg", "0/memo.txt"]
        self.assertTrue(all(item["ok"] for item in explorer.mark_trash(self.roots, self.connection, paths, batch)))
        marks = {item["path"]: item["id"] for item in explorer.trash_entries(self.roots, self.connection)}
        with self.assertRaises(explorer.ExplorerError):
            explorer._require_visible(self.roots, self.connection, paths[0])
        with self.assertRaises(explorer.ExplorerError):
            explorer._require_trash_preview(self.roots, self.connection, paths[0], marks[paths[1]])
        self.assertEqual(explorer._require_trash_preview(self.roots, self.connection, paths[0], marks[paths[0]]),
                         str(self.share_a / "sub" / "photo.jpg"))
        result = explorer.restore_trash(self.roots, self.connection, [marks[paths[0]]])
        self.assertEqual(result["results"], [{"id": marks[paths[0]], "path": paths[0], "ok": True}])
        self.assertEqual(result["cleared_batches"], [])
        self.assertEqual([item["path"] for item in explorer.trash_entries(self.roots, self.connection)], [paths[1]])
        explorer._require_visible(self.roots, self.connection, paths[0])
        with self.assertRaises(explorer.ExplorerError):
            explorer._require_trash_preview(self.roots, self.connection, paths[0], marks[paths[0]])
        result = explorer.restore_trash(self.roots, self.connection, [marks[paths[1]]])
        self.assertEqual(result["cleared_batches"], [batch])

    def test_undo_copy_and_move_preserve_edited_copies_and_original_name_conflicts(self):
        """編集済みコピーと移動元にできた別ファイルを、取り消しで上書き・削除しない。"""
        self.prepare_stars()
        batch = "c" * 32
        result = explorer.paste_entries(self.roots, self.connection, ["0/memo.txt", "0/sub"], "1")
        explorer._record_transfer_undo(self.roots, self.connection, batch, "copy", "1", result)
        (self.share_b / "sub" / "deep" / "clip.mp4").write_bytes(b"edited")
        undone = explorer.undo_file_action(self.roots, self.connection, batch, "copy", self.stars_path, None)
        self.assertFalse((self.share_b / "memo.txt").exists())
        self.assertTrue((self.share_a / "memo.txt").exists())
        self.assertEqual(undone["remaining"], 1)

        batch = "d" * 32
        result = explorer.move_entries(self.roots, self.connection, ["0/memo.txt"], "1")
        explorer._record_transfer_undo(self.roots, self.connection, batch, "move", "1", result)
        (self.share_a / "memo.txt").write_bytes(b"conflict")
        undone = explorer.undo_file_action(self.roots, self.connection, batch, "move", self.stars_path, None)
        self.assertEqual(undone["remaining"], 1)
        self.assertEqual((self.share_a / "memo.txt").read_bytes(), b"conflict")
        (self.share_a / "memo.txt").unlink()
        undone = explorer.undo_file_action(self.roots, self.connection, batch, "move", self.stars_path, None)
        self.assertEqual(undone["remaining"], 0)
        self.assertEqual((self.share_a / "memo.txt").read_bytes(), b"memo")

    def test_copy_omits_trash_and_move_carries_marks(self):
        """削除済みの子は複製から除外し、元フォルダーを移動した場合はマークも移す。"""
        explorer.mark_trash(self.roots, self.connection, ["0/sub/photo.jpg"], "c" * 32)
        copied = explorer.paste_entries(self.roots, self.connection, ["0/sub"], "1")
        self.assertTrue(copied[0]["ok"])
        self.assertFalse((self.share_b / "sub" / "photo.jpg").exists())
        moved = explorer.move_entries(self.roots, self.connection, ["0/sub"], "1")
        self.assertTrue(moved[0]["ok"])
        self.assertTrue((self.share_b / "sub (2)" / "photo.jpg").exists())
        self.assertEqual([item["path"] for item in explorer.trash_entries(self.roots, self.connection)], [
            "1/sub (2)/photo.jpg",
        ])

    def test_rename_updates_ledger(self):
        """リネームは台帳のパスも置き換え、同名・不正名・共有フォルダーは拒否する。"""
        new_path = explorer.rename_entry(self.roots, self.connection, "0/sub", "renamed")
        self.assertEqual(new_path, "0/renamed")
        clip = str(self.share_a / "renamed" / "deep" / "clip.mp4")
        for table in ("files", "videos", "scenes"):
            self.assertIn(clip, self.paths(table))
        self.assertFalse(any("sub" in path.split("share_a", 1)[1] for path in self.paths("files")))
        with self.assertRaises(explorer.ExplorerError):
            explorer.rename_entry(self.roots, self.connection, "0/memo.txt", "renamed")
        with self.assertRaises(explorer.ExplorerError):
            explorer.rename_entry(self.roots, self.connection, "0/memo.txt", "a/b")
        with self.assertRaises(explorer.ExplorerError):
            explorer.rename_entry(self.roots, self.connection, "0", "x")

    def test_move_updates_ledger_stars_and_thumb(self):
        """移動は台帳・★・サムネイルを引き継ぎ、同名は別名、共有をまたぐ移動もできる。"""
        self.prepare_stars()
        thumb = self.share_a / "sub" / ".thumb" / "photo.jpg.jpg"
        thumb.parent.mkdir()
        thumb.write_bytes(b"thumb")
        (self.share_a / "photo.jpg").write_bytes(b"other")
        results = explorer.move_entries(
            self.roots, self.connection, ["0/sub/photo.jpg"], "0", self.stars_path
        )
        self.assertEqual(results[0]["name"], "photo (2).jpg")
        self.assertEqual(results[0]["new_path"], "0/photo (2).jpg")
        self.assertEqual((self.share_a / "photo (2).jpg").read_bytes(), b"jpg")
        self.assertFalse((self.share_a / "sub" / "photo.jpg").exists())
        self.assertIn(str(self.share_a / "photo (2).jpg"), self.paths("files"))
        self.assertNotIn(str(self.share_a / "sub" / "photo.jpg"), self.paths("files"))
        self.assertEqual((self.share_a / ".thumb" / "photo (2).jpg.jpg").read_bytes(), b"thumb")
        # 共有をまたいでフォルダーごと移動し、中の動画情報と★も引き継ぐ。
        results = explorer.move_entries(self.roots, self.connection, ["0/sub/deep"], "1", self.stars_path)
        self.assertTrue(results[0]["ok"], results)
        clip = str(self.share_b / "deep" / "clip.mp4")
        for table in ("files", "videos", "scenes"):
            self.assertIn(clip, self.paths(table))
        self.assertEqual(self.star_paths(), [clip])
        self.assertFalse((self.share_a / "sub" / "deep").exists())

    def test_move_across_shares_ignores_stat_permission_error(self):
        """共有をまたぐ移動で日時・属性を付けられない（EPERM）場合も、中身を移して元を消す。"""
        from unittest import mock

        def deny_stat(*args, **kwargs):
            raise PermissionError(1, "Operation not permitted")

        # 別ドライブと判定させ、名前の付け替えは呼ばれないことも確かめる。
        rename = mock.Mock(side_effect=AssertionError("別ドライブでは付け替えを使わない"))
        with mock.patch.object(explorer.shutil, "copystat", deny_stat), mock.patch.object(
            explorer, "_same_device", return_value=False
        ), mock.patch.object(explorer.os, "rename", rename):
            results = explorer.move_entries(self.roots, self.connection, ["0/sub/deep", "0/memo.txt"], "1")
        self.assertTrue(all(result["ok"] for result in results), results)
        rename.assert_not_called()
        self.assertTrue((self.share_b / "deep" / "clip.mp4").is_file())
        self.assertTrue((self.share_b / "memo.txt").is_file())
        self.assertFalse((self.share_a / "sub" / "deep").exists())
        self.assertFalse((self.share_a / "memo.txt").exists())

    def test_move_same_device_rename_failure_does_not_copy(self):
        """同じドライブで付け替えに失敗したら、コピーへ切り替えず失敗にして元を残す。"""
        from unittest import mock

        def deny_rename(*args, **kwargs):
            raise PermissionError(13, "Permission denied")

        with mock.patch.object(explorer, "_same_device", return_value=True), mock.patch.object(
            explorer.os, "rename", deny_rename
        ):
            results = explorer.move_entries(self.roots, self.connection, ["0/memo.txt"], "1")
        self.assertFalse(results[0]["ok"])
        self.assertIn("Permission denied", results[0]["error"])
        self.assertTrue((self.share_a / "memo.txt").exists())
        self.assertFalse((self.share_b / "memo.txt").exists())

    def test_move_rejects_invalid(self):
        """共有フォルダー自体・同じフォルダー内・自分自身の中への移動は失敗にする。"""
        results = explorer.move_entries(
            self.roots, self.connection, ["0", "0/memo.txt", "0/sub"], "0/sub/deep"
        )
        self.assertEqual([result["ok"] for result in results], [False, True, False])
        results = explorer.move_entries(self.roots, self.connection, ["0/sub/deep/memo.txt"], "0/sub/deep")
        self.assertFalse(results[0]["ok"])
        with self.assertRaises(explorer.ExplorerError):
            explorer.move_entries(self.roots, self.connection, ["0/sub"], "")

    def test_repair_mpegts_video(self):
        """中身がMPEG-TSの.mp4だけ修復でき、mp4へ詰め替えて同じ名前で置き換え、台帳も合わせる。"""
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpegがない環境")
        broken = self.share_a / "broken.mp4"
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=10:duration=3",
             "-c:v", "libx264", "-f", "mpegts", str(broken)],
            check=True,
        )
        ledger.update_ledger(self.connection, self.roots, probe=lambda path: {}, progress=lambda text: None)
        self.assertTrue(explorer.video_repairable(self.roots, "0/broken.mp4"))
        explorer.repair_video(self.roots, self.connection, "0/broken.mp4")
        self.assertIn("mp4", explorer._probe_format(broken)[0])
        self.assertFalse(explorer.video_repairable(self.roots, "0/broken.mp4"))
        size = self.connection.execute("SELECT size FROM files WHERE path = ?", (str(broken),)).fetchone()[0]
        self.assertEqual(size, broken.stat().st_size)
        duration = self.connection.execute("SELECT duration FROM videos WHERE path = ?", (str(broken),)).fetchone()[0]
        self.assertAlmostEqual(duration, 3.0, delta=0.5)
        # 一時ファイルは残さない。対象でないファイルは修復しない。
        self.assertEqual(list((self.share_a / ".thumb").glob(".repair-*")), [])
        with self.assertRaises(explorer.ExplorerError):
            explorer.repair_video(self.roots, self.connection, "0/broken.mp4")

    def test_repair_transcodes_unplayable_codec(self):
        """映像がブラウザで再生できない形式（MPEG-4 Part 2）の.mp4はH.264へ変換して置き換え、音声のAACはそのまま使う。"""
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpegがない環境")
        old = self.share_a / "old.mp4"
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=161x121:rate=10:duration=3",
             "-f", "lavfi", "-i", "sine=duration=3", "-c:v", "mpeg4", "-c:a", "aac", "-shortest", str(old)],
            check=True,
        )
        ledger.update_ledger(self.connection, self.roots, probe=lambda path: {}, progress=lambda text: None)
        info = explorer.video_repair_info(self.roots, "0/old.mp4")
        self.assertEqual((info["repairable"], info["kind"], info["video_codec"]), (True, "transcode", "mpeg4"))
        explorer.repair_video(self.roots, self.connection, "0/old.mp4")
        self.assertEqual(explorer._probe_codecs(old), ("h264", ["aac"]))
        self.assertFalse(explorer.video_repairable(self.roots, "0/old.mp4"))
        duration = self.connection.execute("SELECT duration FROM videos WHERE path = ?", (str(old),)).fetchone()[0]
        self.assertAlmostEqual(duration, 3.0, delta=0.5)
        self.assertEqual(list((self.share_a / ".thumb").glob(".repair-*")), [])

    def test_repair_repeated_frame_timing(self):
        """周期的・不規則な時刻の乱れを補正し、単発の停滞や検証失敗時は元の動画を保つ。"""
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg・ffprobeがない環境")
        source = self.share_a / "uneven.mp4"
        irregular = self.share_a / "one-pause.mp4"
        batch = self.share_a / "batch.mp4"
        # 60コマごとに4コマずらし、約100msの停止とその後の追いつきを再現する。
        offset = "max(0,7500-1500*mod(N,60))*between(mod(N,60),1,4)"
        # 不規則な位置で約133ms止まり、その後の短い間隔で追いつくパターンも作る。
        staggered = "+".join(
            f"max(0,9000-2250*(N-{start}))*between(N,{start},{start + 3})"
            for start in (12, 43, 92, 126, 178, 212)
        )
        for path, shift in ((source, offset), (irregular, f"{offset}*lt(N,60)"), (batch, staggered)):
            subprocess.run(
                ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=30:duration=8",
                 "-f", "lavfi", "-i", "sine=duration=8",
                 "-vf", f"settb=1/90000,setpts='PTS+{shift}'",
                 "-enc_time_base", "1:90000", "-fps_mode", "passthrough", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", str(path)],
                check=True,
            )
        ledger.update_ledger(self.connection, self.roots, probe=lambda path: {}, progress=lambda text: None)
        original = source.read_bytes()
        self.assertEqual(explorer.video_repair_info(self.roots, "0/uneven.mp4")["kind"], "retime")
        self.assertEqual(explorer.video_repair_info(self.roots, "0/batch.mp4")["kind"], "retime")
        self.assertFalse(explorer.video_repairable(self.roots, "0/one-pause.mp4"))
        with patch.object(explorer, "_valid_frame_timing_output", return_value=False):
            with self.assertRaisesRegex(explorer.ExplorerError, "検証に失敗"):
                explorer.repair_video(self.roots, self.connection, "0/uneven.mp4")
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(list((self.share_a / ".thumb").glob(".repair-*")), [])
        timing = explorer._repair_plan(source)[3]
        self.assertEqual((timing.rate, timing.frame_count), (30, 240))
        explorer.repair_video(self.roots, self.connection, "0/uneven.mp4")
        self.assertTrue(explorer._valid_frame_timing_output(source, timing))
        self.assertFalse(explorer.video_repairable(self.roots, "0/uneven.mp4"))
        state = explorer.run_repair_batch(self.roots, self.ledger_path, ["0/batch.mp4", "0/one-pause.mp4"])
        self.assertEqual((state["repaired"], state["skipped"], state["failed"]), (1, 1, 0))
        self.assertTrue(explorer._valid_frame_timing_output(batch, timing))

    def test_repair_cfr_motion_preserves_boundary_frames(self):
        """3コマ周期の動きだけを補間し、コマ数・音声・両端の映像を保つ。"""
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg・ffprobeがない環境")
        target = self.share_a / "motion.mp4"
        normal = self.share_a / "normal.mp4"
        frame_count = 240
        # 30fpsのまま、一方の動画は3間隔に1回だけ移動量を小さくする。
        for path, offsets in ((target, (0, 0.65, 1.825)), (normal, (0, 1, 2))):
            frames = bytearray()
            for index in range(frame_count):
                position = index // 3 * 3 + offsets[index % 3]
                row = bytes(round(128 + 100 * math.sin((x - position) / 3)) for x in range(160))
                frames.extend(row * 120)
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "rawvideo", "-pixel_format", "gray", "-video_size", "160x120",
                 "-framerate", "30", "-i", "-", "-f", "lavfi", "-i", "sine=duration=8",
                 "-c:v", "libx264", "-crf", "0", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)],
                input=frames, check=True,
            )

        def endpoints(path):
            """無劣化エンコードで、元の最初と最後のコマが選ばれたことを比べる。"""
            result = subprocess.check_output(
                ["ffmpeg", "-v", "error", "-i", str(path), "-an",
                 "-vf", f"select='eq(n,0)+eq(n,{frame_count - 1})'", "-fps_mode", "passthrough", "-f", "framemd5", "-"],
                text=True,
            )
            return [line.split(",")[-1].strip() for line in result.splitlines() if not line.startswith("#")]

        before = endpoints(target)
        self.assertEqual(len(before), 2)
        self.assertFalse(explorer.video_repairable(self.roots, "0/motion.mp4"))
        self.assertFalse(explorer.video_repair_info(self.roots, "0/normal.mp4", motion=True)["repairable"])
        kind, _, _, timing = explorer._repair_plan(target, motion=True)
        self.assertEqual((kind, timing.frame_count), ("motion", frame_count))
        with patch.object(explorer, "REPAIR_TRANSCODE_CRF", "0"):
            explorer.repair_video(self.roots, self.connection, "0/motion.mp4", expected_kind="motion")
        self.assertTrue(explorer._valid_frame_timing_output(target, timing))
        self.assertEqual(endpoints(target), before)
        self.assertFalse(explorer.video_repair_info(self.roots, "0/motion.mp4", motion=True)["repairable"])

    def test_repair_batch(self):
        """一括修復はフォルダー配下の直せる動画（MPEG-TS・ブラウザ非対応の映像）だけ直し、問題のない動画・動画以外はスキップする。"""
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpegがない環境")
        folder = self.share_a / "batch"
        (folder / "inner").mkdir(parents=True)
        source = ["-f", "lavfi", "-i", "testsrc=size=160x120:rate=10:duration=2"]
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *source, "-c:v", "libx264", "-f", "mpegts",
                        str(folder / "ts.mp4")], check=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *source, "-c:v", "mpeg4",
                        str(folder / "inner" / "old.mp4")], check=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *source, "-c:v", "libx264",
                        str(folder / "good.mp4")], check=True)
        (folder / "note.txt").write_text("note", encoding="utf-8")
        ledger.update_ledger(self.connection, self.roots, probe=lambda path: {}, progress=lambda text: None)
        # フォルダーと、その中のファイルを重ねて選んでも1回だけ数える。
        state = explorer.run_repair_batch(self.roots, self.ledger_path, ["0/batch", "0/batch/note.txt"])
        self.assertEqual(
            (state["running"], state["total"], state["done"], state["repaired"], state["skipped"], state["failed"]),
            (False, 4, 4, 2, 2, 0),
        )
        self.assertEqual(state["active"], [])
        self.assertEqual(explorer._probe_codecs(folder / "inner" / "old.mp4")[0], "h264")
        self.assertIn("mp4", explorer._probe_format(folder / "ts.mp4")[0])
        size = self.connection.execute(
            "SELECT size FROM files WHERE path = ?", (str(folder / "ts.mp4"),)
        ).fetchone()[0]
        self.assertEqual(size, (folder / "ts.mp4").stat().st_size)
        # 進み具合（処理した時間÷長さ）を0〜1で渡す。
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *source, "-c:v", "mpeg4",
                        str(folder / "again.mp4")], check=True)
        values = []
        explorer._repair_target(folder / "again.mp4", "transcode", [], values.append)
        self.assertTrue(values)
        self.assertTrue(all(0 <= value <= 1 for value in values))
        # 修復中（ロックを持っている間）は、一括も1件も断る。
        explorer.REPAIR_LOCK.acquire()
        try:
            with self.assertRaises(explorer.ExplorerError):
                explorer.start_repair_batch(self.roots, self.ledger_path, ["0/batch"])
        finally:
            explorer.REPAIR_LOCK.release()

    def test_split_batch(self):
        """一括分割は10分以上の動画だけ場面で分割して元動画を消し、台帳・★へ反映する。短い動画・動画以外はスキップする。"""
        from types import SimpleNamespace
        from unittest.mock import patch

        from file_manager import video_split

        folder = self.share_a / "split"
        (folder / "inner").mkdir(parents=True)
        long_video = folder / "inner" / "long.mp4"
        long_video.write_bytes(b"long")
        (folder / "short.mp4").write_bytes(b"short")
        (folder / "note.txt").write_text("note", encoding="utf-8")
        durations = {"long.mp4": 700.0, "short.mp4": 30.0}
        ledger.update_ledger(
            self.connection, self.roots,
            probe=lambda path: {"duration": durations.get(path.name, 12.0)}, progress=lambda text: None,
        )
        stars_path = self.share_b.parent / "stars.json"
        explorer.save_stars(stars_path, [{"result": {"path": str(long_video), "type": "video"}}])
        progress_values = []

        def detect(path, threshold, progress=None):
            """場面検出の代わり（3場面。10秒未満の場面は直前へ結合される）。"""
            progress(0.5)
            progress_values.append(0.5)
            return [(0.0, 300.0), (300.0, 305.0), (305.0, 700.0)], 700.0, 30.0

        def ffmpeg(command, **kwargs):
            """分割のFFmpegの代わり（出力パターンから連番のファイルを作る）。"""
            pattern = command[-1]
            for number in (1, 2):
                Path(pattern.replace("%03d", f"{number:03d}")).write_bytes(b"part")
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch.object(video_split, "_video_module", return_value=SimpleNamespace(_detect_scenes=detect)), \
                patch.object(video_split.subprocess, "run", side_effect=ffmpeg):
            state = explorer.run_split_batch(self.roots, self.ledger_path, stars_path, None, ["0/split"])
        self.assertEqual(
            (state["running"], state["total"], state["split"], state["skipped"], state["failed"], state["active"]),
            (False, 2, 1, 1, 0, []),
        )
        self.assertEqual(progress_values, [0.5])
        segments = {path.name for path in (folder / "inner" / "long").iterdir()}
        self.assertEqual(segments, {"long_001.mp4", "long_002.mp4"})
        self.assertFalse(long_video.exists())
        self.assertTrue((folder / "short.mp4").exists())
        files = self.paths("files")
        self.assertNotIn(str(long_video), files)
        self.assertIn(str(folder / "inner" / "long" / "long_001.mp4"), files)
        self.assertEqual(explorer.load_stars(stars_path), [])
        # 修復・分割の処理中（ロックを持っている間）は断る。選択なしは全共有フォルダーが対象。
        explorer.REPAIR_LOCK.acquire()
        try:
            with self.assertRaises(explorer.ExplorerError):
                explorer.start_split_batch(self.roots, self.ledger_path, None, None, [], all_roots=True)
        finally:
            explorer.REPAIR_LOCK.release()
        with self.assertRaises(explorer.ExplorerError):
            explorer.start_split_batch(self.roots, self.ledger_path, None, None, [])

    def test_create_folder(self):
        """フォルダーの中（共有フォルダー自体も可）に作り、同名・不正名・ファイルの中・共有の外は拒否する。"""
        new_path = explorer.create_folder(self.roots, self.connection, "0/sub", " 新しいフォルダー ")
        self.assertEqual(new_path, "0/sub/新しいフォルダー")
        self.assertTrue((self.share_a / "sub" / "新しいフォルダー").is_dir())
        # 同期を待たずに一覧（サイドバーも同じ一覧）へ出て、中を開ける。
        names = [entry["name"] for entry in explorer.list_directory(self.roots, self.connection, "0/sub")["entries"]]
        self.assertIn("新しいフォルダー", names)
        self.assertEqual(explorer.list_directory(self.roots, self.connection, new_path)["entries"], [])
        self.assertEqual(explorer.create_folder(self.roots, self.connection, "1", "top"), "1/top")
        self.assertTrue((self.share_b / "top").is_dir())
        self.assertIn("top", [entry["name"] for entry in explorer.list_directory(self.roots, self.connection, "1")["entries"]])
        for parent, name in (("0/sub", "新しいフォルダー"), ("0/sub", "a/b"), ("0/sub", ".thumb"), ("0/sub", " ")):
            with self.assertRaises(explorer.ExplorerError):
                explorer.create_folder(self.roots, self.connection, parent, name)
        for parent in ("0/memo.txt", "0/none", "", "0/../outside"):
            with self.assertRaises(explorer.ExplorerError):
                explorer.create_folder(self.roots, self.connection, parent, "x")
        self.assertFalse((self.outside / "x").exists())

    def test_open_in_windows(self):
        """フォルダーをWindowsのパスへ変換してexplorer.exeに渡し、ファイルは選んだ状態で開き、変換失敗はエラーにする。"""
        calls = []

        def runner(command, **kwargs):
            calls.append(command)
            if command[0] == explorer.WSLPATH:
                return subprocess.CompletedProcess(command, 0, stdout="D:\\\\share_a\\\\sub\n", stderr="")
            return subprocess.CompletedProcess(command, 1, stdout=b"", stderr=b"")

        self.assertEqual(explorer.open_in_windows(self.roots, "0/sub", runner), "D:\\\\share_a\\\\sub")
        self.assertEqual(calls[0], [explorer.WSLPATH, "-w", str((self.share_a / "sub").resolve())])
        self.assertEqual(calls[1], [explorer.WINDOWS_EXPLORER, "D:\\\\share_a\\\\sub"])
        # ファイルは所在フォルダーをそのファイルを選んだ状態で開く。
        calls.clear()
        explorer.open_in_windows(self.roots, "0/memo.txt", runner)
        self.assertEqual(calls[0], [explorer.WSLPATH, "-w", str((self.share_a / "memo.txt").resolve())])
        self.assertEqual(calls[1], [explorer.WINDOWS_EXPLORER, "/select,", "D:\\\\share_a\\\\sub"])
        with self.assertRaises(explorer.ExplorerError):
            explorer.open_in_windows(self.roots, "0/missing.txt", runner)

        def failing(command, **kwargs):
            return subprocess.CompletedProcess(command, 1, stdout="", stderr="bad")

        with self.assertRaises(explorer.ExplorerError):
            explorer.open_in_windows(self.roots, "0/sub", failing)

    def test_rename_does_not_touch_similar_names(self):
        """「sub」のリネームで「sub2」など似た名前の台帳行は変わらない。"""
        (self.share_a / "sub2").mkdir()
        (self.share_a / "sub2" / "other.txt").write_text("o", encoding="utf-8")
        ledger.update_ledger(self.connection, self.roots, probe=lambda path: {}, progress=lambda text: None)
        explorer.rename_entry(self.roots, self.connection, "0/sub", "renamed")
        self.assertIn(str(self.share_a / "sub2" / "other.txt"), self.paths("files"))

    def star_paths(self) -> list[str]:
        """★の保存ファイルに入っているパスを返す。"""
        return [star["result"]["path"] for star in explorer.load_stars(self.stars_path)]

    def prepare_stars(self, extra: list[dict] | None = None) -> None:
        """RAG検索で付けた★と同じ形式の保存ファイルを用意する。"""
        clip = str(self.share_a / "sub" / "deep" / "clip.mp4")
        stars = [
            {"key": f"{clip}\n", "starred_at": "2026-11-25T03:28:01+0900",
             "result": {"path": clip, "name": "clip.mp4", "type": "video", "score": 0.5, "start": 1.0}},
            *(extra or []),
        ]
        explorer.save_stars(self.stars_path, stars)

    @property
    def stars_path(self) -> Path:
        """テスト用の★保存先。"""
        return Path(self.connection.execute("PRAGMA database_list").fetchone()[2]).with_name("stars.json")

    def test_star_add_and_list(self):
        """★はRAGと同じ形式で保存され、★一覧と一覧の★表示に出る。"""
        self.prepare_stars()
        explorer.update_star(self.roots, self.connection, self.stars_path, "add", "0/memo.txt")
        stars = explorer.load_stars(self.stars_path)
        memo = str(self.share_a / "memo.txt")
        self.assertEqual(stars[0]["key"], f"{memo}\n")
        self.assertEqual(stars[0]["result"], {"path": memo, "name": "memo.txt", "type": "text"})
        listed = explorer.list_stars(self.roots, self.connection, stars)
        self.assertEqual([entry["path"] for entry in listed["entries"]], ["0/memo.txt", "0/sub/deep/clip.mp4"])
        self.assertEqual(listed["entries"][1]["location"], "0/sub/deep")
        folder = explorer.list_directory(self.roots, self.connection, "0", explorer.starred_paths(stars))
        flags = {entry["name"]: entry["starred"] for entry in folder["entries"]}
        self.assertEqual(flags, {"sub": False, "memo.txt": True})
        explorer.update_star(self.roots, self.connection, self.stars_path, "remove", "0/memo.txt")
        self.assertNotIn(memo, self.star_paths())

    def test_star_list_skips_out_of_scope(self):
        """ZIP内・共有フォルダー外・台帳にないファイルの★は一覧に出さず、保存ファイルにも残す。"""
        outside = str(self.outside / "secret.txt")
        zipped = str(self.share_a / "memo.txt")
        self.prepare_stars([
            {"key": f"{outside}\n", "starred_at": "", "result": {"path": outside, "name": "secret.txt"}},
            {"key": f"{zipped}\na.jpg", "starred_at": "",
             "result": {"path": zipped, "name": "memo.txt", "archive_member": "a.jpg"}},
        ])
        listed = explorer.list_stars(self.roots, self.connection, explorer.load_stars(self.stars_path))
        self.assertEqual([entry["path"] for entry in listed["entries"]], ["0/sub/deep/clip.mp4"])
        self.assertEqual(len(explorer.load_stars(self.stars_path)), 3)

    def test_star_levels(self):
        """★の段階（★・1〜10）を保存し、段階ごとの★一覧と一覧の段階表示に出す。古い記録は★扱い。"""
        self.prepare_stars()
        memo = str(self.share_a / "memo.txt")
        explorer.update_star(self.roots, self.connection, self.stars_path, "set", "0/memo.txt", 3)
        stars = explorer.load_stars(self.stars_path)
        self.assertEqual(explorer.starred_paths(stars)[memo], 3)
        self.assertEqual([entry["path"] for entry in explorer.list_stars(self.roots, self.connection, stars, 3)["entries"]],
                         ["0/memo.txt"])
        self.assertEqual([entry["path"] for entry in explorer.list_stars(self.roots, self.connection, stars, 0)["entries"]],
                         ["0/sub/deep/clip.mp4"])
        folder = explorer.list_directory(self.roots, self.connection, "0", explorer.starred_paths(stars))
        self.assertEqual({entry["name"]: entry["star_level"] for entry in folder["entries"]},
                         {"sub": None, "memo.txt": 3})
        # 段階を変えても★は1件のまま。Noneで外す。
        explorer.update_star(self.roots, self.connection, self.stars_path, "set", "0/memo.txt", 10)
        self.assertEqual(self.star_paths().count(memo), 1)
        explorer.update_star(self.roots, self.connection, self.stars_path, "set", "0/memo.txt", explorer.SEARCH_KEY_LEVEL)
        stars = explorer.load_stars(self.stars_path)
        self.assertEqual(self.star_paths().count(memo), 1)
        self.assertEqual(explorer.starred_paths(stars)[memo], explorer.SEARCH_KEY_LEVEL)
        self.assertEqual(explorer.list_stars(self.roots, self.connection, stars, 10)["entries"], [])
        self.assertEqual(explorer.list_stars(self.roots, self.connection, stars, explorer.SEARCH_KEY_LEVEL)["entries"][0]["path"],
                         "0/memo.txt")
        explorer.update_star(self.roots, self.connection, self.stars_path, "set", "0/memo.txt", None)
        self.assertNotIn(memo, self.star_paths())
        for level in (12, -1, True, "1"):
            with self.assertRaises(explorer.ExplorerError):
                explorer.update_star(self.roots, self.connection, self.stars_path, "set", "0/memo.txt", level)

    def test_all_files_flat(self):
        """全ファイル一覧はフォルダーを挟まず1階層に、所在フォルダー付きで返す（サムネイル置き場は除く）。"""
        thumb = self.share_a / "sub" / explorer.THUMB_DIR_NAME
        thumb.mkdir()
        (thumb / "x.jpg").write_bytes(b"jpg")
        ledger.update_ledger(self.connection, self.roots, probe=lambda path: {"duration": 1.0},
                             progress=lambda text: None)
        data = explorer.list_all_files(self.roots, self.connection, {str(self.share_a / "memo.txt"): 0})
        paths = {entry["path"]: entry for entry in data["entries"]}
        self.assertEqual(set(paths), {"0/memo.txt", "0/sub/photo.jpg", "0/sub/deep/clip.mp4"})
        self.assertEqual(paths["0/sub/deep/clip.mp4"]["location"], "0/sub/deep")
        self.assertEqual(paths["0/memo.txt"]["star_level"], 0)
        self.assertFalse(any(entry["is_dir"] for entry in data["entries"]))
        scoped = explorer.list_all_files(self.roots, self.connection, {}, "0/sub")
        self.assertEqual({entry["path"] for entry in scoped["entries"]}, {"0/sub/photo.jpg", "0/sub/deep/clip.mp4"})
        self.assertEqual(explorer.list_all_files(self.roots, self.connection, {}, "1")["entries"], [])

    def test_tags_preserve_legacy_marks_and_filter_by_every_selected_tag(self):
        """旧タグを引き継ぎ、複数タグ・外観・パス変更を同じ保存データに反映する。"""
        self.prepare_stars()
        file = "0/memo.txt"
        clip = "0/sub/deep/clip.mp4"
        storage = explorer.tag_store
        explorer.update_star(self.roots, self.connection, self.stars_path, "set", file, explorer.SEARCH_KEY_LEVEL)

        def edit(**body):
            """ファイルマネージャーのタグ操作を呼び出す。"""
            return explorer.tag_action(self.roots, self.connection, self.stars_path, body)

        before = explorer.tag_view(self.roots, None, storage.load(self.stars_path), [])
        self.assertEqual(before["assignments"][clip], ["legacy-0"])
        self.assertEqual(before["assignments"][file], ["legacy-11"])
        self.assertTrue(all(tag["textColor"] == "#ffffff" for tag in before["tags"]))
        created = edit(action="create", path=file, name="試しタグ", color="#abcdef", pattern="zebra")
        tag_id = created["assignments"][file][-1]
        self.assertEqual(next(tag for tag in created["tags"] if tag["id"] == tag_id)["textColor"], "#ffffff")
        self.assertIn("legacy-11", created["assignments"][file])
        edit(action="assign", path=clip, id=tag_id, checked=True)
        edit(action="assign", path=clip, id="legacy-1", checked=True)
        edit(action="style", id=tag_id, color="#abcdef", pattern="zebra", textColor="#123456")
        edit(action="style", id=tag_id, color="#fedcba", pattern="rainbow")
        stored = storage.load(self.stars_path)
        self.assertEqual((stored["tags"][tag_id]["color"], stored["tags"][tag_id]["pattern"]), ("#fedcba", "rainbow"))
        self.assertEqual(stored["tags"][tag_id]["textColor"], "#123456")
        with self.assertRaises(explorer.ExplorerError):
            edit(action="style", id=tag_id, color="#fedcba", pattern="rainbow", textColor="red")
        self.assertEqual(storage.load(self.stars_path), stored)
        selected = explorer.tag_view(self.roots, self.connection, stored, ["legacy-1", tag_id])
        self.assertEqual([entry["path"] for entry in selected["entries"]], [clip])
        scoped = explorer.tag_view(self.roots, self.connection, stored, [tag_id], "0/sub")
        self.assertEqual([entry["path"] for entry in scoped["entries"]], [clip])
        across_roots = explorer.tag_view(self.roots, self.connection, stored, [tag_id])
        self.assertEqual({entry["path"] for entry in across_roots["entries"]}, {file, clip})
        self.assertEqual(explorer.starred_paths(stored["stars"])[str(self.share_a / "memo.txt")], explorer.SEARCH_KEY_LEVEL)
        self.assertEqual(explorer.list_stars(self.roots, self.connection, stored["stars"], 0)["entries"][0]["path"], clip)
        with self.assertRaises(explorer.ExplorerError):
            edit(action="create", path=clip, name="試しタグ", pattern="solid")
        renamed = explorer.rename_entry(self.roots, self.connection, file, "renamed.txt", self.stars_path)
        current = explorer.tag_view(self.roots, None, storage.load(self.stars_path), [])
        self.assertEqual(current["assignments"][renamed], ["legacy-11", tag_id])
        self.assertNotIn(file, current["assignments"])
        edit(action="assign", path=renamed, id="legacy-11", checked=False)
        self.assertEqual(explorer.tag_view(self.roots, None, storage.load(self.stars_path), [])["assignments"][renamed], [tag_id])

    def test_bulk_tags_update_selected_files_together(self):
        """付与・新規作成・解除を複数ファイルに反映し、不正な対象が混ざれば保存しない。"""
        self.prepare_stars()
        memo = "0/memo.txt"
        clip = "0/sub/deep/clip.mp4"

        def edit(**body):
            """選択したファイルへのタグ操作を呼び出す。"""
            return explorer.tag_action(self.roots, self.connection, self.stars_path, body)

        assigned = edit(action="assign", paths=[memo, clip, clip], id="legacy-1", checked=True)["assignments"]
        self.assertEqual(assigned[memo], ["legacy-1"])
        self.assertEqual(assigned[clip], ["legacy-0", "legacy-1"])
        snapshot = self.stars_path.read_bytes()
        with self.assertRaises(explorer.ExplorerError):
            edit(action="create", paths=[memo, "0/sub"], name="保存しないタグ")
        self.assertEqual(self.stars_path.read_bytes(), snapshot)
        assigned = edit(action="create", paths=[memo, clip], name="まとめて登録")["assignments"]
        new_tag = assigned[memo][-1]
        self.assertIn(new_tag, assigned[clip])
        assigned = edit(action="assign", paths=[memo, clip], id="legacy-1", checked=False)["assignments"]
        self.assertEqual(assigned[memo], [new_tag])
        self.assertEqual(assigned[clip], ["legacy-0", new_tag])

    def test_tag_background_patterns_preserve_second_color(self):
        """2色の柄を保存でき、旧タグや柄を切り替えたタグも読み込める。"""
        self.prepare_stars()
        file = "0/memo.txt"
        created = explorer.tag_action(self.roots, self.connection, self.stars_path, {
            "action": "create", "path": file, "name": "背景テスト", "color": "#abcdef",
            "secondaryColor": "#102030", "pattern": "gradient-down-right",
        })
        tag_id = created["assignments"][file][-1]
        catalog = {tag["id"]: tag for tag in created["tags"]}
        self.assertEqual(catalog["legacy-0"]["secondaryColor"], "#303744")
        self.assertEqual(catalog[tag_id]["secondaryColor"], "#102030")
        for pattern in (
            "gradient-down-left", "gradient-down", "gradient-right", "gradient-radial",
            "checkerboard", "diamond-checkerboard", "dots", "zebra", "solid",
        ):
            with self.subTest(pattern=pattern):
                explorer.tag_action(self.roots, self.connection, self.stars_path, {
                    "action": "style", "id": tag_id, "color": "#abcdef", "pattern": pattern,
                })
                stored = explorer.tag_store.load(self.stars_path)["tags"][tag_id]
                self.assertEqual((stored["pattern"], stored["secondaryColor"]), (pattern, "#102030"))
        with self.assertRaises(explorer.ExplorerError):
            explorer.tag_action(self.roots, self.connection, self.stars_path, {
                "action": "style", "id": tag_id, "color": "#abcdef", "secondaryColor": "red", "pattern": "checkerboard",
            })
        self.assertEqual(explorer.tag_store.load(self.stars_path)["tags"][tag_id], stored)

    def test_locate_path_formats(self):
        """パス入力は共有フォルダー名から・Linuxの実パス・UNCを受け付け、前後の引用符と空白を除く。"""
        name = self.share_a.name
        clip = {"path": "0/sub/deep/clip.mp4", "is_dir": False}
        self.assertEqual(explorer.locate_path(self.roots, f"{name}/sub/deep/clip.mp4"), clip)
        self.assertEqual(explorer.locate_path(self.roots, f' "{self.share_a}/sub/deep/clip.mp4" '), clip)
        self.assertEqual(explorer.locate_path(self.roots, f"{name}/sub/"), {"path": "0/sub", "is_dir": True})
        self.assertEqual(explorer.locate_path(self.roots, name), {"path": "0", "is_dir": True})
        # UNCは \\ホスト\共有名\残り を /mnt/共有名/残り として扱う。
        roots = [Path("/mnt/share2/media")]
        self.assertEqual(
            explorer.virtual_from_input(roots, '"\\\\fileserver\\share2\\media\\Alex\\a b.mp4"'), "0/Alex/a b.mp4"
        )
        for text in ("", "/mnt/other/a.mp4", "unknown/a.mp4", f"{name}/nothing.txt", f"{name}/../outside"):
            with self.assertRaises(explorer.ExplorerError, msg=text):
                explorer.locate_path(self.roots, text)

    def test_file_info(self):
        """詳細は共通項目（場所・実パス・★）と、画像・書庫ならその種類の項目を返す。"""
        from PIL import Image

        Image.new("RGB", (4, 3)).save(self.share_a / "sub" / "photo.jpg")
        with zipfile.ZipFile(self.share_a / "comic.zip", "w") as archive:
            archive.writestr("002.jpg", b"x")
            archive.writestr("001.png", b"x")
            archive.writestr("readme.txt", b"x")

        def items(virtual_path, stars=None):
            data = explorer.file_info(self.roots, self.connection, stars or {}, virtual_path)
            return {section["title"]: dict(section["items"]) for section in data["sections"]}

        photo = items("0/sub/photo.jpg", {str(self.share_a / "sub" / "photo.jpg"): 4})
        self.assertEqual(photo["ファイル"]["場所"], f"{self.share_a.name}/sub/photo.jpg")
        self.assertEqual(photo["ファイル"]["実パス"], str((self.share_a / "sub" / "photo.jpg").resolve()))
        self.assertEqual(photo["ファイル"]["★"], "★4")
        self.assertEqual(photo["画像"]["サイズ"], "4 × 3")
        comic = items("0/comic.zip")
        self.assertEqual(comic["書庫"], {"ページ数": "2 ページ", "ファイル数": "3 個"})
        self.assertEqual(comic["ファイル"]["★"], "なし")
        # フォルダーは種類と、台帳から数えた配下のファイル数・フォルダー数・合計サイズを返す。
        folder = items("0/sub")["フォルダー"]
        self.assertEqual(folder["種類"], "フォルダー")
        self.assertEqual(folder["場所"], f"{self.share_a.name}/sub")
        self.assertTrue({"ファイル数", "フォルダー数", "合計サイズ"} <= folder.keys())
        self.assertEqual(items("0")["フォルダー"]["種類"], "共有フォルダー")

    def test_folder_thumb_rebuilds_when_inner_thumbs_update(self):
        """フォルダー自体の日時が変わらなくても、中の.thumbが新しくなればフォルダーのサムネイルを作り直す。"""
        thumb = explorer.ensure_folder_thumb(self.roots, "0/sub", self.connection, "grid2")
        first = thumb.stat().st_mtime_ns
        # 同じ状態なら作り直さない。
        self.assertEqual(explorer.ensure_folder_thumb(self.roots, "0/sub", self.connection, "grid2").stat().st_mtime_ns, first)
        inner = self.share_a / "sub" / explorer.THUMB_DIR_NAME
        inner.mkdir(exist_ok=True)
        # フォルダーのサムネイルより中の.thumbを新しくする（後から中身のサムネイルができた状態）。
        newer = first + 10_000_000_000
        os.utime(inner, ns=(newer, newer))
        self.assertGreater(
            explorer.ensure_folder_thumb(self.roots, "0/sub", self.connection, "grid2").stat().st_mtime_ns, first
        )

    def test_star_rejects_folder(self):
        """フォルダーには★を付けられない。"""
        self.prepare_stars()
        with self.assertRaises(explorer.ExplorerError):
            explorer.update_star(self.roots, self.connection, self.stars_path, "add", "0/sub")

    def test_delete_removes_stars(self):
        """削除したファイル・フォルダー配下の★は外れ、他の★は残る。"""
        self.prepare_stars()
        explorer.update_star(self.roots, self.connection, self.stars_path, "add", "0/memo.txt")
        explorer.delete_entries(self.roots, self.connection, ["0/sub"], self.stars_path)
        self.assertEqual(self.star_paths(), [str(self.share_a / "memo.txt")])

    def test_rename_moves_stars(self):
        """リネームで★のパス・名前・キーが移り、検索結果の他の値は残る。"""
        self.prepare_stars()
        explorer.rename_entry(self.roots, self.connection, "0/sub", "renamed", self.stars_path)
        star = explorer.load_stars(self.stars_path)[0]
        clip = str(self.share_a / "renamed" / "deep" / "clip.mp4")
        self.assertEqual(star["key"], f"{clip}\n")
        self.assertEqual(star["result"]["path"], clip)
        self.assertEqual(star["result"]["start"], 1.0)
        explorer.rename_entry(self.roots, self.connection, "0/renamed/deep/clip.mp4", "movie.mp4", self.stars_path)
        self.assertEqual(explorer.load_stars(self.stars_path)[0]["result"]["name"], "movie.mp4")

    def test_copy_does_not_copy_stars(self):
        """コピーでは★を複製しない。"""
        self.prepare_stars()
        explorer.paste_entries(self.roots, self.connection, ["0/sub"], "1")
        self.assertEqual(len(explorer.load_stars(self.stars_path)), 1)

    def make_photo(self) -> Path:
        """本物の画像（400x200）をphoto.jpgとして書き、台帳を更新する。"""
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillowがない環境")
        photo = self.share_a / "sub" / "photo.jpg"
        Image.new("RGB", (400, 200), "red").save(photo, "JPEG")
        ledger.update_ledger(
            self.connection, self.roots, probe=lambda path: {"duration": 12.0}, progress=lambda text: None
        )
        return photo

    def test_local_thumb_config_defaults_on_and_can_be_disabled(self):
        """設定を省略すると台帳の隣へ保存し、falseで従来の保存先に戻る。"""
        config = self.ledger_path.with_name("nook.config.json")
        config.write_text("{}", encoding="utf-8")
        cache = explorer.local_thumb_cache(config, self.ledger_path)
        self.assertEqual(cache, self.ledger_path.with_suffix(".thumbnails"))
        config.write_text('{"LOCAL_THUMBNAIL_CACHE": false}', encoding="utf-8")
        self.assertIsNone(explorer.local_thumb_cache(config, self.ledger_path))

    def test_local_thumb_reuses_images_after_registration_and_rename(self):
        """台帳への登録前後と改名後に、同じ画像を使い続ける。"""
        cache = self.ledger_path.with_suffix(".thumbnails")
        virtual = "0/new.jpg"
        source = self.share_a / "new.jpg"
        source.write_bytes(b"new")
        with patch.object(explorer, "LOCAL_THUMB_CACHE", cache), patch.object(
            explorer, "_write_thumb", side_effect=lambda source, output, duration: output.write_bytes(b"thumb")
        ) as write:
            first = explorer.ensure_thumb(self.roots, virtual, self.connection)
            self.assertTrue(first.is_relative_to(cache))
            self.assertFalse((self.share_a / ".thumb").exists())
            ledger.update_ledger(self.connection, self.roots, probe=lambda path: {"duration": 12.0})
            self.assertEqual(explorer.ensure_thumb(self.roots, virtual, self.connection), first)
            renamed = explorer.rename_entry(self.roots, self.connection, virtual, "renamed.jpg")
            moved = explorer.ensure_thumb(self.roots, renamed, self.connection)
            self.assertEqual(moved.read_bytes(), b"thumb")
            self.assertFalse(first.exists())
            write.assert_called_once()
            source = self.share_a / "renamed.jpg"
            stamp = source.stat()
            source.write_bytes(b"changed size")
            os.utime(source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            self.connection.execute("UPDATE files SET size = ? WHERE path = ?", (source.stat().st_size, str(source)))
            self.assertNotEqual(explorer.ensure_thumb(self.roots, renamed, self.connection), moved)
            self.assertEqual(write.call_count, 2)

    def test_local_folder_thumb_rebuilds_when_ledger_children_change(self):
        """ローカルのフォルダー画像を子の台帳に沿って更新する。"""
        from PIL import Image

        cache = self.ledger_path.with_suffix(".thumbnails")
        folder = self.share_a / "sub"
        source = folder / "photo.jpg"
        Image.new("RGB", (20, 20), "red").save(source)
        source_stat = source.stat()
        self.connection.execute(
            "UPDATE files SET size = ?, mtime_ns = ? WHERE path = ?",
            (source_stat.st_size, source_stat.st_mtime_ns, str(source)),
        )
        with patch.object(explorer, "LOCAL_THUMB_CACHE", cache), patch.object(
            explorer, "_render_icon", return_value=Image.new("RGBA", (20, 20))
        ):
            with patch.object(explorer, "_write_thumb", side_effect=OSError("生成失敗")):
                fallback = explorer.ensure_thumb(self.roots, "0/sub", self.connection, "grid2")
            explorer.ensure_thumb(self.roots, "0/sub/photo.jpg", self.connection)
            first = explorer.ensure_thumb(self.roots, "0/sub", self.connection, "grid2")
            self.assertNotEqual(first, fallback)
            self.assertTrue(first.is_relative_to(cache))
            self.assertEqual(explorer.ensure_thumb(self.roots, "0/sub", self.connection, "grid2"), first)
            self.connection.execute("DELETE FROM files WHERE path = ?", (str(source),))
            self.assertNotEqual(explorer.ensure_thumb(self.roots, "0/sub", self.connection, "grid2"), first)
        self.assertFalse((folder / ".thumb").exists())
        self.assertFalse((self.share_a / ".thumb").exists())

    def test_thumb_created_and_cached(self):
        """画像のサムネイルを.thumbに長辺160pxで作り、元が同じなら作り直さない。"""
        from PIL import Image

        photo = self.make_photo()
        thumb = explorer.ensure_thumb(self.roots, "0/sub/photo.jpg", self.connection)
        self.assertEqual(thumb, self.share_a / "sub" / ".thumb" / "photo.jpg.jpg")
        with Image.open(thumb) as image:
            self.assertEqual(max(image.size), 160)
        first_mtime = thumb.stat().st_mtime_ns
        explorer.ensure_thumb(self.roots, "0/sub/photo.jpg", self.connection)
        self.assertEqual(thumb.stat().st_mtime_ns, first_mtime)
        # 元がサムネイルより新しくなったら作り直す。
        Image.new("RGB", (100, 300), "blue").save(photo, "JPEG")
        import os
        import time
        later = time.time() + 100
        os.utime(photo, (later, later))
        explorer.ensure_thumb(self.roots, "0/sub/photo.jpg", self.connection)
        with Image.open(thumb) as image:
            self.assertEqual(image.size[1], 160)
        self.assertEqual(list(thumb.parent.iterdir()), [thumb])

    def test_thumb_dir_excluded_and_follows_operations(self):
        """.thumbは台帳・一覧に入らず、削除・リネームでサムネイルも消える・移る。"""
        self.make_photo()
        thumb = explorer.ensure_thumb(self.roots, "0/sub/photo.jpg", self.connection)
        ledger.update_ledger(
            self.connection, self.roots, probe=lambda path: {"duration": 12.0}, progress=lambda text: None
        )
        self.assertFalse(any(".thumb" in path for path in self.paths("files")))
        names = {entry["name"] for entry in explorer.list_directory(self.roots, self.connection, "0/sub")["entries"]}
        self.assertNotIn(".thumb", names)
        explorer.rename_entry(self.roots, self.connection, "0/sub/photo.jpg", "pic.jpg")
        moved = thumb.parent / "pic.jpg.jpg"
        self.assertFalse(thumb.exists())
        self.assertTrue(moved.is_file())
        explorer.delete_entries(self.roots, self.connection, ["0/sub/pic.jpg"])
        self.assertFalse(moved.exists())

    def test_video_thumb(self):
        """動画はffmpegで1コマ切り出してサムネイルにする。"""
        import shutil
        import subprocess

        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpegがない環境")
        video = self.share_a / "sub" / "deep" / "clip.mp4"
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:duration=2",
             "-pix_fmt", "yuv420p", str(video)],
            check=True,
        )
        thumb = explorer.ensure_thumb(self.roots, "0/sub/deep/clip.mp4", None)
        self.assertTrue(thumb.stat().st_size > 0)
        self.assertEqual(thumb.parent.name, ".thumb")

    def test_zip_thumb_uses_first_image(self):
        """ZIPは中を名前順（数字は数の順）に並べた最初の画像をサムネイルにする。"""
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillowがない環境")
        import io
        import zipfile

        def png(color: str, size: tuple[int, int]) -> bytes:
            buffer = io.BytesIO()
            Image.new("RGB", size, color).save(buffer, "PNG")
            return buffer.getvalue()

        archive_path = self.share_a / "book.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("readme.txt", "x")
            archive.writestr("p/img10.png", png("red", (400, 100)))
            archive.writestr("p/img2.png", png("blue", (100, 400)))
        self.assertEqual(Image.open(io.BytesIO(explorer.archive_first_image(archive_path))).size, (100, 400))
        thumb = explorer.ensure_thumb(self.roots, "0/book.zip", self.connection)
        with Image.open(thumb) as image:
            self.assertEqual(image.size, (40, 160))

    def test_grid_thumbs(self):
        """グリッド用: ZIPは等間隔のページを2x2・3x3に並べ、単体画像は大きい1枚、動画はコマを並べる。改名・削除に追従する。"""
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillowがない環境")
        import io
        import shutil
        import subprocess
        import zipfile

        def png(color: str) -> bytes:
            buffer = io.BytesIO()
            Image.new("RGB", (300, 400), color).save(buffer, "PNG")
            return buffer.getvalue()

        self.assertEqual(explorer._spread_indexes(10, 4), [0, 2, 5, 7])
        self.assertEqual(explorer._spread_indexes(3, 4), [0, 1, 2])
        archive_path = self.share_a / "book.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            for index, color in enumerate(["red", "green", "blue"]):
                archive.writestr(f"p{index}.png", png(color))
        thumb = explorer.ensure_thumb(self.roots, "0/book.zip", self.connection, "grid2")
        self.assertEqual(thumb.name, "book.zip.grid2.jpg")
        with Image.open(thumb) as image:
            self.assertEqual(image.size, (480, 640))
            # ページが足りない右下のマスは黒。
            self.assertTrue(all(value < 20 for value in image.getpixel((360, 480))))
            self.assertGreater(image.getpixel((120, 160))[0], 200)
        thumb3 = explorer.ensure_thumb(self.roots, "0/book.zip", self.connection, "grid3")
        with Image.open(thumb3) as image:
            self.assertEqual(image.size[1], 960)
        with self.assertRaises(explorer.ExplorerError):
            explorer.ensure_thumb(self.roots, "0/book.zip", self.connection, "bad")

        Image.new("RGB", (2000, 1000), "white").save(self.share_a / "big.jpg")
        with Image.open(explorer.ensure_thumb(self.roots, "0/big.jpg", self.connection, "grid3")) as image:
            self.assertEqual(image.size, (960, 480))

        explorer.rename_entry(self.roots, self.connection, "0/book.zip", "novel.zip")
        self.assertFalse(thumb.exists())
        self.assertTrue((thumb.parent / "novel.zip.grid2.jpg").is_file())
        explorer.delete_entries(self.roots, self.connection, ["0/novel.zip"])
        self.assertFalse((thumb.parent / "novel.zip.grid2.jpg").exists())
        self.assertFalse((thumb.parent / "novel.zip.grid3.jpg").exists())

        if shutil.which("ffmpeg"):
            video = self.share_a / "clip.mp4"
            subprocess.run(
                ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                 "testsrc=size=320x240:rate=10:duration=2", "-pix_fmt", "yuv420p", str(video)],
                check=True,
            )
            with Image.open(explorer.ensure_thumb(self.roots, "0/clip.mp4", None, "grid2")) as image:
                self.assertEqual(image.size, (640, 480))

    def test_folder_grid_thumb(self):
        """グリッドのフォルダーは中身（フォルダー先・名前順）を並べた1枚を親の.thumbに作り、改名・削除に追従する。"""
        try:
            import cairosvg  # noqa: F401
            from PIL import Image
        except ImportError:
            self.skipTest("CairoSVG・Pillowがない環境")
        Image.new("RGB", (400, 300), "red").save(self.share_a / "sub" / "photo.jpg")
        ledger.update_ledger(self.connection, self.roots, probe=lambda path: {"duration": 12.0}, progress=lambda text: None)
        thumb = explorer.ensure_thumb(self.roots, "0/sub", self.connection, "grid2")
        self.assertEqual(thumb, self.share_a / ".thumb" / "sub.grid2.png")
        with Image.open(thumb) as image:
            self.assertEqual((image.mode, image.size), ("RGBA", (640, 480)))
            # タブの右の外側は透過、2件目（photo.jpg）のマスは赤い写真で埋まり、空きの4件目はフォルダーの手前の面の色。
            self.assertEqual(image.getpixel((600, 5))[3], 0)
            self.assertGreater(image.getpixel((480, 200))[0], 240)  # 元サムネイルのJPEG誤差は許す
            self.assertEqual(image.getpixel((480, 400)), explorer.THUMB_FOLDER_FRONT_COLOR)
        self.assertEqual(explorer.ensure_thumb(self.roots, "0/sub", self.connection, "grid2"), thumb)
        self.assertEqual(explorer.file_icon_path("a.PDF").name, "pdf.svg")
        self.assertEqual(explorer.file_icon_path("a.unknownext").name, "blank.svg")
        with self.assertRaises(explorer.ExplorerError):
            explorer.ensure_thumb(self.roots, "0", self.connection, "grid2")
        explorer.rename_entry(self.roots, self.connection, "0/sub", "renamed")
        self.assertFalse(thumb.exists())
        self.assertTrue((self.share_a / ".thumb" / "renamed.grid2.png").is_file())
        explorer.delete_entries(self.roots, self.connection, ["0/renamed"])
        self.assertFalse((self.share_a / ".thumb" / "renamed.grid2.png").exists())

    def test_image_comic(self):
        """画像は同じフォルダー直下の画像だけを名前の自然順に並べ、縮小版はローカルの一時フォルダーに作る。"""
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillowがない環境")
        Image.new("RGB", (2000, 1000), "blue").save(self.share_a / "sub" / "10.png")
        Image.new("RGB", (100, 50), "blue").save(self.share_a / "sub" / "2.png")
        (self.share_a / "sub" / "note.txt").write_text("x", encoding="utf-8")
        ledger.update_ledger(self.connection, self.roots, probe=lambda path: {"duration": 12.0}, progress=lambda text: None)
        images = explorer.list_sibling_images(self.roots, self.connection, "0/sub/10.png")
        self.assertEqual([item["name"] for item in images], ["2.png", "10.png", "photo.jpg"])
        with self.assertRaises(explorer.ExplorerError):
            explorer.list_sibling_images(self.roots, self.connection, "0/sub/note.txt")
        cache = self.share_a.parent / "comics-images"
        screen = explorer.image_screen(self.roots, "0/sub/10.png", "screen", cache)
        self.assertEqual(screen.parent, cache)
        with Image.open(screen) as image:
            self.assertEqual(max(image.size), explorer.COMIC_SCREEN_MAX_SIDE)
        self.assertEqual(explorer.image_screen(self.roots, "0/sub/10.png", "screen", cache), screen)
        thumb = explorer.image_screen(self.roots, "0/sub/10.png", "thumb", cache)
        with Image.open(thumb) as image:
            self.assertEqual(max(image.size), explorer.COMIC_THUMB_MAX_SIDE)
        # 十分小さい画像は元の画像をそのまま返し、NASの.thumbには何も作らない。
        self.assertEqual(explorer.image_screen(self.roots, "0/sub/2.png", "screen", cache), self.share_a / "sub" / "2.png")
        self.assertFalse((self.share_a / "sub" / ".thumb").exists())

    def test_empty_dirs_listed_and_follow_operations(self):
        """同期で記録した空のフォルダーも一覧に出し、改名・コピー・削除で古い名前が残らない。"""
        (self.share_a / "empty" / "inner").mkdir(parents=True)
        ledger.update_ledger(self.connection, self.roots, probe=lambda path: {"duration": 12.0}, progress=lambda text: None)
        names = {entry["name"]: entry for entry in explorer.list_directory(self.roots, self.connection, "0")["entries"]}
        self.assertTrue(names["empty"]["has_subfolders"])
        self.assertTrue(names["empty"]["is_dir"])
        self.assertEqual(names["empty"]["mtime"], (self.share_a / "empty").stat().st_mtime_ns / 1e9)
        self.assertEqual(
            [entry["name"] for entry in explorer.list_directory(self.roots, self.connection, "0/empty")["entries"]],
            ["inner"],
        )
        self.assertEqual(explorer.list_directory(self.roots, self.connection, "0/empty/inner")["entries"], [])
        explorer.rename_entry(self.roots, self.connection, "0/empty", "renamed")
        names = {entry["name"] for entry in explorer.list_directory(self.roots, self.connection, "0")["entries"]}
        self.assertIn("renamed", names)
        self.assertNotIn("empty", names)
        explorer.paste_entries(self.roots, self.connection, ["0/renamed"], "1")
        self.assertEqual(
            [entry["name"] for entry in explorer.list_directory(self.roots, self.connection, "1/renamed")["entries"]],
            ["inner"],
        )
        explorer.delete_entries(self.roots, self.connection, ["0/renamed"])
        names = {entry["name"] for entry in explorer.list_directory(self.roots, self.connection, "0")["entries"]}
        self.assertNotIn("renamed", names)
        with self.assertRaises(explorer.ExplorerError):
            explorer.list_directory(self.roots, self.connection, "0/renamed")

    def test_sync_waits_for_operations(self):
        """同期の待ち合わせは、実行中の操作がすべて終わるまで戻らない（操作同士は待たせない）。"""
        import threading

        done = threading.Event()
        with explorer.ledger_operation(), explorer.ledger_operation():
            waiter = threading.Thread(target=lambda: (explorer._wait_operations(), done.set()))
            waiter.start()
            self.assertFalse(done.wait(0.2))
        self.assertTrue(done.wait(2))
        waiter.join()

    def test_zip_without_image_and_rar_pattern(self):
        """画像のないZIPは作れない扱い、bsdtarの名前指定は記号をエスケープする。"""
        import zipfile

        archive_path = self.share_a / "empty.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("readme.txt", "x")
        with self.assertRaises(explorer.ExplorerError):
            explorer.ensure_thumb(self.roots, "0/empty.zip", self.connection)
        self.assertEqual(explorer._bsdtar_pattern("a[1]*?.jpg"), r"a\[1\]\*\?.jpg")

    def test_comic_extracts_pages_in_natural_order(self):
        """書庫は画像だけを名前の自然順に連番で全展開し、展開済みなら再利用する。"""
        import zipfile

        archive_path = self.share_a / "comic.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("readme.txt", "x")
            archive.writestr("p/10.jpg", b"ten")
            archive.writestr("p/2.png", b"two")
            archive.writestr("p/1.jpg", b"one")
        cache = self.share_a.parent / "comics"
        directory, pages = explorer.ensure_comic(self.roots, "0/comic.zip", cache)
        self.assertEqual(pages, ["0000.jpg", "0001.png", "0002.jpg"])
        self.assertEqual(explorer.comic_page(self.roots, "0/comic.zip", 2, cache).read_bytes(), b"ten")
        self.assertEqual(explorer.ensure_comic(self.roots, "0/comic.zip", cache)[0], directory)
        with self.assertRaises(explorer.ExplorerError):
            explorer.comic_page(self.roots, "0/comic.zip", 3, cache)
        with self.assertRaises(explorer.ExplorerError):
            explorer.ensure_comic(self.roots, "0/memo.txt", cache)

    def test_comic_page_by_key(self):
        """キーで一時フォルダーから直接ページを返す。不正なキー・名前は拒否し、展開が消えていればNone。"""
        import json
        import shutil
        import zipfile

        archive_path = self.share_a / "keyed.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("2.jpg", b"two")
            archive.writestr("1.jpg", b"one")
        cache = self.share_a.parent / "comics"
        directory, _ = explorer.ensure_comic(self.roots, "0/keyed.zip", cache)
        page = explorer.comic_page_by_key(cache, directory.name, 1)
        self.assertEqual(page.read_bytes(), b"two")
        self.assertEqual(page, explorer.comic_page(self.roots, "0/keyed.zip", 1, cache))
        for bad_key in ("../x", "ABCDEF" * 6, directory.name[:-1]):
            with self.assertRaises(explorer.ExplorerError):
                explorer.comic_page_by_key(cache, bad_key, 0)
        with self.assertRaises(explorer.ExplorerError):
            explorer.comic_page_by_key(cache, directory.name, 2)
        (directory / explorer.COMIC_MANIFEST_NAME).write_text(json.dumps(["../../x.jpg"]), encoding="utf-8")
        with self.assertRaises(explorer.ExplorerError):
            explorer.comic_page_by_key(cache, directory.name, 0)
        shutil.rmtree(directory)
        self.assertIsNone(explorer.comic_page_by_key(cache, directory.name, 0))

    def test_cbz_uses_zip_page_order(self):
        """CBZはZIPのコミックと同じ順序で開ける。"""
        source = self.share_a / "comic.cbz"
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("10.jpg", b"ten")
            archive.writestr("2.jpg", b"two")
        cache = self.share_a.parent / "comics"

        self.assertEqual(explorer.archive_first_image(source), b"two")
        self.assertEqual(explorer.comic_page(self.roots, "0/comic.cbz", 0, cache).read_bytes(), b"two")

    def test_pdf_comic_renders_only_the_requested_page(self):
        """PDFのページ数取得では画像を作らず、指定したページだけキャッシュする。"""
        from PIL import Image

        source = self.share_a / "book.pdf"
        cache = self.share_a.parent / "comics"
        with Image.new("RGB", (80, 100), "white") as first, Image.new("RGB", (80, 150), "black") as second:
            first.save(source, save_all=True, append_images=[second])

        self.assertEqual(explorer.pdf_comic_info(source), 2)
        self.assertFalse(cache.exists())
        page = explorer.pdf_comic_page(source, 1, "screen", cache)
        with Image.open(io.BytesIO(page)) as image:
            self.assertGreater(image.height, image.width)
            self.assertEqual(image.getpixel((20, 20)), (0, 0, 0))
        self.assertEqual(len(list(cache.rglob("*.jpg"))), 1)
        self.assertEqual(explorer.pdf_comic_page(source, 1, "screen", cache), page)
        with self.assertRaises(explorer.ExplorerError):
            explorer.pdf_comic_page(source, 2, "screen", cache)

    def test_document_thumbs_show_first_page_or_excerpt(self):
        """PDFは先頭ページを、表紙のないEPUBは書名と本文をサムネイルにする。"""
        from PIL import Image

        with Image.new("RGB", (100, 150), "white") as image:
            image.save(self.share_a / "book.pdf")
        pdf = explorer.ensure_thumb(self.roots, "0/book.pdf", variant="grid2")
        with Image.open(pdf) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertGreater(image.height, image.width)

        source = self.share_a / "book.epub"
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("META-INF/container.xml", '<container><rootfile full-path="book.opf"/></container>')
            archive.writestr("book.opf", """
                <package><metadata><title>銀河 &amp; 星</title></metadata>
                  <manifest><item id="a" href="a.xhtml" media-type="application/xhtml+xml"/></manifest>
                  <spine><itemref idref="a"/></spine></package>
            """)
            archive.writestr("a.xhtml", "<html><body>夜汽車の本文</body></html>")
        epub = explorer.ensure_thumb(self.roots, "0/book.epub", variant="grid2")
        self.assertEqual(epub.suffix, ".svg")
        self.assertIn("銀河 &amp; 星", epub.read_text(encoding="utf-8"))
        self.assertIn("夜汽車の本文", epub.read_text(encoding="utf-8"))
        self.assertEqual(explorer.ensure_thumb(self.roots, "0/book.epub", variant="grid2"), epub)

    def test_pdf_grid_thumbs_sample_different_pages(self):
        """PDFの2×2と3×3で、同じ表紙を使わず全体から別々のページを選ぶ。"""
        from PIL import Image

        source = self.share_a / "book.pdf"
        pages = [Image.new("RGB", (80, 100), (index * 20,) * 3) for index in range(12)]
        try:
            pages[0].save(source, save_all=True, append_images=pages[1:])
        finally:
            for page in pages:
                page.close()
        old = explorer.thumb_path(source, "grid3")
        old.parent.mkdir()
        old.write_bytes(b"old cover")

        for columns, expected in ((2, [0, 60, 120, 180]), (3, [0, 20, 40, 80, 100, 120, 160, 180, 200])):
            with self.subTest(columns=columns):
                preview = explorer.ensure_thumb(self.roots, "0/book.pdf", variant=f"grid{columns}")
                self.assertNotEqual(preview, old)
                with Image.open(preview) as image:
                    width, height = image.width // columns, image.height // columns
                    values = [
                        image.getpixel((column * width + width // 2, row * height + height // 2))[0]
                        for row in range(columns) for column in range(columns)
                    ]
                self.assertEqual(values, expected)

    def test_comic_screen_page(self):
        """大きいページは長辺1600pxの縮小版を展開フォルダー内に作って使い回し、小さいページは元の画像を使う。"""
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillowがない環境")
        import io
        import zipfile

        def jpeg(size: tuple[int, int]) -> bytes:
            buffer = io.BytesIO()
            Image.new("RGB", size, "white").save(buffer, "JPEG")
            return buffer.getvalue()

        archive_path = self.share_a / "large.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("1.jpg", jpeg((2400, 3400)))
            archive.writestr("2.png", jpeg((800, 1200)))
        cache = self.share_a.parent / "comics"
        directory, _ = explorer.ensure_comic(self.roots, "0/large.zip", cache)
        large = explorer.comic_page(self.roots, "0/large.zip", 0, cache)
        screen = explorer.comic_screen_page(large)
        self.assertEqual(screen.parent, directory / explorer.COMIC_SCREEN_DIR_NAME)
        with Image.open(screen) as image:
            self.assertEqual(max(image.size), explorer.COMIC_SCREEN_MAX_SIDE)
            self.assertEqual(image.format, "JPEG")
        self.assertEqual(explorer.comic_screen_page(large), screen)
        small = explorer.comic_page(self.roots, "0/large.zip", 1, cache)
        self.assertEqual(explorer.comic_screen_page(small), small)

    def test_comic_cache_survives_rename(self):
        """リネームしても同じ展開を使い続ける（展開フォルダーはファイル番号・大きさ・更新日時で決まる）。"""
        import zipfile

        archive_path = self.share_a / "before.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("1.jpg", b"x")
        cache = self.share_a.parent / "comics"
        directory, _ = explorer.ensure_comic(self.roots, "0/before.zip", cache)
        archive_path.rename(self.share_a / "after.zip")
        self.assertEqual(explorer.ensure_comic(self.roots, "0/after.zip", cache)[0], directory)

    def test_comic_cache_keeps_recent(self):
        """展開は新しい順に指定冊数だけ残し、古いものから消す。"""
        import os
        import zipfile

        cache = self.share_a.parent / "comics"
        directories = []
        for index in range(3):
            archive_path = self.share_a / f"book{index}.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("1.jpg", b"x")
            directory, _ = explorer.ensure_comic(self.roots, f"0/book{index}.zip", cache, keep=2)
            os.utime(directory, (index + 1, index + 1))  # 開いた順に古い日時を付ける
            directories.append(directory)
        explorer._evict_comics(cache, 2)
        self.assertEqual([path.exists() for path in directories], [False, True, True])

    def test_comic_7z_uses_bsdtar(self):
        """7zはbsdtarで全展開する。"""
        import shutil
        import subprocess

        if not shutil.which("bsdtar"):
            self.skipTest("bsdtarがない環境")
        pages_dir = self.share_a.parent / "src"
        (pages_dir / "sub").mkdir(parents=True)
        (pages_dir / "sub" / "b.jpg").write_bytes(b"b")
        (pages_dir / "a.jpg").write_bytes(b"a")
        subprocess.run(
            ["bsdtar", "--format", "7zip", "-cf", str(self.share_a / "book.7z"), "-C", str(pages_dir), "."],
            check=True,
        )
        cache = self.share_a.parent / "comics"
        _, pages = explorer.ensure_comic(self.roots, "0/book.7z", cache)
        self.assertEqual(len(pages), 2)
        self.assertEqual(explorer.comic_page(self.roots, "0/book.7z", 0, cache).read_bytes(), b"a")

    def test_thumb_rejects_other_kinds(self):
        """動画・画像以外はサムネイルを作らない。"""
        with self.assertRaises(explorer.ExplorerError):
            explorer.ensure_thumb(self.roots, "0/memo.txt", self.connection)

    def test_parse_range(self):
        """Range指定を開始・終了に変換する。"""
        self.assertEqual(explorer._parse_range("bytes=0-9", 100), (0, 9))
        self.assertEqual(explorer._parse_range("bytes=-10", 100), (90, 99))
        with self.assertRaises(ValueError):
            explorer._parse_range("bytes=200-", 100)

    def test_sync_adds_new_files_by_dir_mtime(self):
        """同期は更新日時が変わったフォルダーの増減を台帳へ反映し、集計を状態に残す。"""
        new_file = self.share_a / "sub" / "new.jpg"
        new_file.write_bytes(b"new")
        sub = self.share_a / "sub"
        os.utime(sub, ns=(1, sub.stat().st_mtime_ns + 1_000_000_000))
        explorer._run_sync(self.roots, self.ledger_path)
        state = explorer.sync_state()
        self.assertFalse(state["running"])
        self.assertEqual(state["error"], "")
        self.assertEqual((state["result"]["added"], state["result"]["full_scans"]), (1, 0))
        self.assertIn(str(new_file), self.paths("files"))

    def test_sync_refuses_missing_root(self):
        """共有フォルダーが見つからなければ、消えたと誤判定しないよう同期しない。"""
        with self.assertRaises(explorer.ExplorerError):
            explorer.start_sync([self.share_a, self.share_a / "missing"], self.ledger_path)
        self.assertFalse(explorer.sync_state()["running"])

    def test_sync_reports_counts_only_for_known_stages(self):
        """フォルダー探索は総数未確定、一覧確定後は実数を同期状態に出す。"""
        received = []
        ledger.update_ledger(
            self.connection, [self.share_a], full=True, probe=lambda path: {}, progress=lambda text: None,
            report_progress=lambda folder, stage, done, total: received.append((folder, stage, done, total)),
        )
        self.assertIn((self.share_a, "scan", 0, None), received)
        file_states = [(done, total) for _, stage, done, total in received if stage == "files"]
        self.assertGreater(file_states[0][1], 0)
        self.assertEqual(file_states[0][0], 0)
        self.assertEqual(file_states[-1], (file_states[0][1], file_states[0][1]))
        self.assertIn((self.share_a, "ledger", 0, None), received)

    def test_shared_group_result_survives_reopening_and_rejects_unknown_id(self):
        """共有結果は保存され、別の結果IDや不正なパスへの読み替えを行わない。"""
        directory = self.ledger_path.parent / "similar-group-shares"
        snapshot = {
            "groups": [[{"path": "0/旅行.jpg", "size": 12, "mtime": 1},
                        {"path": "1/旅行.jpg", "size": 12, "mtime": 2}]],
            "processed": [],
            "originHash": "#0",
            "folderPath": "0",
            "description": "旅行",
        }
        result_id = explorer.save_shared_group_result(directory, snapshot)
        self.assertEqual(explorer.save_shared_group_result(directory, snapshot), result_id)
        self.assertEqual(explorer.load_shared_group_result(directory, result_id), snapshot)
        for invalid_id, status in (("0" * 64, 404), ("../ledger.sqlite3", 400)):
            with self.assertRaises(explorer.ExplorerError) as error:
                explorer.load_shared_group_result(directory, invalid_id)
            self.assertEqual(error.exception.status, status)

    def test_shared_search_result_restores_tabs_and_filters_replaced_files(self):
        """台帳の情報だけで検索タブと結果を復元し、同期で差し替えが分かった行を除く。"""
        directory = self.ledger_path.parent / "search-result-shares"
        folder = explorer.search_names(self.roots, self.connection, "sub", "0", {})["entries"][0]
        file = explorer.search_names(self.roots, self.connection, "memo", "0", {})["entries"][0]
        snapshot = {
            "mode": "search", "tab": "content", "contentStatus": "done", "originFolder": "0",
            "nameTruncated": False, "sorted": True, "sort": {"key": "mtime", "direction": "desc"},
            "nameEntries": [folder, file], "contentEntries": [{**file, "match": "content", "score": 0.86}],
        }
        result_id = explorer.save_shared_search_result(directory, snapshot)
        (self.share_a / "memo.txt").write_text("replacement", encoding="utf-8")
        with patch.object(explorer, "resolve_entry", side_effect=AssertionError("共有フォルダーへのアクセス")):
            self.assertEqual(explorer.load_shared_search_result(
                directory, result_id, self.roots, self.ledger_path,
            ), snapshot)
        ledger.update_ledger(self.connection, self.roots, full=True, probe=lambda path: {}, progress=lambda text: None)
        with patch.object(explorer, "resolve_entry", side_effect=AssertionError("共有フォルダーへのアクセス")):
            updated = explorer.load_shared_search_result(directory, result_id, self.roots, self.ledger_path)
        self.assertEqual(updated, {**snapshot, "nameEntries": [folder], "contentEntries": []})

    def test_shared_group_view_restores_legacy_rows_and_keeps_operations(self):
        """旧形式の共有結果を台帳から表示し、移動・削除の状態を同じURLで復元する。"""
        directory = self.ledger_path.parent / "similar-group-shares"
        paths = ["0/memo.txt", "0/sub/photo.jpg", "0/sub/deep/clip.mp4"]
        rows = explorer.similar_group_entries(self.roots, self.connection, paths, {})["entries"]
        snapshot = {
            "groups": [[{key: row[key] for key in ("path", "size", "mtime")} for row in rows]],
            "processed": [], "originHash": "#0", "folderPath": "0", "description": "検証",
        }
        result_id = explorer.save_shared_group_result(directory, snapshot)
        with patch.object(explorer, "resolve_entry", side_effect=AssertionError("共有フォルダーへのアクセス")):
            result = explorer.load_shared_group_view(directory, result_id, self.roots, self.ledger_path, {})
            self.assertEqual(result["entries"], rows)
            for path, status in zip(paths, ("削除済み", "移動済み")):
                explorer.save_shared_group_operations(directory, result_id, [{"path": path, "operationStatus": status}])
            result = explorer.load_shared_group_view(directory, result_id, self.roots, self.ledger_path, {})
        self.assertEqual(result["entries"], rows[2:])
        self.assertEqual([(row["path"], row["operationStatus"]) for row in result["processed"]],
                         [(paths[0], "削除済み"), (paths[1], "移動済み")])
        self.assertEqual(explorer.load_shared_group_result(directory, result_id), snapshot)


if __name__ == "__main__":
    unittest.main()
