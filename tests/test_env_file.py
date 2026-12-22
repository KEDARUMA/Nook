"""環境ごとの設定（.env）の読み込みを確かめる。"""

import sys
import json
import tempfile
import unittest
from pathlib import Path

# 定数: テスト対象のソースフォルダー。
RAG_ROOT = Path(__file__).resolve().parents[1]
if str(RAG_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(RAG_ROOT / "src"))

from rag import env_file  # noqa: E402


class EnvFileTests(unittest.TestCase):
    """KEY=値 の読み込み・| 区切り・EXPLORER_ROOTSの省略を確かめる。"""

    def write(self, text: str) -> Path:
        """一時フォルダーに .env を書いてそのパスを返す。"""
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = folder / ".env"
        path.write_text(text, encoding="utf-8")
        return path

    def test_reads_lists_and_skips_comments(self):
        """コメント・空行を無視し、引用符を外して | 区切りのパスを順に返す。"""
        path = self.write(
            "# コメント\n\nSHARE_MOUNTS=/mnt/a|/mnt/b\r\n"
            'SEARCH_ROOTS="/mnt/a/in box| /mnt/b/media |"\n'
        )
        self.assertEqual(env_file.env_list("SHARE_MOUNTS", path), ["/mnt/a", "/mnt/b"])
        self.assertEqual(env_file.search_roots(path), [Path("/mnt/a/in box"), Path("/mnt/b/media")])

    def test_explorer_roots_fall_back_to_search_roots(self):
        """EXPLORER_ROOTSが無ければSEARCH_ROOTS、あればそちらを使う。"""
        self.assertEqual(env_file.explorer_roots(self.write("SEARCH_ROOTS=/mnt/a\n")), [Path("/mnt/a")])
        both = self.write("SEARCH_ROOTS=/mnt/a\nEXPLORER_ROOTS=/mnt/b|/mnt/c\n")
        self.assertEqual(env_file.explorer_roots(both), [Path("/mnt/b"), Path("/mnt/c")])

    def test_missing_file_is_empty(self):
        """.env が無ければ空（呼び出し側で設定不足として止める）。"""
        missing = Path(self.enterContext(tempfile.TemporaryDirectory())) / ".env"
        self.assertEqual(env_file.load_env(missing), {})
        self.assertEqual(env_file.search_roots(missing), [])

    def test_json_arrays_and_storage(self):
        """JSONの配列では区切り文字を含むパスや接続情報も保持する。"""
        path = self.write("").with_name("nook.config.json")
        path.write_text(json.dumps({"FILE_MANAGER_ROOTS": ["/mnt/a|b", "/mnt/in box"],
                                    "SEARCH_ROOTS": ["/mnt/legacy-search"], "EXPLORER_ROOTS": ["/mnt/legacy-list"], "STORAGE_CONNECTIONS": [
            {"kind": "s3", "label": "test"}
        ]}), encoding="utf-8")
        self.assertEqual(env_file.explorer_roots(path), [Path("/mnt/a|b"), Path("/mnt/in box")])
        self.assertEqual(env_file.search_roots(path), [Path("/mnt/a|b"), Path("/mnt/in box")])
        self.assertEqual(env_file.load_env(path)["STORAGE_CONNECTIONS"][0]["label"], "test")

    def test_smb_mounts_and_search_roots_are_read_from_connections(self):
        """複数ルートを持つ共有は一度だけマウントし、検索には各フォルダーを渡す。"""
        path = self.write("").with_name("nook.config.json")
        path.write_text(json.dumps({"STORAGE_CONNECTIONS": [
            {"kind": "smb", "source": "//nas/share", "mount": "/mnt/share", "roots": [
                {"path": "/mnt/share/one", "label": "One"},
                {"path": "/mnt/share/two", "label": "Two"},
            ]},
            {"kind": "local", "roots": [
                {"path": "D:/data/photos", "label": "Photos"},
                {"path": "/mnt/d/data/archive/videos", "label": "Videos"},
            ]},
            {"kind": "s3", "label": "test"},
        ]}), encoding="utf-8")
        self.assertEqual(env_file.share_mounts(path), [("//nas/share", "/mnt/share")])
        self.assertEqual(env_file.search_roots(path), [
            Path("/mnt/share/one"), Path("/mnt/share/two"),
            Path("/mnt/d/data/photos"), Path("/mnt/d/data/archive/videos"),
        ])
        self.assertEqual(env_file.explorer_roots(path), [])

    def test_smb_root_cannot_leave_mount(self):
        """共有の上位を指すパスは受け付けない。"""
        share = {"kind": "smb", "source": "//nas/share", "mount": "/mnt/share"}
        for root in ("../private", {"path": "/mnt/share-other/media", "label": "Media"},
                     {"path": "/mnt/share/../private", "label": "Private"},
                     {"path": "media", "label": "Media"}, {"path": "/mnt/share/media", "label": " "}):
            with self.subTest(root=root), self.assertRaises(ValueError):
                env_file.connection_paths({**share, "roots": [root]})


if __name__ == "__main__":
    unittest.main()
