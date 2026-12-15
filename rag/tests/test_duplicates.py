"""重複グルーピングの判定・色分けと、削除対象の検査・削除処理を確認する。"""

import importlib.util
import math
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

# 定数: 対象実装とテスト用一時領域の基準。
RAG_ROOT = Path(__file__).resolve().parents[1]


def _load_module():
    """外部依存の無い重複処理モジュールを読み込む。"""
    spec = importlib.util.spec_from_file_location(
        "duplicates_tests", RAG_ROOT / "src/rag_poc/duplicates.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# 定数: テスト対象モジュール。
DUPLICATES = _load_module()


def _normalize(vector):
    """ベクトルを長さ1にする。"""
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


def _dot(left, right):
    """2ベクトルのコサイン類似度を返す。"""
    return sum(a * b for a, b in zip(_normalize(left), _normalize(right)))


def _python_pair_score(left, right):
    """numpyを使わず、本体と同じフレーム単位の一致度を計算する。"""
    def directed(source, target):
        """sourceの各ベクトルがtargetの最も似たベクトルと持つ類似度の平均。"""
        return sum(max(_dot(x, y) for y in target) for x in source) / len(source)

    return min(directed(left, right), directed(right, left))


# 定数: ファイル種別からQdrantのポイント種別への対応。
POINT_TYPES = {"image": "image", "text": "text", "video": "video_frame", "pdf": "pdf_page"}


class FakeQdrant:
    """全件比較で近傍検索を代替する、テスト用のQdrantクライアント。"""

    def __init__(self, files):
        """ファイルごとのベクトルを、ペイロード付きのポイントへ展開する。"""
        self.points = []
        self.vectors = {}
        for item in files:
            self.vectors[item["path"]] = item["vectors"]
            for index, vector in enumerate(item["vectors"]):
                payload = {
                    "source_id": item["path"],
                    "file": item["path"],
                    "file_hash": item["hash"],
                    "type": "image" if item["kind"] == "zip" else POINT_TYPES[item["kind"]],
                    "width": 8,
                    "height": 6,
                }
                if item["kind"] == "zip":
                    payload["archive_member"] = f"{index:03d}.png"
                self.points.append(SimpleNamespace(vector=vector, payload=payload))

    def count(self, collection_name, exact):
        """全ポイント数を返す。"""
        return SimpleNamespace(count=len(self.points))

    def scroll(self, collection_name, limit, offset, with_payload, with_vectors):
        """全ポイントを順番に返す。"""
        start = offset or 0
        end = start + limit
        return self.points[start:end], (end if end < len(self.points) else None)

    def query_batch_points(self, collection_name, requests):
        """各ベクトルに近い上位のポイントを、類似度の下限付きで返す。"""
        responses = []
        for vector in requests:
            scored = sorted(
                ((_dot(vector, point.vector), point) for point in self.points),
                key=lambda item: -item[0],
            )
            responses.append(SimpleNamespace(points=[
                SimpleNamespace(score=score, payload=point.payload)
                for score, point in scored[: DUPLICATES.NEIGHBOR_LIMIT + 1]
                if score >= DUPLICATES.CANDIDATE_SCORE_FLOOR
            ]))
        return responses


class GroupingTests(unittest.TestCase):
    """似たファイルのグループ化と、完全一致の色分けを確認する。"""

    def setUp(self):
        """実在確認に使うファイルの置き場所を用意する。"""
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=RAG_ROOT / "output")))

    def file(self, name, kind, vector, file_hash, frames=None):
        """実ファイルを作り、グループ化の入力を返す。"""
        path = self.root / name
        path.write_bytes(file_hash.encode("utf-8"))
        return {
            "path": str(path), "kind": kind, "hash": file_hash,
            "vectors": frames if frames is not None else [vector],
        }

    def group(self, files, progress=None, threshold=0.95):
        """純Pythonの近傍検索と一致度でグループ化し、ファイル名の組で返す。"""
        client = FakeQdrant(files)
        groups, _count = DUPLICATES.group_duplicates(
            client, "test", threshold=threshold, progress=progress,
            build_request=lambda vector: vector,
            load_vectors=lambda _client, _name, source_id: client.vectors[source_id],
            pair_score=_python_pair_score,
        )
        return groups

    def names(self, groups):
        """グループをファイル名の組の一覧にする。"""
        return [[Path(item["path"]).name for item in group["files"]] for group in groups]

    def test_similar_files_are_grouped_and_identical_files_colored(self):
        """類似度がしきい値以上の組をまとめ、同じハッシュの組だけ同じ色番号にする。"""
        files = [
            self.file("a.png", "image", [1.0, 0.0], "h1"),
            self.file("b.png", "image", [1.0, 0.0], "h1"),
            self.file("c.png", "image", [0.98, 0.199], "h2"),
            self.file("far.png", "image", [0.0, 1.0], "h3"),
        ]
        groups = self.group(files)
        self.assertEqual(self.names(groups), [["a.png", "b.png", "c.png"]])
        items = groups[0]["files"]
        self.assertEqual([item["identical_color"] for item in items], [0, 0, None])
        self.assertEqual(items[0]["width"], 8)

    def test_similarity_does_not_chain(self):
        """A≈B、B≈CでもA≉Cなら3件を1グループにしない（連鎖させない）。"""
        angle = math.radians(12)
        files = [
            self.file("a.png", "image", [1.0, 0.0], "h1"),
            self.file("b.png", "image", [math.cos(angle), math.sin(angle)], "h2"),
            self.file("c.png", "image", [math.cos(2 * angle), math.sin(2 * angle)], "h3"),
        ]
        groups = self.group(files)
        self.assertEqual([len(group) for group in self.names(groups)], [2])
        self.assertNotEqual(set(self.names(groups)[0]), {"a.png", "c.png"})

    def test_shared_intro_only_is_not_grouped(self):
        """共通の先頭部分（黒画面・アイキャッチ）だけ同じで本編が違う動画はまとめない。"""
        intro, first, second = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]
        files = [
            self.file("a.mp4", "video", None, "h1", frames=[intro, first, first]),
            self.file("b.mp4", "video", None, "h2", frames=[intro, second, second]),
        ]
        self.assertEqual(self.group(files), [])

    def test_same_content_with_different_length_is_grouped(self):
        """同じ映像をフレームの数だけ変えた動画は、一致度が高くまとまる。"""
        intro, body = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]
        files = [
            self.file("a.mp4", "video", None, "h1", frames=[intro, body, body]),
            self.file("b.mp4", "video", None, "h2", frames=[intro, body]),
        ]
        self.assertEqual(self.names(self.group(files)), [["a.mp4", "b.mp4"]])

    def test_score_excludes_identical_partner(self):
        """類似度は内容が同じ相手を除いた最低値にし、同じ相手だけなら完全一致にする。"""
        angle = math.radians(10)
        files = [
            self.file("a.png", "image", [1.0, 0.0], "h1"),
            self.file("b.png", "image", [1.0, 0.0], "h1"),
            self.file("c.png", "image", [math.cos(angle), math.sin(angle)], "h2"),
            self.file("x.png", "image", [0.0, 1.0], "h3"),
            self.file("y.png", "image", [0.0, 1.0], "h3"),
        ]
        groups = {
            tuple(Path(item["path"]).name for item in group["files"]): group["files"]
            for group in self.group(files, threshold=0.9)
        }
        mixed = groups[("a.png", "b.png", "c.png")]
        self.assertAlmostEqual(mixed[0]["score"], math.cos(angle), places=6)
        self.assertFalse(mixed[0]["identical_only"])
        self.assertTrue(all(item["identical_only"] for item in groups[("x.png", "y.png")]))

    def test_default_threshold_is_095(self):
        """既定のしきい値は0.95。"""
        self.assertEqual(DUPLICATES.DUPLICATE_SIMILARITY_THRESHOLD, 0.95)

    def test_single_files_and_other_types_are_not_grouped(self):
        """1件だけのファイルと、種類の違うファイルはグループにしない。"""
        files = [
            self.file("a.png", "image", [1.0, 0.0], "h1"),
            self.file("a.txt", "text", [1.0, 0.0], "h2"),
            self.file("b.mp4", "video", [1.0, 0.0], "h3"),
        ]
        self.assertEqual(self.group(files), [])

    def test_same_hash_is_grouped_even_below_threshold(self):
        """内容が同じファイルは、ベクトルが離れていても同じグループにする。"""
        files = [
            self.file("a.pdf", "pdf", [1.0, 0.0], "same"),
            self.file("b.pdf", "pdf", [0.0, 1.0], "same"),
        ]
        groups = self.group(files)
        self.assertEqual(self.names(groups), [["a.pdf", "b.pdf"]])
        self.assertEqual([item["identical_color"] for item in groups[0]["files"]], [0, 0])

    def test_archive_entry_has_no_member_fields(self):
        """書庫は丸ごと1ファイルとして扱い、メンバー固有の表示項目を持たない。"""
        files = [
            self.file("a.zip", "zip", None, "z1", frames=[[1.0, 0.0], [0.0, 1.0]]),
            self.file("b.rar", "zip", None, "z2", frames=[[1.0, 0.0], [0.0, 1.0]]),
        ]
        items = self.group(files)[0]["files"]
        self.assertEqual([item["type"] for item in items], ["zip", "zip"])
        self.assertIsNone(items[0]["archive_member"])
        self.assertIsNone(items[0]["width"])

    def test_missing_file_is_excluded(self):
        """登録はあっても実ファイルが無いものはグループに入れない。"""
        files = [
            self.file("a.png", "image", [1.0, 0.0], "h1"),
            self.file("b.png", "image", [1.0, 0.0], "h2"),
        ]
        Path(files[1]["path"]).unlink()
        self.assertEqual(self.group(files), [])

    def test_progress_reports_load_and_compare(self):
        """読み込みと比較の進捗が、それぞれ全件数まで通知される。"""
        events = []
        files = [
            self.file("a.png", "image", [1.0, 0.0], "h1"),
            self.file("b.png", "image", [1.0, 0.0], "h2"),
        ]
        self.group(files, progress=events.append)
        load = [event for event in events if event["phase"] == "load"]
        compare = [event for event in events if event["phase"] == "compare"]
        self.assertEqual((load[-1]["processed"], load[-1]["total"]), (2, 2))
        self.assertEqual((compare[-1]["processed"], compare[-1]["total"]), (1, 1))

    def test_candidate_requires_enough_near_points_both_ways(self):
        """近い点の割合が片方向でも足りない組は、一致度を計算しない。"""
        files = {"a": {"count": 4}, "b": {"count": 4}}
        enough = {("a", "b"): 2, ("b", "a"): 2}
        one_way = {("a", "b"): 4, ("b", "a"): 1}
        self.assertEqual(DUPLICATES._candidate_pairs(files, enough, 0.95), [("a", "b")])
        self.assertEqual(DUPLICATES._candidate_pairs(files, one_way, 0.95), [])


class DeleteTests(unittest.TestCase):
    """削除対象の検査と、実ファイル・台帳・ポイントの削除を確認する。"""

    def setUp(self):
        """検索対象フォルダーと対象外フォルダーを用意する。"""
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=RAG_ROOT / "output")))
        self.data = self.root / "data"
        self.outside = self.root / "outside"
        self.data.mkdir()
        self.outside.mkdir()
        self.state = self.root / "state.sqlite3"

    def test_outside_path_is_rejected(self):
        """検索対象フォルダー外のファイルが1件でもあれば全体を拒否する。"""
        inside = self.data / "a.txt"
        outside = self.outside / "b.txt"
        inside.write_text("a", encoding="utf-8")
        outside.write_text("b", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "フォルダー外"):
            DUPLICATES.validate_delete_paths([str(inside), str(outside)], self.data)
        self.assertTrue(inside.is_file())

    def test_any_configured_root_is_allowed(self):
        """検索対象フォルダーが複数あれば、どの配下のファイルも削除対象にできる。"""
        second = self.root / "second"
        second.mkdir()
        inside = second / "c.txt"
        inside.write_text("c", encoding="utf-8")
        paths = DUPLICATES.validate_delete_paths([str(inside)], [self.data, second])
        self.assertEqual(paths, [inside.resolve()])

    def test_missing_directory_and_empty_are_rejected(self):
        """存在しないパス・フォルダー・空指定は拒否する。"""
        with self.assertRaises(ValueError):
            DUPLICATES.validate_delete_paths([], self.data)
        with self.assertRaises(ValueError):
            DUPLICATES.validate_delete_paths([str(self.data / "none.txt")], self.data)
        (self.data / "sub").mkdir()
        with self.assertRaises(ValueError):
            DUPLICATES.validate_delete_paths([str(self.data / "sub")], self.data)

    def test_delete_removes_file_points_and_manifest(self):
        """実ファイル、ポイント、台帳の行を削除し、失敗は個別に記録する。"""
        first = self.data / "a.txt"
        second = self.data / "b.txt"
        first.write_text("a", encoding="utf-8")
        second.write_text("b", encoding="utf-8")
        with closing(sqlite3.connect(self.state)) as connection:
            connection.execute(
                "CREATE TABLE indexed_files (source_id TEXT PRIMARY KEY, file_path TEXT NOT NULL, "
                "file_hash TEXT NOT NULL, indexed_at TEXT NOT NULL, index_version TEXT NOT NULL DEFAULT '')"
            )
            connection.executemany(
                "INSERT INTO indexed_files VALUES (?, ?, 'h', 't', '')",
                [("id-a.txt", str(first)), ("id-b.txt", str(second))],
            )
            connection.commit()
        paths = DUPLICATES.validate_delete_paths([str(first), str(second), str(first)], self.data)
        self.assertEqual(len(paths), 2)
        deleted_points = []

        def delete_points(source_id):
            """2件目はポイント削除に失敗させる。"""
            if source_id == "id-b.txt":
                raise RuntimeError("接続エラー")
            deleted_points.append(source_id)

        summary = DUPLICATES.delete_files(
            paths, self.state, delete_points, lambda path: f"id-{path.name}"
        )
        self.assertEqual(summary["deleted"], [str(paths[0])])
        self.assertEqual(len(summary["errors"]), 1)
        self.assertIn("接続エラー", summary["errors"][0]["error"])
        self.assertEqual(deleted_points, ["id-a.txt"])
        self.assertFalse(first.exists())
        with closing(sqlite3.connect(self.state)) as connection:
            rows = [row[0] for row in connection.execute("SELECT source_id FROM indexed_files")]
        self.assertEqual(rows, ["id-b.txt"])


if __name__ == "__main__":
    unittest.main()
