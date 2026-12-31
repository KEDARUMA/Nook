"""ファイルマネージャーRAG（ファイル名検索・登録状態の追従・差分登録・内容検索のまとめ）を確認する。

モデル・Qdrantには接続せず、埋め込みとQdrantは偽物に差し替える。
"""

import errno
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import types
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

# 定数: 対象実装の場所。
RAG_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAG_ROOT))
sys.path.insert(0, str(RAG_ROOT / "src"))

from file_manager import server as explorer  # noqa: E402
from file_manager import ledger  # noqa: E402
from file_manager.content_search import grouping as rag_grouping  # noqa: E402
from file_manager.content_search import indexer as rag_indexer  # noqa: E402
from file_manager.content_search import job as rag_job  # noqa: E402
from file_manager.content_search import names as rag_names  # noqa: E402
from file_manager.content_search import search as rag_search  # noqa: E402
from file_manager.content_search import state as rag_state  # noqa: E402


class FakeVector(list):
    """tolist()を持つベクトルの代わり。"""

    def tolist(self):
        return list(self)


class FakeEmbedder:
    """テキスト・画像を固定のベクトルにする。"""

    def embed_texts(self, texts):
        return [FakeVector([1.0, 0.0]) for _ in texts]

    embed_queries = embed_texts

    def embed_images(self, paths):
        return [FakeVector([0.0, 1.0]) for _ in paths]

    embed_zip_images = embed_images


class FakePoint:
    """Qdrantのポイントの代わり（登録・検索の両方に使う）。"""

    def __init__(self, id=None, vector=None, payload=None, score=0.0):  # noqa: A002
        self.id = id
        self.vector = vector
        self.payload = payload
        self.score = score


class FakeClient:
    """登録したポイントを覚え、内積で検索するQdrantの代わり。"""

    def __init__(self, points):
        self.points = points

    def query_points(self, collection_name, query, query_filter, limit, with_payload, score_threshold=None):
        scored = [
            FakePoint(payload=point.payload, score=sum(a * b for a, b in zip(query, point.vector)))
            for point in self.points.values()
        ]
        if score_threshold is not None:
            scored = [point for point in scored if point.score >= score_threshold]
        scored.sort(key=lambda point: point.score, reverse=True)
        return types.SimpleNamespace(points=scored[:limit])

    def close(self):
        pass

    def scroll(self, collection_name, scroll_filter, limit, offset, with_payload, with_vectors):
        """内容IDで絞ったポイントを指定件数ずつ返す。"""
        points = [point for point in self.points.values() if point.payload["content_id"] in scroll_filter]
        start = offset or 0
        end = start + limit
        return points[start:end], end if end < len(points) else None


def install_fakes(points: dict, deleted: list) -> None:
    """Qdrant・モデルのモジュールを偽物に差し替える（実物は読み込まない）。"""
    models = types.ModuleType("qdrant_client.models")
    models.PointStruct = FakePoint
    package = types.ModuleType("qdrant_client")
    package.models = models
    sys.modules["qdrant_client"] = package
    sys.modules["qdrant_client.models"] = models

    store = types.ModuleType("file_manager.content_search.store")
    store.COLLECTION_NAME = "test"
    store.Point = FakePoint
    store.open_client = lambda state_path: FakeClient(points)
    store.prepare_write = lambda client: None
    store.maintain = lambda client: None

    def upsert_points(client, new_points):
        for point in new_points:
            points[point.id] = point

    def delete_contents(client, content_ids):
        deleted.extend(content_ids)
        for key in [key for key, point in points.items() if point.payload["content_id"] in content_ids]:
            del points[key]

    store.upsert_points = upsert_points
    store.delete_contents = delete_contents
    store.content_filter = lambda content_ids, exclude=None: content_ids
    store.content_vectors = lambda client, content_id, limit: [
        point for point in points.values() if point.payload["content_id"] == content_id
    ]
    sys.modules["file_manager.content_search.store"] = store

    embedder = types.ModuleType("file_manager.content_search.embedder")
    embedder.get_embedder = lambda: FakeEmbedder()
    sys.modules["file_manager.content_search.embedder"] = embedder


class NameSearchTests(unittest.TestCase):
    """ファイル名の正規化と一致範囲。"""

    def test_normalize_ignores_width_case_and_kana(self):
        """全角半角・大文字小文字・ひらがなカタカナを区別しない。"""
        self.assertEqual(rag_names.match_ranges("ＡＢＣ_カタカナ.txt", rag_names.split_terms("abc かたかな")),
                         [[0, 3], [4, 8]])

    def test_all_terms_required(self):
        """空白区切りの語はすべて含む必要がある。"""
        self.assertIsNone(rag_names.match_ranges("赤い車.jpg", rag_names.split_terms("赤い 青い")))

    def test_halfwidth_kana_maps_to_original_chars(self):
        """半角カナの濁点（2文字→1文字）でも元の文字の範囲を返す。"""
        self.assertEqual(rag_names.match_ranges("ｶﾞｲﾄﾞ.pdf", rag_names.split_terms("がいど")), [[0, 5]])


class ZipPreprocessTests(unittest.TestCase):
    """ZIPの次の画像バッチを推論中に準備する。"""

    def test_next_batch_is_prepared_while_current_batch_is_encoded(self):
        """CPUは1バッチだけ先読みし、ページの順序も維持する。"""
        import numpy as np
        from file_manager.content_search.embedder import LockedEmbedder

        next_ready = threading.Event()
        third_started = threading.Event()

        def prepare(paths):
            """バッチの開始を通知し、画像パスをテスト用の数値へ変換する。"""
            values = [int(path.stem) for path in paths]
            if values[0] == 4:
                next_ready.set()
            if values[0] == 8:
                third_started.set()
            return values

        def encode(values):
            """先読みの進み具合をGPUの処理中に確認する。"""
            if values[0] == 0:
                self.assertTrue(next_ready.wait(timeout=5))
                self.assertFalse(third_started.is_set())
            return np.array(values)

        model = types.SimpleNamespace(prepare_images=prepare, embed_prepared_images=encode)
        paths = [Path(f"{index}.jpg") for index in range(9)]
        self.assertEqual(LockedEmbedder(model).embed_zip_images(paths).tolist(), list(range(9)))


class ExplorerRagTests(unittest.TestCase):
    """台帳を使ったファイル名検索、操作の追従、差分登録、内容検索のまとめ。"""

    def setUp(self):
        """共有フォルダー2つと台帳・登録状態DBを用意する。"""
        base = Path(self.enterContext(tempfile.TemporaryDirectory(dir=RAG_ROOT / "output")))
        self.share_a = base / "share_a"
        self.share_b = base / "share_b"
        (self.share_a / "旅行" / "海").mkdir(parents=True)
        (self.share_a / ".thumb").mkdir()
        self.share_b.mkdir()
        (self.share_a / "旅行" / "海" / "beach.jpg").write_bytes(b"jpg-beach")
        (self.share_a / "旅行" / "memo.txt").write_text("夏の海の思い出", encoding="utf-8")
        (self.share_a / ".thumb" / "旅行.jpg").write_bytes(b"thumb")
        (self.share_a / "other.txt").write_text("別の文章", encoding="utf-8")
        self.roots = [self.share_a, self.share_b]
        self.ledger_path = base / "ledger.sqlite3"
        self.state_path = base / "rag.sqlite3"
        self.connection = ledger.connect(self.ledger_path)
        self.addCleanup(self.connection.close)
        self.update_ledger()
        self.points: dict = {}
        self.deleted: list = []
        saved = {name: sys.modules.get(name) for name in (
            "qdrant_client", "qdrant_client.models", "file_manager.content_search.store", "file_manager.content_search.embedder"
        )}

        def restore():
            for name, module in saved.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module

        self.addCleanup(restore)
        install_fakes(self.points, self.deleted)

    def update_ledger(self):
        """台帳を実ファイルに合わせる。"""
        ledger.update_ledger(self.connection, self.roots, probe=lambda path: {}, progress=lambda text: None, full=True)

    def test_epub_points_follow_reading_order(self):
        """EPUBの検索ポイントに本文と、表示順に基づく章番号が入る。"""
        from zipfile import ZipFile

        book = self.share_a / "book.epub"
        with ZipFile(book, "w") as archive:
            archive.writestr(
                "META-INF/container.xml",
                '<container><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>',
            )
            archive.writestr("OPS/book.opf", """
                <package><manifest>
                  <item id="a" href="a.xhtml" media-type="application/xhtml+xml"/>
                  <item id="b" href="b.xhtml" media-type="application/xhtml+xml"/>
                </manifest><spine><itemref idref="b"/><itemref idref="a"/></spine></package>
            """)
            archive.writestr("OPS/a.xhtml", "<html><head><title>hidden</title></head><body><p>後の章</p></body></html>")
            archive.writestr("OPS/b.xhtml", "<html><body><h1>先の章</h1></body></html>")

        points = rag_indexer.build_points(book, "ebook", "book", FakeEmbedder(), explorer._extract_comic)
        self.assertEqual(
            [(point.payload["type"], point.payload["chapter"], point.payload["text"]) for point in points],
            [("ebook_chapter", 0, "先の章"), ("ebook_chapter", 1, "後の章")],
        )

    def test_epub_literal_search_overrides_the_semantic_chapter(self):
        """作品名と目次の章名を表示し、ベクトル検索の別の章より本文一致を優先する。"""
        from zipfile import ZipFile

        book = self.share_a / "0001.epub"
        photo = self.share_a / "旅行" / "海" / "beach.jpg"
        with ZipFile(book, "w") as archive:
            archive.writestr("META-INF/container.xml", '<container><rootfile full-path="OPS/book.opf"/></container>')
            archive.writestr("OPS/book.opf", """
                <package><metadata><title>銀河鉄道の夜</title></metadata><manifest>
                  <item id="a" href="a.xhtml" media-type="application/xhtml+xml"/>
                  <item id="b" href="b.xhtml" media-type="application/xhtml+xml"/>
                  <item id="nav" href="nav.xhtml" properties="nav" media-type="application/xhtml+xml"/>
                </manifest><spine><itemref idref="a"/><itemref idref="b"/></spine></package>
            """)
            archive.writestr("OPS/a.xhtml", '<p><ruby>急<rt>いそ</rt></ruby>いでそのままやめました。</p>')
            archive.writestr("OPS/b.xhtml", "<p>意味検索ではこちらの章が返る</p>")
            archive.writestr("OPS/nav.xhtml", """
                <html xmlns:epub="http://www.idpf.org/2007/ops">
                  <nav epub:type="toc"><a href="a.xhtml#first">一、午后の授業</a></nav>
                </html>
            """)
        self.update_ledger()

        def result(path, hit, score):
            """登録済みベクトルから返る結果を用意する。"""
            stat = path.stat()
            return {"path": str(path), "size": stat.st_size, "mtime_ns": stat.st_mtime_ns, "hit": hit, "score": score}

        ranked = [
            result(photo, {"type": "image"}, 0.9),
            result(book, {"type": "ebook_chapter", "chapter": 1, "text": "意味検索ではこちらの章が返る"}, 0.7),
        ]
        with patch.object(rag_search, "search_text", return_value=ranked):
            entries = explorer.search_contents(
                self.roots, self.connection, "急いでそのままやめました", "0", {}, self.state_path
            )["entries"]
        self.assertEqual([entry["name"] for entry in entries], ["0001.epub", "beach.jpg"])
        hit = entries[0]["hit"]
        self.assertTrue(hit["exact"])
        self.assertEqual((hit["title"], hit["chapter"], hit["chapter_title"]), ("銀河鉄道の夜", 0, "一、午后の授業"))
        self.assertIn("急いでそのままやめました", hit["text"])
        with patch.object(rag_search, "search_text") as semantic_search:
            exact = explorer.search_contents(
                self.roots, self.connection, "急いでそのままやめました", "0", {}, self.state_path, exact_epub_only=True
            )["entries"]
        semantic_search.assert_not_called()
        self.assertEqual(exact, entries[:1])

    def test_reference_search_combines_key_and_upload_with_scope_and_keyword(self):
        """カギ・アップロードの最高点を使い、範囲・検索語・しきい値に従う。"""
        files = [
            (self.share_a / "旅行" / "key image.jpg", [1.0, 0.0]),
            (self.share_a / "旅行" / "key A.jpg", [0.8, 0.6]),
            (self.share_a / "旅行" / "key B.jpg", [0.2, 0.97]),
            (self.share_a / "旅行" / "key low.jpg", [0.5, 0.5]),
            (self.share_a / "旅行" / "unrelated.jpg", [0.0, 1.0]),
            (self.share_b / "key outside.jpg", [1.0, 0.0]),
        ]
        with rag_state.connect(self.state_path) as registration:
            for path, vector in files:
                path.write_bytes(path.name.encode())
                content_id = rag_indexer.content_id_of(path)
                info = path.stat()
                registration.execute("INSERT INTO contents VALUES (?, 'image', 'ok', '', 1, '')", (content_id,))
                registration.execute("INSERT INTO files VALUES (?, ?, ?, ?)", (str(path), content_id, info.st_size, info.st_mtime_ns))
                self.points[content_id] = FakePoint(vector=vector, payload={"content_id": content_id})
        self.update_ledger()
        options = {"scope": "0/旅行", "q": "key", "use_keys": True, "threshold": 0.8}
        with patch.object(explorer, "search_contents", return_value={"entries": []}):
            result = explorer.search_by_references(
                self.roots, self.connection, options, [("upload.jpg", b"uploaded reference")],
                {str(files[0][0]): explorer.SEARCH_KEY_LEVEL}, self.state_path,
            )
        self.assertEqual(result["references"], 2)
        self.assertEqual([(entry["name"], entry["score"]) for entry in result["entries"]],
                         [("key B.jpg", 0.97), ("key A.jpg", 0.8)])
        chosen = {str(files[0][0]): explorer.SEARCH_KEY_LEVEL, str(files[4][0]): explorer.SEARCH_KEY_LEVEL}
        with patch.object(explorer, "search_contents", return_value={"entries": []}):
            result = explorer.search_by_references(
                self.roots, self.connection, {**options, "key_paths": ["0/旅行/key image.jpg"]}, [],
                chosen, self.state_path,
            )
        self.assertEqual(result["references"], 1)
        self.assertEqual([entry["name"] for entry in result["entries"]], ["key A.jpg"])
        with self.assertRaisesRegex(explorer.ExplorerError, "タグが付いていません"):
            explorer.search_by_references(
                self.roots, self.connection, {**options, "key_paths": ["0/旅行/key A.jpg"]}, [],
                chosen, self.state_path,
            )
        with self.assertRaises(explorer.ExplorerError):
            explorer.search_by_references(self.roots, self.connection, {**options, "threshold": 2}, [], {}, self.state_path)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "類似度計算にはNumPyが必要")
    def test_similar_groups_compare_every_pair_and_keep_size_order(self):
        """近傍検索なしで全組み合わせを比較し、種類・階層・登録時点を混ぜない。"""
        folder = self.share_a / "旅行"
        contents = (
            ("a.jpg", 3, "image", [[1.0, 0.0]]),
            ("b.jpg", 7, "image", [[0.985, 0.174]]),
            ("c.jpg", 9, "image", [[0.899, 0.438]]),
            ("d.jpg", 5, "image", [[-1.0, 0.0]]),
            ("e.jpg", 4, "image", [[-1.0, 0.0]]),
            ("海/nested.jpg", 20, "image", [[1.0, 0.0]]),
            ("stale.jpg", 21, "image", [[1.0, 0.0]]),
            ("a.mp4", 8, "video", [[1.0, 0.0], [0.0, 1.0]]),
            ("b.mp4", 6, "video", [[1.0, 0.0], [0.0, 1.0]]),
            ("c.mp4", 10, "video", [[1.0, 0.0], [0.0, -1.0]]),
        )
        registration = rag_state.connect(self.state_path)
        self.addCleanup(registration.close)
        for name, size, kind, vectors in contents:
            path = folder / name
            path.write_bytes(b"x" * size)
            mtime_ns = path.stat().st_mtime_ns - (1_000_000_000 if name == "stale.jpg" else 0)
            registration.execute("INSERT INTO contents VALUES (?, ?, 'ok', '', ?, '')", (name, kind, len(vectors)))
            registration.execute("INSERT INTO files VALUES (?, ?, ?, ?)", (str(path), name, size, mtime_ns))
            for index, vector in enumerate(vectors):
                self.points[name, index] = FakePoint(vector=vector, payload={"content_id": name})
        (folder / "unregistered.jpg").write_bytes(b"unregistered")
        registration.commit()
        self.update_ledger()

        with (
            patch.object(rag_grouping, "VECTOR_PAGE_SIZE", 1),
            patch.object(rag_grouping, "VECTOR_MEMORY_LIMIT", 0),
            patch.object(rag_grouping, "CUDA_FRAME_BLOCK", 2),
            patch.object(FakeClient, "scroll", autospec=True, side_effect=FakeClient.scroll) as scroll,
        ):
            data = explorer.search_similar_groups(self.roots, self.connection, "0/旅行", self.state_path)
        self.assertEqual(scroll.call_count, 11)
        self.assertTrue(all(len(call.kwargs["scroll_filter"]) == 8 for call in scroll.call_args_list))
        self.assertEqual(
            [[item["path"].rsplit("/", 1)[-1] for item in group] for group in data["groups"]],
            [["a.mp4", "b.mp4"], ["b.jpg", "a.jpg"], ["d.jpg", "e.jpg"]],
        )

        paths = ["0/旅行/a.jpg", "0/旅行/b.jpg", "0/旅行/c.jpg"]
        for threshold, expected in (
            (0.89, [[paths[2], paths[1], paths[0]]]),
            (0.95, [[paths[1], paths[0]]]),
            (0.99, []),
        ):
            with self.subTest(threshold=threshold):
                scoped = explorer.search_scoped_similar_groups(
                    self.roots, self.connection, "", paths, {}, self.state_path, threshold=threshold,
                )
                self.assertEqual(scoped["threshold"], threshold)
                self.assertEqual([[item["path"] for item in group] for group in scoped["groups"]], expected)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "類似度計算にはNumPyが必要")
    def test_similar_groups_use_selection_then_folder_then_all_shares(self):
        """選択したファイルとフォルダー配下だけを共有横断で比較し、未選択時は指定フォルダー配下を使う。"""
        (self.share_b / "branch" / "deep").mkdir(parents=True)
        files = (
            (self.share_a / "旅行" / "海" / "first.jpg", 3),
            (self.share_a / "旅行" / "second.jpg", 4),
            (self.share_b / "branch" / "deep" / "third.jpg", 7),
            (self.share_b / "outside.jpg", 9),
        )
        registration = rag_state.connect(self.state_path)
        self.addCleanup(registration.close)
        for file, size in files:
            file.write_bytes(b"x" * size)
            stamp = file.stat().st_mtime_ns
            registration.execute("INSERT INTO contents VALUES (?, 'image', 'ok', '', 1, '')", (file.name,))
            registration.execute("INSERT INTO files VALUES (?, ?, ?, ?)", (str(file), file.name, size, stamp))
            self.points[file.name] = FakePoint(vector=[1.0, 0.0], payload={"content_id": file.name})
        registration.commit()
        self.update_ledger()

        def groups(path, paths):
            """表示順の仮想パスを返す。"""
            result = explorer.search_scoped_similar_groups(self.roots, self.connection, path, paths, {}, self.state_path)
            return [[entry["path"] for entry in group] for group in result["groups"]]

        first, second = "0/旅行/海/first.jpg", "0/旅行/second.jpg"
        third = "1/branch/deep/third.jpg"
        with patch.object(rag_grouping, "REGISTERED_PATH_BATCH_SIZE", 1):
            self.assertEqual(groups("0", [first, "1/branch", third]), [[third, first]])
            self.assertEqual(groups("0/旅行", []), [[second, first]])
            self.assertEqual(groups("", []), [["1/outside.jpg", third, second, first]])

        # 二つのパスがベクトルを共有していても、全ファイル同士の組み合わせを数える。
        alias = self.share_b / "alias.jpg"
        alias.write_bytes(b"xxx")
        registration.execute("INSERT INTO files VALUES (?, ?, ?, ?)", (str(alias), "first.jpg", 3, alias.stat().st_mtime_ns))
        registration.commit()
        self.update_ledger()
        progress = []
        explorer.search_scoped_similar_groups(
            self.roots, self.connection, "", [], {}, self.state_path,
            report_progress=lambda *step: progress.append(step),
        )
        comparisons = [step[1] for step in progress if step[0] == "compare"]
        self.assertEqual(comparisons, sorted(comparisons))
        self.assertEqual(comparisons[0], 0)
        self.assertEqual(progress[-1], ("finish", 10, 10))

        ticket = explorer._new_comparison()
        original_scroll = FakeClient.scroll

        def cancel_after_first_page(client, *args, **kwargs):
            """最初の読み込みが完了したところで類似検索に中止を通知する。"""
            explorer._cancel_comparison(ticket)
            return original_scroll(client, *args, **kwargs)

        with self.assertRaises(explorer._ComparisonCancelled):
            with explorer._comparison_checkpoint(ticket) as check, patch.object(FakeClient, "scroll", cancel_after_first_page):
                explorer.search_scoped_similar_groups(
                    self.roots, self.connection, "", [], {}, self.state_path, check_cancelled=check,
                )
        self.assertFalse(explorer._cancel_comparison(ticket))

        explorer.delete_entries(self.roots, self.connection, [third])
        refreshed = explorer.similar_group_entries(self.roots, self.connection, [third, first], {})
        self.assertEqual([entry["path"] for entry in refreshed["entries"]], [first])

    def index(self) -> dict:
        """偽のモデル・Qdrantで差分登録する（書庫は使わない）。"""
        return rag_indexer.run_index(self.roots, self.ledger_path, self.state_path, lambda source, output: [])

    def state_paths(self) -> set[str]:
        """登録状態DBのパス一覧。"""
        connection = rag_state.connect(self.state_path)
        try:
            return {row[0] for row in connection.execute("SELECT path FROM files")}
        finally:
            connection.close()

    def test_name_search_finds_files_and_folders(self):
        """ファイルとフォルダーの両方を探し、サムネイル置き場は出さない。"""
        data = explorer.search_names(self.roots, self.connection, "旅行", "", {})
        self.assertEqual({entry["path"] for entry in data["entries"]}, {"0/旅行"})
        data = explorer.search_names(self.roots, self.connection, "海", "", {})
        self.assertEqual({entry["path"] for entry in data["entries"]}, {"0/旅行/海"})
        entry = explorer.search_names(self.roots, self.connection, "BEACH", "", {})["entries"][0]
        self.assertEqual((entry["path"], entry["location"], entry["ranges"]), ("0/旅行/海/beach.jpg", "0/旅行/海", [[0, 5]]))

    def test_name_search_scope(self):
        """範囲を指定するとその配下だけを探す。"""
        self.assertEqual(explorer.search_names(self.roots, self.connection, "txt", "0/旅行", {})["entries"][0]["path"],
                         "0/旅行/memo.txt")
        self.assertEqual(explorer.search_names(self.roots, self.connection, "txt", "1", {})["entries"], [])

    def test_index_reuses_copies_and_follows_operations(self):
        """登録後のコピー・移動・リネーム・削除は登録状態だけを書き換え、再ベクトル化しない。"""
        result = self.index()
        self.assertEqual((result["indexed"], result["failed"]), (3, 0))
        point_count = len(self.points)
        a = str(self.share_a)
        explorer.paste_entries(self.roots, self.connection, ["0/旅行"], "1", self.state_path)
        explorer.rename_entry(self.roots, self.connection, "0/other.txt", "renamed.txt", None, self.state_path)
        explorer.move_entries(self.roots, self.connection, ["0/旅行/海"], "1", None, self.state_path)
        explorer.delete_entries(self.roots, self.connection, ["0/旅行/memo.txt"], None, self.state_path)
        b = str(self.share_b)
        sep = "\\" if "\\" in a else "/"
        self.assertEqual(self.state_paths(), {
            f"{a}{sep}renamed.txt",
            f"{b}{sep}旅行{sep}memo.txt", f"{b}{sep}旅行{sep}海{sep}beach.jpg", f"{b}{sep}海{sep}beach.jpg",
        })
        result = self.index()
        self.assertEqual((result["indexed"], result["purged"]), (0, 0))
        self.assertEqual(len(self.points), point_count)

    def test_index_removes_deleted_and_purges_orphans(self):
        """台帳から消えたファイルの登録を外し、参照されない内容のポイントを消す。"""
        self.index()
        (self.share_a / "other.txt").unlink()
        self.update_ledger()
        result = self.index()
        self.assertEqual((result["removed"], result["purged"]), (1, 1))
        self.assertEqual(len(self.deleted), 1)

    def test_zip_registration_reads_original_for_images_and_members(self):
        """元のZIPから画像を先読み付きで処理し、内部の文書も登録する。"""
        from rag import config

        archive_path = self.share_a / "book.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("page.jpg", b"fixture")
            archive.writestr("note.txt", "sample text")
        self.update_ledger()
        sources = []

        def extract(source, output):
            """展開で開いたZIPのパスを記録する。"""
            sources.append(source)
            self.assertEqual(source.read_bytes(), archive_path.read_bytes())
            return explorer._extract_comic(source, output)

        with patch.object(config, "TEMP_ROOT", self.state_path.parent), patch.object(
            FakeEmbedder, "embed_zip_images", autospec=True, side_effect=FakeEmbedder.embed_zip_images,
        ) as prefetch, patch.object(rag_indexer, "_has_member_files", wraps=rag_indexer._has_member_files) as scan:
            result = rag_indexer.run_index(self.roots, self.ledger_path, self.state_path, extract)
        self.assertEqual(result["failed"], 0)
        self.assertEqual(sources, [archive_path])
        scan.assert_called_once_with(archive_path)
        prefetch.assert_called_once()
        self.assertIn(str(archive_path), self.state_paths())
        member_hits = [point.payload.get("member") for point in self.points.values()
                       if point.payload["content_id"] == rag_indexer.content_id_of(archive_path)]
        self.assertCountEqual(member_hits, [None, "note.txt"])

    def test_video_registration_passes_original_path_to_ffmpeg(self):
        """動画は元のパスから場面を検出する。"""
        from rag import video

        direct = self.share_a / "direct.mp4"
        direct.write_bytes(b"direct-video")
        self.update_ledger()
        frame = video.VideoFrame(direct, 2.0, 0.0, 4.0)
        with patch.object(video, "extract_video_frames") as extract:
            extract.return_value.__enter__.return_value = [frame]
            self.assertEqual(self.index()["failed"], 0)
            extract.assert_called_once_with(direct, midpoint_only=True)
        self.assertIn(str(direct), self.state_paths())

    def test_index_replaces_old_video_vectors_without_reencoding_other_files(self):
        """未変更の動画を新方式で登録し、古いポイントだけを掃除する。"""
        from rag import video

        clip = self.share_a / "clip.mp4"
        clip.write_bytes(b"video")
        self.update_ledger()
        frame = video.VideoFrame(clip, 30.0, 0.0, 60.0)
        with patch.object(video, "extract_video_frames") as extract:
            extract.return_value.__enter__.return_value = [frame]
            with patch.object(rag_indexer, "_content_prefix", return_value=""):
                old = rag_indexer.content_id_of(clip)
                self.assertEqual(self.index()["indexed"], 4)
            result = self.index()
            extract.assert_called_with(clip, midpoint_only=True)
        self.assertEqual((result["indexed"], result["purged"], result["failed"]), (1, 1, 0))
        self.assertEqual(self.deleted, [old])
        video_points = [point for point in self.points.values() if point.payload["type"] == "video_frame"]
        self.assertEqual([point.payload["time"] for point in video_points], [30.0])
        self.assertEqual(self.index()["indexed"], 0)

    def test_failed_file_is_retried(self):
        """登録に失敗したファイルは登録状態に残さず、次回やり直す。"""
        (self.share_a / "empty.txt").write_text("", encoding="utf-8")
        self.update_ledger()
        result = self.index()
        self.assertEqual(result["failed"], 1)
        self.assertNotIn(str(self.share_a / "empty.txt"), self.state_paths())
        self.assertEqual(self.index()["failed"], 1)

    def test_sync_registers_changes_and_previously_unregistered_paths(self):
        """同期で追加・変更・削除と台帳にある未登録ファイルを反映する。"""
        memo = self.share_a / "旅行" / "memo.txt"
        old_content_id = rag_indexer.content_id_of(memo)
        self.index()
        stale = rag_search.search_text("海", [str(memo)], self.state_path)
        self.assertTrue(stale)
        missing = self.share_b / "unregistered.txt"
        missing.write_text("以前から台帳にある文章", encoding="utf-8")
        self.update_ledger()
        folder_stat = memo.parent.stat()
        memo.write_text("上書き後の文章です", encoding="utf-8")
        os.utime(memo.parent, ns=(folder_stat.st_atime_ns, folder_stat.st_mtime_ns))
        new_file = self.share_b / "new.txt"
        new_file.write_text("追加した文章", encoding="utf-8")
        removed = self.share_a / "other.txt"
        removed.unlink()
        progress = []

        def start(roots, ledger_path, state_path, worker, *, include_unregistered):
            """ワーカーを同じプロセスで実行し、本番と同じ登録を検証する。"""
            self.assertTrue(include_unregistered)
            self.assertEqual(explorer.content_entries(roots, self.connection, stale, {}), [])
            return {"result": rag_indexer.run_index(
                roots, ledger_path, state_path, None, progress.append, include_unregistered=include_unregistered,
            )}

        with patch.object(rag_job, "start", side_effect=start) as job_start:
            explorer._run_sync(self.roots, self.ledger_path, self.state_path)
            summary = explorer.sync_state()["result"]
            self.assertEqual((summary["added"], summary["changed"], summary["removed"]), (1, 1, 1))
            result = summary["rag"]["result"]
            self.assertEqual((result["indexed"], result["removed"], result["failed"]), (3, 1, 0))
            self.assertEqual(progress[0], {"done": 1, "total": 4, "current": "", "already_current": 1, "elapsed_seconds": 0})
            self.assertEqual([entry["current"] for entry in progress if entry["current"]],
                             sorted(map(str, (memo, new_file, missing))))
            self.assertEqual({entry["total"] for entry in progress}, {4})
            elapsed = [entry["elapsed_seconds"] for entry in progress]
            self.assertEqual(elapsed, sorted(elapsed))
            self.assertGreater(elapsed[-1], 0)
            self.assertEqual(progress[-1], {"done": 4, "total": 4, "current": "", "already_current": 1,
                                            "elapsed_seconds": elapsed[-1]})
            self.assertIn(old_content_id, self.deleted)
            self.assertIn(str(new_file), self.state_paths())
            self.assertIn(str(missing), self.state_paths())
            self.assertNotIn(str(removed), self.state_paths())
            progress.clear()
            explorer._run_sync(self.roots, self.ledger_path, self.state_path)
            self.assertEqual(job_start.call_count, 2)
            self.assertEqual(explorer.sync_state()["result"]["rag"]["result"]["indexed"], 0)
            self.assertEqual(progress[0], {"done": 4, "total": 4, "current": "", "already_current": 4, "elapsed_seconds": 0})

    def test_sync_reports_every_failed_file(self):
        """多数の失敗をすべて返し、以前から未登録のものも次回照合する。"""
        self.index()
        paths = [self.share_b / f"empty-{n}.txt" for n in range(21)]
        for path in paths:
            path.touch()
        ledger.track_rag_changes(self.connection)
        self.update_ledger()
        result = rag_indexer.run_index(self.roots, self.ledger_path, self.state_path, None, include_unregistered=True)
        self.assertEqual(result["failed"], len(paths))
        self.assertEqual({entry["path"] for entry in result["errors"]}, {str(path) for path in paths})
        self.assertTrue(all(entry["error"] for entry in result["errors"]))
        self.assertTrue({str(path) for path in paths}.isdisjoint(self.state_paths()))

    def test_sync_reports_files_blocked_by_registration_setup(self):
        """RAGに接続できない場合も、未処理のファイルを報告して次回に回す。"""
        self.index()
        path = self.share_b / "pending.txt"
        path.write_text("次回登録する文章", encoding="utf-8")
        ledger.track_rag_changes(self.connection)
        self.update_ledger()
        store = sys.modules["file_manager.content_search.store"]
        with patch.object(store, "open_client", side_effect=RuntimeError("接続に失敗しました")):
            failed = rag_indexer.run_index(self.roots, self.ledger_path, self.state_path, None, include_unregistered=True)
        self.assertEqual(failed["errors"], [{"path": str(path), "error": "接続に失敗しました"}])
        self.assertEqual(self.connection.execute("SELECT path FROM rag_pending").fetchall(), [(str(path),)])
        self.assertEqual(self.index()["indexed"], 1)

    def test_sync_registration_retries_failed_changes(self):
        """保存に失敗した差分は、新しい変更がない次の実行でも再試行する。"""
        memo = self.share_a / "旅行" / "memo.txt"
        self.index()
        ledger.track_rag_changes(self.connection)
        memo.write_text("もう一度保存する文章", encoding="utf-8")
        ledger.update_ledger(self.connection, self.roots, progress=lambda text: None, check_modified=rag_indexer.file_kind)
        store = sys.modules["file_manager.content_search.store"]
        with patch.object(store, "upsert_points", side_effect=RuntimeError("書き込み失敗")):
            failed = rag_indexer.run_index(self.roots, self.ledger_path, self.state_path, None, pending_only=True)
        self.assertEqual(failed["failed"], 1)
        self.assertNotIn(str(memo), self.state_paths())
        retried = rag_indexer.run_index(self.roots, self.ledger_path, self.state_path, None, pending_only=True)
        self.assertEqual((retried["indexed"], retried["failed"]), (1, 0))
        self.assertEqual(self.connection.execute("SELECT path FROM rag_pending").fetchall(), [])

    def test_event_search_has_no_display_result_limit(self):
        """しきい値で判定し、通常の表示上限を超える一致を全件返す。"""
        with rag_state.connect(self.state_path) as state:
            state.executemany(
                "INSERT INTO contents VALUES (?, 'video', 'ok', '', ?, '')", (("many", 513), ("other", 1)),
            )
            rows = [(str(self.share_a / f"{i}.mp4"), "many", 1, 2) for i in range(205)]
            state.executemany("INSERT INTO files VALUES (?, ?, ?, ?)", [
                *rows, (str(self.share_a / "other.mp4"), "other", 1, 2),
            ])
        self.points.update({i: FakePoint(vector=[1.0, 0.0], payload={"content_id": "many"}) for i in range(513)})
        self.points[514] = FakePoint(vector=[0.0, 1.0], payload={"content_id": "other"})
        progress = []
        result = rag_search.search_event_videos(
            [[1.0, 0.0]], [str(self.share_a)], self.state_path, threshold=0.99,
            allow_path=lambda path: True, progress=lambda done, total: progress.append((done, total)),
        )
        self.assertEqual({item["path"] for item in result}, {row[0] for row in rows})
        self.assertEqual(progress, [(0, 514), (512, 514), (514, 514)])

    def test_event_trimmer_runs_one_setting_and_retries_index_without_cutting_again(self):
        """保存した1件を実行し、上書き後の登録失敗は動画を再編集せず再試行する。"""
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg・ffprobeがない環境")
        reference = self.share_a / "旅行" / "海" / "beach.jpg"
        reference_bytes = reference.read_bytes()
        movie = self.share_a / "event.mp4"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x120:r=30:d=5",
             "-f", "lavfi", "-i", "sine=d=5", "-c:v", "libx264", "-g", "30", "-sc_threshold", "0",
             "-c:a", "aac", str(movie)],
            check=True,
        )
        outside = self.share_b / "outside.mp4"
        shutil.copy2(movie, outside)
        outside_bytes = outside.read_bytes()

        def packet_hashes(path):
            """映像の圧縮済みパケットを照合し、再エンコードしていないことを確認する。"""
            result = subprocess.check_output(
                ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=data_hash",
                 "-show_data_hash", "sha256", "-of", "csv=p=0", str(path)],
                text=True,
            )
            return result.splitlines()

        original_packets = packet_hashes(movie)
        self.update_ledger()

        def points(path, kind, content_id, embedder, extract_pages):
            """画像・動画の比較に同じベクトルを使い、処理の流れだけを検証する。"""
            return [FakePoint(id=content_id, vector=[1.0, 0.0], payload={"content_id": content_id})]

        def wait():
            """ブラウザーの進捗確認と同様、保存した実行状態を読み直す。"""
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                job = explorer.event_trimmer_status(self.roots, self.ledger_path)["job"]
                if job and not job["running"]:
                    return job
                time.sleep(0.05)
            self.fail("Eventトリマーが時間内に終了しません")

        def action(**body):
            """本番APIと同じ方法で設定を操作する。"""
            return explorer.event_trimmer_action(self.roots, self.ledger_path, self.state_path, body)

        reference_path = "0/旅行/海/beach.jpg"
        first = action(action="save", reference=reference_path, scope="0", start=0.9, end=3.1)["settings"][0]
        second = action(action="save", reference=reference_path, scope="0", start=0, end=1)["settings"][1]
        self.assertEqual(first["threshold"], 0.99)
        action(action="save", id=second["id"], reference=reference_path, scope="0", start=0, end=0.5)
        store = sys.modules["file_manager.content_search.store"]
        with patch.object(rag_indexer, "build_points", side_effect=points):
            self.index()
            with (
                patch.object(store, "upsert_points", side_effect=RuntimeError("登録失敗を再現")),
                patch.object(explorer.os, "chmod", side_effect=PermissionError(errno.EPERM, "権限変更不可")) as chmod,
            ):
                action(action="run", id=first["id"])
                failed = wait()
                chmod.assert_not_called()
            self.assertEqual((failed["settingId"], failed["matched"], failed["edited"], failed["index_failed"]),
                             (first["id"], 1, 1, 1))
            self.assertEqual(failed["pending"], ["0/event.mp4"])
            self.assertAlmostEqual(explorer._probe_format(movie)[1], 3.0, delta=0.08)
            self.assertEqual(packet_hashes(movie), original_packets[:30] + original_packets[90:])
            saved = movie.read_bytes()
            action(action="retry")
            completed = wait()
        self.assertEqual((completed["stage"], completed["pending"]), ("done", []))
        self.assertEqual(movie.read_bytes(), saved)
        self.assertEqual(outside.read_bytes(), outside_bytes)
        self.assertEqual(reference.read_bytes(), reference_bytes)
        self.assertIn(str(movie), self.state_paths())
        self.assertEqual([item["id"] for item in action(action="delete", id=second["id"])["settings"]], [first["id"]])

    def test_event_trimmer_prefix_can_cut_after_a_non_displayed_initial_keyframe(self):
        """先頭からの削除で範囲内のキーフレームがなければ、次のキーフレームを使う。"""
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg・ffprobeがない環境")
        event = explorer.event_trimmer
        original = self.share_a / "original.mp4"
        source = self.share_a / "source.mp4"
        destination = self.share_a / ".event-trim-prefix.mp4"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x120:r=30:d=5",
             "-c:v", "libx264", "-g", "30", "-sc_threshold", "0", str(original)],
            check=True,
        )
        subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", "0.25", "-i", str(original), "-c", "copy", str(source)],
            check=True,
        )
        source_bytes = source.read_bytes()

        def run(command, *_progress):
            """回帰テスト用のストリームコピーを実行する。"""
            subprocess.run(command, check=True, capture_output=True)

        before = event._stream_packets(source, "%+2")
        self.assertIn("D", before[0]["flags"])
        expected = next(packet for packet in before if "K" in packet["flags"] and "D" not in packet["flags"])
        self.assertGreater(expected["pts"], 0)
        with self.assertRaisesRegex(ValueError, "削除できるキーフレーム区間がありません"):
            event.copy_edit(original, destination, 0.2, 0.4, run)
        with patch.object(event, "_keyframes", return_value=[0]):
            with self.assertRaisesRegex(ValueError, "カットできるキーフレームがありません"):
                event.copy_edit(original, destination, 0, 0.4, run)
        self.assertFalse(destination.exists())
        event.copy_edit(source, destination, 0, 0.4, run)
        self.assertEqual(event._stream_packets(destination, "%+#1")[0]["data_hash"], expected["data_hash"])
        self.assertEqual(source.read_bytes(), source_bytes)
        event.cleanup_edit(destination)

    def test_event_trimmer_checks_each_track_against_its_own_length(self):
        """尺の異なる音声を維持し、カット時刻と重なる分だけを取り除く。"""
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg・ffprobeがない環境")
        event = explorer.event_trimmer
        source = self.share_a / "two-tracks.mp4"
        output = self.share_a / ".event-trim-tracks.mp4"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x120:r=30:d=5",
             "-f", "lavfi", "-i", "sine=d=3", "-c:v", "libx264", "-g", "30", "-sc_threshold", "0",
             "-c:a", "aac", str(source)],
            check=True,
        )

        def run(command, *_progress):
            """テスト用のファイルだけを再エンコードなしでコピーする。"""
            subprocess.run(command, check=True, capture_output=True)

        event.copy_edit(source, output, 0, 1.2, run)
        durations = {track["codec_type"]: float(track["duration"]) for track in event.probe(output)["streams"]}
        self.assertAlmostEqual(durations["video"], 4, delta=0.08)
        self.assertAlmostEqual(durations["audio"], 2, delta=0.08)
        event.cleanup_edit(output)

    def test_event_trimmer_stop_preserves_current_video_and_indexes_previous_edit(self):
        """停止前に確定した編集を再登録し、編集中の動画と一時データを安全に扱う。"""
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg・ffprobeがない環境")
        first = self.share_a / "first.mp4"
        second = self.share_a / "second.mp4"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x120:r=30:d=3",
             "-c:v", "libx264", "-g", "30", "-sc_threshold", "0", str(first)],
            check=True,
        )
        shutil.copy2(first, second)
        original = second.read_bytes()
        self.update_ledger()

        def action(**body):
            """本番APIと同じ方法で設定と実行状態を更新する。"""
            return explorer.event_trimmer_action(self.roots, self.ledger_path, self.state_path, body)

        def points(path, kind, content_id, embedder, extract_pages):
            """見本と両方の動画が一致するよう固定ベクトルを返す。"""
            return [FakePoint(id=content_id, vector=[1.0, 0.0], payload={"content_id": content_id})]

        second_started = threading.Event()
        run_ffmpeg = explorer._run_repair_ffmpeg

        def wait_while_copying(command, *args, cancel=None):
            """2本目のコピー中に停止要求を受け取るまで待機する。"""
            if str(second) in command:
                Path(command[-1].replace("%d", "0")).write_bytes(b"partial copy")
                second_started.set()
                if not cancel.wait(10):
                    raise RuntimeError("テストの停止要求を受信できません")
                return 1, "停止"
            return run_ffmpeg(command, *args, cancel=cancel)

        setting = action(action="save", reference="0/旅行/海/beach.jpg", scope="0",
                         start=1, end=2)["settings"][0]
        with patch.object(rag_indexer, "build_points", side_effect=points):
            self.index()
            with patch.object(explorer, "_run_repair_ffmpeg", side_effect=wait_while_copying):
                job = action(action="run", id=setting["id"])["job"]
                self.assertTrue(second_started.wait(10))
                self.assertFalse(action(action="stop", jobId="previous-run")["job"]["stopRequested"])
                self.assertTrue(action(action="stop", jobId=job["jobId"])["job"]["stopRequested"])
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    result = explorer.event_trimmer_status(self.roots, self.ledger_path)["job"]
                    if not result["running"] and not explorer.event_trimmer.ACTIVE:
                        break
                    time.sleep(0.05)
                else:
                    self.fail("Eventトリマーが停止しません")

        self.assertEqual((result["stage"], result["edited"], result["failed"], result["pending"]), ("stopped", 1, 0, []))
        self.assertNotEqual(first.read_bytes(), original)
        self.assertEqual(second.read_bytes(), original)
        self.assertIn(str(first), self.state_paths())
        self.assertEqual(list(explorer._event_work_directory(second).glob("*event-trim-*")), [])

    def test_event_upload_automatically_prepares_each_reference_version(self):
        """対象を選んだ実行で必要な見本だけを生成し、生成失敗時は検索しない。"""
        event = explorer.event_trimmer

        def upload(data, setting_id=None, scope=None):
            """ブラウザーから送る見本をサーバー側の保存先に作る。"""
            filename = event.store_reference(self.ledger_path, ".jpg", io.BytesIO(data), len(data))
            body = {"action": "save", "id": setting_id, "scope": scope, "start": 1, "end": 2}
            return explorer.event_trimmer_action(self.roots, self.ledger_path, self.state_path,
                                                  body, upload=(filename, "画像.jpg"))["settings"][0]

        def action(name, setting_id):
            """保存済みの設定を別のリクエストから操作する。"""
            return explorer.event_trimmer_action(self.roots, self.ledger_path, self.state_path,
                                                 {"action": name, "id": setting_id})

        def wait():
            """別端末からの状態取得と同じように、保存済みの情報を読む。"""
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                data = explorer.event_trimmer_status(self.roots, self.ledger_path)
                if not data["job"]["running"] and not event.ACTIVE:
                    return data
                time.sleep(0.05)
            self.fail("見本のエンベディングが完了しません")

        first = upload(b"first image")
        self.assertFalse(first["ready"])
        with self.assertRaisesRegex(explorer.ExplorerError, "対象ディレクトリを指定"):
            action("run", first["id"])
        stored = event.reference_file(self.ledger_path, first["upload"])
        self.assertEqual(stored.read_bytes(), b"first image")
        explorer.event_trimmer_action(self.roots, self.ledger_path, self.state_path, {
            "action": "save", "id": first["id"], "reference": "画像.jpg", "keepUpload": True,
            "scope": "", "start": 1, "end": 2,
        })

        def make_vectors(reference, *_):
            """自動生成中の工程と現在の見本を確認する。"""
            job = explorer.event_trimmer_status(self.roots, self.ledger_path)["job"]
            self.assertEqual((job["stage"], job["done"], job["total"]), ("reference_embedding", 0, 1))
            return [[1.0, 0.0]] if reference.read_bytes() == b"first image" else [[0.0, 1.0]]

        with patch.object(rag_search, "build_reference_vectors", side_effect=make_vectors) as build:
            action("run", first["id"])
            data = wait()
            self.assertEqual(data["job"]["stage"], "done")
            self.assertTrue(data["settings"][0]["ready"])
            action("run", first["id"])
            self.assertEqual(wait()["job"]["stage"], "done")
            build.assert_called_once()

            stored.write_bytes(b"changed in place")
            action("run", first["id"])
            self.assertEqual(wait()["job"]["stage"], "done")
            self.assertEqual(build.call_count, 2)

            second = upload(b"changed image", first["id"], scope="")
            self.assertFalse(stored.exists())
            self.assertFalse(second["ready"])
            with patch.object(rag_search, "search_event_videos", wraps=rag_search.search_event_videos) as search:
                action("run", second["id"])
                self.assertEqual(wait()["job"]["stage"], "done")
            self.assertEqual(search.call_args.args[0], [[0.0, 1.0]])
            self.assertEqual(build.call_count, 3)

        second = upload(b"invalid image", second["id"], scope="")
        with patch.object(rag_search, "build_reference_vectors", side_effect=ValueError("読み込み失敗")), \
                patch.object(rag_search, "search_event_videos") as search:
            action("run", second["id"])
            failed = wait()
        search.assert_not_called()
        self.assertEqual((failed["job"]["stage"], failed["job"]["edited"]), ("error", 0))
        self.assertIn("見本のエンベディングに失敗しました", failed["job"]["error"])
        action("delete", second["id"])
        self.assertFalse(event.reference_file(self.ledger_path, second["upload"]).exists())

    def test_old_event_setting_does_not_default_to_all_folders(self):
        """対象が記録されていない旧設定は、再選択するまで実行しない。"""
        event = explorer.event_trimmer
        event.save(event.state_path(self.ledger_path), {
            "settings": [{"id": "old", "reference": "0/旅行/海/beach.jpg", "threshold": 0.99, "start": 0, "end": 1}],
            "job": None,
        })
        with self.assertRaisesRegex(explorer.ExplorerError, "対象ディレクトリを指定"):
            explorer.event_trimmer_action(self.roots, self.ledger_path, self.state_path, {"action": "run", "id": "old"})

    def test_event_trimmer_recovers_the_published_file_after_interruption(self):
        """上書き直後に停止しても、元に戻したり再編集したりせず台帳と登録待ちを直す。"""
        movie = self.share_a / "event.mp4"
        movie.write_bytes(b"source video")
        self.update_ledger()
        temporary = self.share_a / ".thumb" / ".event-trim-test.mp4"
        temporary.write_bytes(b"cut")
        checkpoint = {
            "path": "0/event.mp4", "source": explorer._event_file_stamp(movie.stat()),
            "output": explorer._event_file_stamp(temporary.stat()), "temporary": temporary.name,
        }
        path = explorer.event_trimmer.state_path(self.ledger_path)
        explorer.event_trimmer.save(path, {"settings": [], "job": {"running": True, "checkpoint": checkpoint, "pending": []}})
        temporary.replace(movie)
        with patch.object(ledger, "probe_video", return_value={"duration": 3.0}):
            job = explorer.event_trimmer_status(self.roots, self.ledger_path)["job"]
        self.assertEqual((job["running"], job["stage"], job["pending"], job["checkpoint"]),
                         (False, "error", ["0/event.mp4"], None))
        self.assertEqual(movie.read_bytes(), b"cut")
        self.assertEqual(self.connection.execute("SELECT size FROM files WHERE path = ?", (str(movie),)).fetchone(), (3,))
        self.assertEqual(self.connection.execute("SELECT path FROM rag_pending").fetchall(), [(str(movie),)])

    def test_content_search_groups_by_file_and_scope(self):
        """内容検索はファイル単位にまとめ、範囲外と台帳にないファイルを除く。"""
        self.index()
        progress = []
        results = rag_search.search_text(
            "海", [str(self.share_a / "旅行")], self.state_path, report_progress=lambda *event: progress.append(event),
        )
        self.assertEqual(progress, [
            ("model", 0, 0), ("embedding", 0, 0), ("scope", 0, 0),
            ("compare", 0, 1), ("compare", 1, 1), ("finish", 0, 0),
        ])
        self.assertEqual([Path(item["path"]).name for item in results], ["memo.txt", "beach.jpg"])
        self.assertEqual(results[0]["hit"]["type"], "text")
        # 登録状態が古くても、台帳にないファイルは一覧に出さない。
        (self.share_a / "旅行" / "memo.txt").unlink()
        self.update_ledger()
        entries = explorer.content_entries(self.roots, self.connection, results, {})
        self.assertEqual([entry["path"] for entry in entries], ["0/旅行/海/beach.jpg"])

    def test_similar_search_excludes_itself(self):
        """類似検索は元のファイル（同じ内容）を結果から除く。"""
        self.index()
        progress = []
        results = rag_search.search_similar(
            self.share_a / "旅行" / "海" / "beach.jpg", [str(self.share_a)], self.state_path, lambda s, o: [],
            report_progress=lambda *event: progress.append(event),
        )
        self.assertEqual(progress, [("vectors", 0, 0), ("scope", 0, 0), ("compare", 0, 1), ("compare", 1, 1), ("finish", 0, 0)])
        self.assertNotIn("beach.jpg", [Path(item["path"]).name for item in results])


# 定数: 登録プロセスの代わり（起動を記録し、合図のファイルができるまで待ってから結果を書く）。
FAKE_WORKER = textwrap.dedent(
    """
    import argparse, json, os, time
    from pathlib import Path
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", action="append", default=[])
    parser.add_argument("--ledger")
    parser.add_argument("--state")
    parser.add_argument("--lock-fd", type=int)
    parser.add_argument("--pending-only", action="store_true")
    parser.add_argument("--include-unregistered", action="store_true")
    arguments = parser.parse_args()
    base = Path(arguments.state).parent
    with (base / "starts.txt").open("a") as output:
        print(os.getsid(0) == os.getpid(), file=output)
    while not (base / "go").exists():
        time.sleep(0.05)
    status = {"running": False, "progress": None, "result": {"roots": arguments.root}, "error": ""}
    if arguments.pending_only:
        status["result"]["pending_only"] = True
    if arguments.include_unregistered:
        status["result"]["include_unregistered"] = True
    (base / "explorer_rag_index.json").write_text(json.dumps(status))
    """
)


@unittest.skipUnless(sys.platform.startswith("linux"), "flockを使うためLinuxのみ")
class RagJobTest(unittest.TestCase):
    """RAG登録を別プロセスで起動し、状態を受け渡す。"""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.state_path = self.base / "rag.sqlite3"
        self.ledger_path = self.base / "ledger.sqlite3"
        self.worker = self.base / "worker.py"
        self.worker.write_text(FAKE_WORKER, encoding="utf-8")

    def tearDown(self):
        (self.base / "go").touch()
        import shutil

        shutil.rmtree(self.base, ignore_errors=True)

    def wait_status(self, predicate):
        """状態が条件を満たすまで待つ。"""
        for _ in range(200):
            status = rag_job.read_status(self.state_path)
            if predicate(status):
                return status
            time.sleep(0.05)
        self.fail(f"状態が変わりません: {status}")

    def test_runs_in_separate_session_once(self):
        """別セッションで1本だけ起動し、実行中の再起動要求では増やさず、終われば結果を返す。"""
        first = rag_job.start([Path("/share/a")], self.ledger_path, self.state_path, self.worker)
        self.assertTrue(first["running"])
        self.wait_status(lambda status: (self.base / "starts.txt").exists())
        again = rag_job.start([Path("/share/a")], self.ledger_path, self.state_path, self.worker)
        self.assertTrue(again["running"])
        self.assertTrue(rag_job.read_status(self.state_path)["running"])
        (self.base / "go").touch()
        done = self.wait_status(lambda status: not status["running"])
        self.assertEqual(done["result"], {"roots": ["/share/a"]})
        self.assertEqual(done["error"], "")
        self.assertEqual((self.base / "starts.txt").read_text().split(), ["True"])

    def test_reports_worker_that_ended_without_result(self):
        """実行中のままロックが空いていれば、途中で終わったと知らせる。"""
        rag_job.write_status(rag_job.status_path(self.state_path), {**rag_job.IDLE_STATUS, "running": True})
        status = rag_job.read_status(self.state_path)
        self.assertFalse(status["running"])
        self.assertIn("途中で終了", status["error"])

    def test_sync_waits_for_existing_worker_and_returns_its_own_result(self):
        """先に動いている登録を待ち、未登録分も照合した同期自身の結果を返す。"""
        args = ([Path("/share/a")], self.ledger_path, self.state_path, self.worker)
        rag_job.start(*args)
        self.wait_status(lambda status: (self.base / "starts.txt").exists())
        with ThreadPoolExecutor(max_workers=1) as pool:
            queued = pool.submit(rag_job.start, *args, include_unregistered=True)
            try:
                self.assertFalse(queued.done())
            finally:
                (self.base / "go").touch()
            self.assertEqual(queued.result(timeout=10)["result"], {"roots": ["/share/a"], "include_unregistered": True})
        self.assertEqual((self.base / "starts.txt").read_text().split(), ["True", "True"])


if __name__ == "__main__":
    unittest.main()
