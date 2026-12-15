"""実モデル・Qdrant環境を変更せず、ZIP対応の処理経路を確認する。"""

import importlib
import importlib.util
import io
import json
import sqlite3
import subprocess
import stat
import sys
import tempfile
import unittest
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

# 定数: テスト対象と、作業ファイルの保存先。
RAG_ROOT = Path(__file__).resolve().parents[1]


def _module(name: str, **attributes) -> ModuleType:
    """外部依存の代替に使うモジュールを作る。"""
    module = ModuleType(name)
    module.__dict__.update(attributes)
    return module


class FakeVector(list):
    """外部ライブラリなしでベクトルの受け渡しを確認する。"""

    def tolist(self) -> list:
        """登録・検索用の通常のリストへ変換する。"""
        return list(self)


class FakeEmbedder:
    """Embeddingの代替として、入力が利用できることだけを確認する。"""

    def embed_texts(self, texts) -> list:
        """テキストごとに固定のテストベクトルを返す。"""
        return [FakeVector([1.0]) for _ in texts]

    def embed_images(self, paths) -> list:
        """検索実行時まで一時ファイルが存在することを確認する。"""
        for path in paths:
            if not Path(path).is_file():
                raise AssertionError("Embedding前に一時ファイルが削除されています")
        return [FakeVector([1.0]) for _ in paths]


@contextmanager
def _fake_image(path):
    """画像デコーダーを代替し、登録の分岐とメタデータを確認する。"""
    if not Path(path).is_file():
        raise AssertionError("画像ファイルがありません")
    yield SimpleNamespace(size=(8, 6))


@contextmanager
def _fake_video(path):
    """動画処理を代替し、フレームとシーン情報の引き継ぎを確認する。"""
    if not Path(path).is_file():
        raise AssertionError("動画ファイルがありません")
    yield [
        SimpleNamespace(path=path, time=time, scene_start=0.0, scene_end=8.0)
        for time in (1.0, 6.0)
    ]


class ZipSupportTests(unittest.TestCase):
    """ZIPの登録、検索、プレビューと既存形式の回帰を確認する。"""

    @classmethod
    def setUpClass(cls):
        """設定と外部依存を隔離して実装モジュールを読み込む。"""
        cls.resources = ExitStack()
        cls.scratch = Path(cls.resources.enter_context(
            tempfile.TemporaryDirectory(prefix="zip-tests-", dir=RAG_ROOT / "output")
        ))
        config = _module(
            "rag_poc.config", COLLECTION_NAME="test", DATA_ROOT=cls.scratch, DATA_ROOTS=[cls.scratch],
            INDEX_STATE_PATH=cls.scratch / "state.sqlite3", MODEL_ID="test-model",
            MODEL_REVISION="test-revision", TEMP_ROOT=cls.scratch,
            TEXT_CHUNK_SIZE=1000, TEXT_CHUNK_OVERLAP=100,
        )
        models = _module(
            "qdrant_client.models", PointStruct=SimpleNamespace,
            FieldCondition=SimpleNamespace, Filter=SimpleNamespace, MatchValue=SimpleNamespace,
        )
        storage = _module("rag_poc.storage", **{
            name: Mock() for name in (
                "clear_collection", "delete_old_source_points", "delete_source_points", "ensure_collection",
                "open_client", "source_hash_exists", "upsert_points",
            )
        })
        cls.resources.enter_context(patch.dict(sys.modules, {
            "rag_poc.config": config,
            "rag_poc.embedding": _module("rag_poc.embedding", EmbeddingProvider=FakeEmbedder),
            "rag_poc.storage": storage,
            "rag_poc.video": _module("rag_poc.video", extract_video_frames=_fake_video),
            "qdrant_client": _module("qdrant_client", models=models),
            "qdrant_client.models": models,
            "numpy": _module("numpy", ndarray=list),
            "PIL": _module("PIL", Image=SimpleNamespace(open=_fake_image)),
        }))
        cls.resources.enter_context(patch.object(sys, "path", [str(RAG_ROOT / "src"), *sys.path]))
        cls.archive = importlib.import_module("rag_poc.archive")
        cls.indexer = importlib.import_module("rag_poc.indexer")
        cls.searcher = importlib.import_module("rag_poc.searcher")
        spec = importlib.util.spec_from_file_location("zip_test_ui", RAG_ROOT / "ui_server.py")
        cls.ui = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.ui)
        spec = importlib.util.spec_from_file_location("zip_test_cli", RAG_ROOT / "search.py")
        cls.cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.cli)

    @classmethod
    def tearDownClass(cls):
        """テスト用モジュールと作業ファイルを片付ける。"""
        cls.resources.close()

    def setUp(self):
        """テストごとに独立した入力と一時領域を用意する。"""
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.scratch)))
        self.data = self.root / "data"
        self.temporary = self.root / "tmp"
        self.data.mkdir()
        self.temporary.mkdir()
        self.zip_path = self.data / "資料.zip"
        self.state = self.root / "state.sqlite3"
        self.enterContext(patch.multiple(self.indexer, TEMP_ROOT=self.temporary, INDEX_STATE_PATH=self.state))
        self.enterContext(patch.object(self.searcher, "TEMP_ROOT", self.temporary))
        self.enterContext(patch.multiple(self.ui, DATA_ROOTS=[self.data], TEMP_ROOT=self.temporary))

    def write_zip(self, members):
        """指定した内部パスと内容でZIPを作成する。"""
        with ZipFile(self.zip_path, "w", compression=ZIP_DEFLATED) as archive:
            for name, content in members:
                archive.writestr(name, content)

    def points(self):
        """実際の登録処理を使ってZIPのポイントを作る。"""
        return self.indexer._create_points(
            self.zip_path, "zip", self.indexer._source_id(self.zip_path),
            self.indexer._file_hash(self.zip_path), "now", FakeEmbedder(),
        )

    def handler(self, range_value=None):
        """ネットワーク接続なしでHTTPハンドラーの出力を取得する。"""
        handler = object.__new__(self.ui.RAGRequestHandler)
        handler.headers = {"Range": range_value} if range_value else {}
        handler.wfile = io.BytesIO()
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.send_error = Mock()
        return handler

    def test_extract_supported_members_and_cleanup(self):
        """日本語の内部パスと対応形式を保ち、未対応形式を除外する。"""
        self.write_zip([
            ("./", ""), ("文書/", ""),
            ("文書/説明.txt", "説明文"), ("写真.PNG", b"image"),
            ("映像.mp4", b"video"), ("nested.zip", b"ignored"), ("note.docx", b"ignored"),
        ])
        with self.archive.extract_archive(self.zip_path, self.temporary) as members:
            self.assertEqual([item.name for item in members], ["文書/説明.txt", "写真.PNG", "映像.mp4"])
            paths = [item.path for item in members]
            self.assertEqual(paths[0].read_text(encoding="utf-8"), "説明文")
        self.assertTrue(all(not path.exists() for path in paths))
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_unsafe_paths_and_symlinks_rejected(self):
        """展開先外への参照とシンボリックリンクを拒否する。"""
        for name in ("../outside.txt", "/absolute.txt", "C:/drive.txt", "..\\outside.txt"):
            with self.subTest(name=name):
                self.write_zip([(name, "bad")])
                with self.assertRaises(ValueError):
                    with self.archive.extract_archive(self.zip_path, self.temporary):
                        self.fail("不正なZIPを受け付けました")
        info = ZipInfo("link.txt")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.write_zip([(info, "target")])
        with self.assertRaisesRegex(ValueError, "シンボリックリンク"):
            self.points()
        self.assertFalse((self.root / "outside.txt").exists())

    def test_limits_and_duplicate_paths_rejected(self):
        """サイズ・件数制限と正規化後の内部パス重複を確認する。"""
        self.write_zip([("a.txt", "1234"), ("b.txt", "5678")])
        for setting, value in (("MAX_MEMBER_BYTES", 3), ("MAX_ARCHIVE_BYTES", 7), ("MAX_ARCHIVE_ENTRIES", 1)):
            with self.subTest(setting=setting), patch.object(self.archive, setting, value):
                with self.assertRaises(ValueError):
                    with self.archive.extract_archive(self.zip_path, self.temporary):
                        self.fail("上限を超えたZIPを受け付けました")
        self.write_zip([("dir/a.txt", "first"), ("dir\\a.txt", "second")])
        with self.assertRaisesRegex(ValueError, "重複"):
            self.points()
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_encrypted_archive_rejected(self):
        """暗号化フラグ付きのZIPを展開前に拒否する。"""
        self.write_zip([("a.txt", "text")])
        data = bytearray(self.zip_path.read_bytes())
        local = data.index(b"PK\x03\x04")
        central = data.index(b"PK\x01\x02")
        data[local + 6] |= 1
        data[central + 8] |= 1
        self.zip_path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "暗号化"):
            self.points()

    def test_empty_unsupported_and_corrupt_archives_rejected(self):
        """検索・登録できないZIPを明示的なエラーにする。"""
        for members in ([], [("a.docx", "unsupported")], [("empty.txt", " ")]):
            with self.subTest(members=members):
                self.write_zip(members)
                with self.assertRaises(ValueError):
                    self.points()
        self.zip_path.write_bytes(b"not a zip")
        with self.assertRaisesRegex(ValueError, "ZIPを展開できません"):
            self.points()
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_points_keep_parent_metadata_and_distinct_ids(self):
        """内部ファイルのID衝突を防ぎ、親ZIPと種別情報を保持する。"""
        self.write_zip([("a.txt", "first"), ("b.txt", "second"), ("image.png", b"image"), ("video.mp4", b"video")])
        points = self.points()
        self.assertEqual(len(points), 5)
        self.assertEqual(len({point.id for point in points}), 5)
        self.assertEqual([point.id for point in points], [point.id for point in self.points()])
        self.assertEqual({point.payload["file"] for point in points}, {str(self.zip_path.resolve())})
        self.assertEqual({point.payload["source_id"] for point in points}, {self.indexer._source_id(self.zip_path)})
        self.assertEqual({point.payload["type"] for point in points}, {"text", "image", "video_frame"})
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_archive_images_and_frames_are_embedded_together(self):
        """書庫内の画像と動画フレームは1回のembed_imagesにまとめ、IDは従来どおりにする。"""
        self.write_zip([("a.png", b"a"), ("note.txt", "text"), ("b.png", b"b"), ("v.mp4", b"video")])
        calls = []

        class RecordingEmbedder(FakeEmbedder):
            """embed_imagesの呼び出しを記録する。"""

            def embed_images(self, paths):
                """呼び出しごとの枚数を記録する。"""
                calls.append(len(paths))
                return super().embed_images(paths)

        source_id = self.indexer._source_id(self.zip_path)
        file_hash = self.indexer._file_hash(self.zip_path)
        points = self.indexer._create_points(
            self.zip_path, "zip", source_id, file_hash, "now", RecordingEmbedder()
        )
        self.assertEqual(calls, [4])
        self.assertEqual(
            [point.payload["archive_member"] for point in points],
            ["a.png", "note.txt", "b.png", "v.mp4", "v.mp4"],
        )
        inner = self.indexer._point_id(source_id, "image", "image")
        self.assertEqual(
            points[0].id, self.indexer._point_id(source_id, "zip", f"{file_hash}:a.png:{inner}")
        )
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_next_file_is_prepared_while_embedding(self):
        """1件目をEmbeddingしている間に、2件目の展開が別スレッドで始まる。"""
        import threading

        first, second = self.data / "a.zip", self.data / "b.zip"
        for path in (first, second):
            with ZipFile(path, "w") as archive:
                archive.writestr("x.png", path.name)
        second_started = threading.Event()
        overlapped = []
        real_prepare = self.indexer._prepare_source

        def prepare(path, kind, stack):
            """2件目の準備開始を記録する。"""
            if Path(path) == second:
                second_started.set()
            return real_prepare(path, kind, stack)

        class WaitingEmbedder(FakeEmbedder):
            """1件目の計算中に、2件目の準備が始まるのを待つ。"""

            def embed_images(self, paths):
                """最初の呼び出しで2件目の準備開始を待つ。"""
                if not overlapped:
                    overlapped.append(second_started.wait(5))
                return super().embed_images(paths)

        with patch.multiple(
            self.indexer, open_client=Mock(return_value=Mock()), upsert_points=Mock(),
            delete_old_source_points=Mock(), source_hash_exists=Mock(return_value=False),
            _prepare_source=prepare, EmbeddingProvider=WaitingEmbedder,
        ):
            summary = self.indexer.index_directory(self.data)
        self.assertEqual(overlapped, [True])
        self.assertEqual(summary["indexed"], 2)
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_slow_preparation_does_not_block_later_files(self):
        """準備に時間がかかるファイルがあっても、準備の終わった後ろのファイルから登録する。"""
        import threading

        slow, fast = self.data / "a.txt", self.data / "b.txt"
        slow.write_text("slow", encoding="utf-8")
        fast.write_text("fast", encoding="utf-8")
        fast_done = threading.Event()
        order = []
        real_prepare = self.indexer._prepare_source

        def prepare(path, kind, stack):
            """1件目は、2件目の登録が終わるまで準備を終えない。"""
            if Path(path) == slow:
                fast_done.wait(5)
            return real_prepare(path, kind, stack)

        def upsert(client, points):
            """登録順を記録する。"""
            name = Path(points[0].payload["file"]).name
            order.append(name)
            if name == "b.txt":
                fast_done.set()

        with patch.multiple(
            self.indexer, open_client=Mock(return_value=Mock()), upsert_points=upsert,
            delete_old_source_points=Mock(), source_hash_exists=Mock(return_value=False),
            _prepare_source=prepare,
        ):
            summary = self.indexer.index_directory(self.data)
        self.assertEqual(order, ["b.txt", "a.txt"])
        self.assertEqual(summary["indexed"], 2)

    def test_check_phase_reports_progress_and_breakdown(self):
        """変更確認中は確認件数を通知し、終了時に登録が必要な件数と変更なしの件数を出す。"""
        (self.data / "a.txt").write_text("a", encoding="utf-8")
        (self.data / "b.txt").write_text("b", encoding="utf-8")
        events = []
        with patch.multiple(
            self.indexer, open_client=Mock(return_value=Mock()), upsert_points=Mock(),
            delete_old_source_points=Mock(), source_hash_exists=Mock(return_value=False),
        ):
            self.indexer.index_directory(self.data, progress_callback=events.append)
        checks = [event["checked"] for event in events if event.get("phase") == "check"]
        self.assertEqual(checks, [1, 2])
        completed = [event for event in events if event["event"] == "check_completed"]
        self.assertEqual(completed[0]["message"], "変更確認が終わりました。登録が必要: 2件、変更なし: 0件")

        state = self.ui.INDEX_JOB_STATE
        self.ui._record_index_progress({"event": "file_started", "phase": "check", "checked": 3, "total": 9, "path": "/x/c.txt"})
        self.assertEqual((state["phase"], state["checked"], state["current_file"]), ("check", 3, "c.txt"))
        self.ui._record_index_progress({"event": "check_completed", "message": ""})
        self.assertEqual(state["phase"], "index")
        self.ui._record_index_progress({"event": "file_started", "phase": "index", "path": "/x/d.txt"})
        self.assertEqual((state["phase"], state["checked"]), ("index", 3))

    def test_stat_source_matches_resolve_and_returns_errors(self):
        """変更確認のファイル情報は、resolveと同じ実パス・IDになり、失敗は例外として返す。"""
        target = self.data / "real.txt"
        target.write_text("real", encoding="utf-8")
        resolved, info = self.indexer._stat_source(target)
        self.assertEqual(resolved, target.resolve())
        self.assertEqual(info.st_size, 4)
        self.assertEqual(self.indexer._source_id_for_resolved(resolved), self.indexer._source_id(target))
        self.assertIsInstance(self.indexer._stat_source(self.data / "missing.txt"), FileNotFoundError)

    def test_prepare_error_is_recorded_and_others_continue(self):
        """準備スレッドでのエラーはそのファイルだけ記録し、他は登録して一時領域も残さない。"""
        (self.data / "bad.zip").write_bytes(b"not a zip")
        (self.data / "good.txt").write_text("good", encoding="utf-8")
        with patch.multiple(
            self.indexer, open_client=Mock(return_value=Mock()), upsert_points=Mock(),
            delete_old_source_points=Mock(), source_hash_exists=Mock(return_value=False),
        ):
            summary = self.indexer.index_directory(self.data)
        self.assertEqual(summary["indexed"], 1)
        self.assertEqual([Path(error["path"]).name for error in summary["errors"]], ["bad.zip"])
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_incremental_update_replaces_all_old_members(self):
        """SQLiteの親一行でスキップを判定し、更新時に旧内部ファイルを除去する。"""
        self.write_zip([("old.txt", "old"), ("removed.txt", "removed")])
        stored = {}

        def upsert(client, points):
            """登録されたポイントをテスト用のメモリーへ保存する。"""
            stored.update((point.id, point) for point in points)

        def remove_old(client, source_id, file_hash):
            """同じZIPに属する旧ハッシュのポイントを除去する。"""
            for point_id, point in list(stored.items()):
                if point.payload["source_id"] == source_id and point.payload["file_hash"] != file_hash:
                    del stored[point_id]

        def source_exists(client, source_id, file_hash):
            """登録済みの親IDとハッシュが一致するか確認する。"""
            return any(point.payload["source_id"] == source_id and point.payload["file_hash"] == file_hash for point in stored.values())

        with patch.multiple(
            self.indexer, open_client=Mock(return_value=Mock()),
            upsert_points=upsert, delete_old_source_points=remove_old,
            source_hash_exists=source_exists,
        ):
            first = self.indexer.index_directory(self.data)
            with closing(sqlite3.connect(self.state)) as connection:
                connection.execute("UPDATE indexed_files SET index_version = ''")
                connection.commit()
            legacy = self.indexer.index_directory(self.data)
            self.assertEqual(legacy["indexed"], 1)
            second = self.indexer.index_directory(self.data)
            self.assertEqual((first["indexed"], second["skipped"]), (1, 1))
            self.write_zip([("new.txt", "updated")])
            updated = self.indexer.index_directory(self.data)
            self.assertEqual(updated["indexed"], 1)
            self.assertEqual({point.payload["archive_member"] for point in stored.values()}, {"new.txt"})
            self.zip_path.write_bytes(b"invalid")
            failed = self.indexer.index_directory(self.data)
            self.assertEqual(len(failed["errors"]), 1)
            self.assertEqual({point.payload["archive_member"] for point in stored.values()}, {"new.txt"})
        with closing(sqlite3.connect(self.state)) as connection:
            rows = connection.execute("SELECT file_path FROM indexed_files").fetchall()
        self.assertEqual(rows, [(str(self.zip_path.resolve()),)])

    def test_incremental_update_prunes_missing_and_skips_unchanged(self):
        """差分更新は未変更をハッシュ計算なしで飛ばし、消えたファイルの登録だけ削除する。"""
        second_root = self.root / "second"
        second_root.mkdir()
        keep = self.data / "keep.txt"
        gone = second_root / "gone.txt"
        keep.write_text("keep", encoding="utf-8")
        gone.write_text("gone", encoding="utf-8")
        stored = {}
        removed = []

        def upsert(client, points):
            """登録されたポイントを保持する。"""
            stored.update((point.id, point) for point in points)

        def exists(client, source_id, file_hash):
            """登録済みの親IDとハッシュが一致するか確認する。"""
            return any(
                point.payload["source_id"] == source_id and point.payload["file_hash"] == file_hash
                for point in stored.values()
            )

        with patch.multiple(
            self.indexer, open_client=Mock(return_value=Mock()), upsert_points=upsert,
            delete_old_source_points=Mock(), source_hash_exists=exists,
            delete_source_points=lambda client, source_id: removed.append(source_id),
        ):
            first = self.indexer.index_directory([self.data, second_root], prune_missing=True)
            self.assertEqual(first["indexed"], 2)
            gone.unlink()
            with patch.object(self.indexer, "_file_hash", side_effect=AssertionError("再計算しない")):
                second = self.indexer.index_directory([self.data, second_root], prune_missing=True)
        self.assertEqual((second["skipped"], second["removed"]), (1, 1))
        self.assertEqual(removed, [self.indexer._source_id(gone)])
        with closing(sqlite3.connect(self.state)) as connection:
            rows = [row[0] for row in connection.execute("SELECT file_path FROM indexed_files")]
        self.assertEqual(rows, [str(keep.resolve())])

    def test_unreadable_folder_is_recorded_and_not_pruned(self):
        """一覧を読めないフォルダーはエラーに記録し、配下の登録は消さずに続ける。"""
        readable = self.data / "ok.txt"
        readable.write_text("ok", encoding="utf-8")
        broken = self.data / "broken"
        broken.mkdir()
        inside = broken / "old.txt"
        inside.write_text("old", encoding="utf-8")
        removed = []
        real_walk = self.indexer.os.walk

        def walk(root, onerror=None):
            """brokenフォルダーだけ一覧の読み取りエラーにする。"""
            for current, directories, files in real_walk(root):
                if Path(current) == broken:
                    onerror(OSError(5, "Input/output error", str(broken)))
                    continue
                yield current, directories, files

        stored = {}
        with patch.multiple(
            self.indexer, open_client=Mock(return_value=Mock()),
            upsert_points=lambda client, points: stored.update((p.id, p) for p in points),
            delete_old_source_points=Mock(), source_hash_exists=Mock(return_value=False),
            delete_source_points=lambda client, source_id: removed.append(source_id),
        ):
            self.indexer.index_directory(self.data, prune_missing=True)
            with patch.object(self.indexer.os, "walk", side_effect=walk):
                summary = self.indexer.index_directory(self.data, prune_missing=True)
        self.assertEqual(removed, [])
        self.assertTrue(any(str(broken) in error["path"] for error in summary["errors"]))

    def test_rar_is_listed_checked_and_extracted_with_bsdtar(self):
        """RARはbsdtarの一覧で件数・サイズを検査してから展開し、対象形式だけ返す。"""
        rar_path = self.data / "book.rar"
        rar_path.write_bytes(b"rar")

        def run(command, **kwargs):
            """bsdtarの一覧と展開を代替する。"""
            if command[1] == "-tvf":
                listing = (
                    "-rw-r--r--  0 0      0      3 Jan  1  2020 book/001.png\n"
                    "-rw-r--r--  0 0      0      4 Jan  1  2020 book/readme.html\n"
                )
                return subprocess.CompletedProcess(command, 0, listing.encode("utf-8"), b"")
            target = Path(command[command.index("-C") + 1]) / "book"
            target.mkdir(parents=True)
            (target / "001.png").write_bytes(b"png")
            (target / "readme.html").write_bytes(b"html")
            return subprocess.CompletedProcess(command, 0, b"", b"")

        with patch.object(self.archive.subprocess, "run", side_effect=run):
            with self.archive.extract_archive(rar_path, self.temporary) as members:
                self.assertEqual([(member.name, member.kind) for member in members], [("book/001.png", "image")])
                self.assertEqual(members[0].path.read_bytes(), b"png")
        self.assertEqual(list(self.temporary.iterdir()), [])
        self.assertEqual(self.indexer._file_kind(rar_path), "zip")

    def test_split_and_oversized_rar_are_rejected(self):
        """分割RARと、上限を超えるRARは展開しない。"""
        with self.assertRaisesRegex(ValueError, "分割RAR"):
            with self.archive.extract_archive(self.data / "x.part1.rar", self.temporary):
                pass
        big = f"-rw-r--r--  0 0      0 {2 * 1024 ** 3} Jan  1  2020 huge.png\n".encode("utf-8")
        with patch.object(
            self.archive.subprocess, "run",
            return_value=subprocess.CompletedProcess([], 0, big, b""),
        ):
            with self.assertRaisesRegex(ValueError, "上限"):
                with self.archive.extract_archive(self.data / "huge.rar", self.temporary):
                    pass

    def test_paths_in_any_search_root_are_served(self):
        """検索対象フォルダーが複数あれば、どれの配下でも配信対象にする。"""
        second = self.root / "second"
        second.mkdir()
        target = second / "a.txt"
        target.write_text("a", encoding="utf-8")
        outside = self.root / "outside.txt"
        outside.write_text("o", encoding="utf-8")
        with patch.object(self.ui, "DATA_ROOTS", [self.data, second]):
            self.assertEqual(self.ui._resolve_in_data_roots(str(target)), target.resolve())
            with self.assertRaises(ValueError):
                self.ui._resolve_in_data_roots(str(outside))

    def test_search_groups_archive_and_keeps_regular_results(self):
        """ZIP内の複数ヒットをまとめ、通常ファイルの検索を維持する。"""
        self.write_zip([("a.txt", "first"), ("b.txt", "second")])
        points = self.points()
        scored = [SimpleNamespace(id=point.id, payload=point.payload, score=score) for point, score in zip(points, (0.6, 0.9))]
        scored.append(SimpleNamespace(id="regular", payload={"file": "normal.txt", "type": "text", "text": "normal"}, score=0.8))
        client = Mock()
        client.query_points.return_value = SimpleNamespace(points=scored)
        with patch.object(self.searcher, "open_client", return_value=client):
            for result in (self.searcher.search("text", "query"), self.searcher.search_many([("text", "query")])):
                self.assertEqual(len(result["results"]), 2)
                self.assertEqual(result["results"][0]["archive_member"], "b.txt")
                self.assertEqual(result["results"][1]["path"], "normal.txt")

    def test_zip_queries_preserve_media_filters_and_cleanup(self):
        """ZIPの各入力種別に従う検索フィルターと一時ファイル寿命を確認する。"""
        self.write_zip([("a.txt", "x" * 1100), ("image.png", b"image"), ("video.mp4", b"video")])
        client = Mock()
        client.query_points.return_value = SimpleNamespace(points=[])
        with patch.object(self.searcher, "open_client", return_value=client):
            result = self.searcher.search("zip", str(self.zip_path))
        self.assertEqual(result["query_type"], "zip")
        filters = [
            {condition.match.value for condition in call.kwargs["query_filter"].should}
            for call in client.query_points.call_args_list
        ]
        self.assertEqual(filters, [
            {"text", "image", "video_frame", "pdf_page"}, {"text", "image", "video_frame", "pdf_page"},
            {"image", "video_frame", "pdf_page"}, {"video_frame"}, {"video_frame"},
        ])
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_zip_query_type_override_and_failure_cleanup(self):
        """CLIの対象指定を維持し、検索エラー時も一時領域を解放する。"""
        self.write_zip([("image.png", b"image")])
        client = Mock()
        client.query_points.return_value = SimpleNamespace(points=[])
        with patch.object(self.searcher, "open_client", return_value=client):
            self.searcher.search("zip", str(self.zip_path), type_values=["image"])
            selected = client.query_points.call_args.kwargs["query_filter"].should
            self.assertEqual({condition.match.value for condition in selected}, {"image"})
            client.query_points.side_effect = RuntimeError("expected query failure")
            with self.assertRaisesRegex(RuntimeError, "expected query failure"):
                self.searcher.search("zip", str(self.zip_path))
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_preview_member_range_and_regular_file(self):
        """ZIP内部と通常ファイルの取得、およびRange配信を確認する。"""
        self.write_zip([("文書/note.txt", "0123456789"), ("image.png", b"png-data")])
        handler = self.handler("bytes=2-5")
        handler._serve_data_file(str(self.zip_path), member_name="文書/note.txt")
        handler.send_response.assert_called_with(206)
        self.assertEqual(handler.wfile.getvalue(), b"2345")
        self.assertEqual(list(self.temporary.iterdir()), [])
        handler = self.handler()
        handler._serve_data_file(str(self.zip_path), member_name="image.png")
        self.assertEqual(handler.wfile.getvalue(), b"png-data")
        regular = self.data / "normal.txt"
        regular.write_bytes(b"normal")
        handler = self.handler()
        handler._serve_data_file(str(regular))
        handler.send_response.assert_called_with(200)
        self.assertEqual(handler.wfile.getvalue(), b"normal")

    def test_preview_rejects_invalid_member_and_outside_archive(self):
        """不正な内部パスとdata外のZIPへのアクセスを拒否する。"""
        self.write_zip([("a.txt", "text")])
        for name in ("../outside.txt", "missing.txt"):
            handler = self.handler()
            handler._serve_data_file(str(self.zip_path), member_name=name)
            handler.send_response.assert_called_with(400)
            self.assertIn("error", json.loads(handler.wfile.getvalue()))
        outside = self.root / "outside.zip"
        outside.write_bytes(self.zip_path.read_bytes())
        handler = self.handler()
        handler._serve_data_file(str(outside), member_name="a.txt")
        handler.send_error.assert_called_with(404)
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_video_preview_cache_survives_reextraction(self):
        """再展開で一時パスが変わっても、動画変換キャッシュを再利用する。"""
        self.write_zip([("clip.mp4", b"video")])

        def convert(command, **kwargs):
            """FFmpeg出力を代替して変換処理の呼び出し回数を確認する。"""
            Path(command[-1]).write_bytes(b"webm")
            return SimpleNamespace(returncode=0)

        with patch.object(self.ui.subprocess, "run", side_effect=convert) as run:
            for _ in range(2):
                handler = self.handler()
                handler._serve_data_file(str(self.zip_path), "webm", "clip.mp4")
                handler.send_response.assert_called_with(200)
                self.assertEqual(handler.wfile.getvalue(), b"webm")
            self.assertEqual(run.call_count, 1)

    @contextmanager
    def fake_pdf_pages(self, path, temporary_root):
        """PDF描画を代替し、ページ情報を登録・検索へ渡す。"""
        with tempfile.TemporaryDirectory(dir=temporary_root) as directory:
            pages = []
            for number in (1, 2):
                image = Path(directory) / f"{number}.jpg"
                image.write_bytes(b"page image")
                pages.append(SimpleNamespace(path=image, number=number, page_count=2))
            yield iter(pages)

    def test_pdf_pages_and_archive_metadata(self):
        """PDFのページ番号と、ZIP内PDFの親情報を保持する。"""
        pdf_path = self.data / "report.pdf"
        pdf_path.write_bytes(b"pdf fixture")
        with patch.object(self.indexer, "render_pdf_pages", self.fake_pdf_pages):
            points = self.indexer._create_points(pdf_path, "pdf", "pdf-source", "hash", "now", FakeEmbedder())
            self.assertEqual([point.payload["page"] for point in points], [1, 2])
            self.assertEqual({point.payload["page_count"] for point in points}, {2})
            self.assertEqual(len({point.id for point in points}), 2)
            self.write_zip([("docs/report.pdf", pdf_path.read_bytes())])
            archived = self.points()
            self.assertEqual({point.payload["archive_member"] for point in archived}, {"docs/report.pdf"})
            self.assertEqual({point.payload["file"] for point in archived}, {str(self.zip_path.resolve())})
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_pdf_query_and_best_page(self):
        """PDFを画像クエリとして使い、結果をPDF単位で最良ページへまとめる。"""
        pdf_path = self.data / "report.pdf"
        pdf_path.write_bytes(b"pdf fixture")
        client = Mock()
        client.query_points.return_value = SimpleNamespace(points=[
            SimpleNamespace(id="first", score=0.5, payload={"file": str(pdf_path), "type": "pdf_page", "page": 1, "page_count": 2}),
            SimpleNamespace(id="second", score=0.9, payload={"file": str(pdf_path), "type": "pdf_page", "page": 2, "page_count": 2}),
        ])
        with patch.object(self.searcher, "render_pdf_pages", self.fake_pdf_pages), patch.object(
            self.searcher, "open_client", return_value=client
        ):
            result = self.searcher.search("pdf", str(pdf_path))
            self.assertEqual(len(result["results"]), 1)
            self.assertEqual(result["results"][0]["page"], 2)
            self.assertEqual(result["results"][0]["type"], "pdf")
            conditions = client.query_points.call_args.kwargs["query_filter"].should
            self.assertEqual({condition.match.value for condition in conditions}, {"image", "video_frame", "pdf_page"})
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_pdf_preview_and_upload(self):
        """PDFの配信形式と、アップロードを画像PDF検索へ渡す経路を確認する。"""
        pdf_path = self.data / "report.pdf"
        pdf_path.write_bytes(b"%PDF-test")
        handler = self.handler()
        handler._serve_data_file(str(pdf_path))
        self.assertEqual(handler.wfile.getvalue(), pdf_path.read_bytes())
        handler.send_header.assert_any_call("Content-Type", "application/pdf")
        handler = self.handler()
        handler.path = "/api/search"
        handler._read_multipart = Mock(return_value=("", [("report.pdf", pdf_path.read_bytes())]))
        with patch.object(self.ui, "search_many", return_value={"results": []}) as search_many:
            handler.do_POST()
            self.assertEqual(search_many.call_args.args[0][0][0], "pdf")
        output = io.StringIO()
        with patch.object(sys, "argv", ["search.py", "--pdf", str(pdf_path)]), patch.object(
            self.cli, "search", return_value={"results": []}
        ) as search, patch.object(sys, "stdout", output):
            self.assertEqual(self.cli.main(), 0)
            self.assertEqual(search.call_args.kwargs["query_kind"], "pdf")

    def test_ui_upload_and_cli_accept_zip(self):
        """画面のアップロードとCLIのZIP引数を検索処理へ渡す。"""
        self.write_zip([("a.txt", "query")])
        handler = self.handler()
        handler.path = "/api/search"
        handler._read_multipart = Mock(return_value=("", [("query.zip", self.zip_path.read_bytes())]))
        with patch.object(self.ui, "search_many", return_value={"results": []}) as search_many:
            handler.do_POST()
            self.assertEqual(search_many.call_args.args[0][0][0], "zip")
            handler.send_response.assert_called_with(200)
        output = io.StringIO()
        with patch.object(sys, "argv", ["search.py", "--zip", str(self.zip_path)]), patch.object(
            self.cli, "search", return_value={"results": []}
        ) as search, patch.object(sys, "stdout", output):
            self.assertEqual(self.cli.main(), 0)
            self.assertEqual(search.call_args.kwargs["query_kind"], "zip")
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_file_details_size_and_cached_duration(self):
        """サイズを付け、動画の長さはffprobe結果をキャッシュし、ZIP内・対象外は長さを出さない。"""
        video = self.data / "movie.mp4"
        video.write_bytes(b"x" * 2048)
        self.write_zip([("a.mp4", b"v")])
        outside = self.root / "outside.mp4"
        outside.write_bytes(b"o")
        completed = SimpleNamespace(returncode=0, stdout="83.4\n", stderr="")
        self.enterContext(patch.object(self.ui, "DURATION_CACHE", {}))
        with patch.object(self.ui.subprocess, "run", return_value=completed) as run:
            first = self.ui._with_file_details({"path": str(video), "type": "video"})
            second = self.ui._with_file_details({"path": str(video), "type": "video"})
            member = self.ui._with_file_details(
                {"path": str(self.zip_path), "type": "video", "archive_member": "a.mp4"}
            )
            missing = self.ui._with_file_details({"path": str(outside), "type": "video"})
        self.assertEqual((first["size"], first["duration"]), (2048, 83.4))
        self.assertEqual(second["duration"], 83.4)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(member["size"], self.zip_path.stat().st_size)
        self.assertIsNone(member["duration"])
        self.assertEqual((missing["size"], missing["duration"]), (None, None))


if __name__ == "__main__":
    unittest.main()
