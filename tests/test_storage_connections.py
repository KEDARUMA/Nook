"""追加ストレージの永続化と、S3のファイル操作を検証する。"""

import ctypes.util
import errno
import importlib.util
import io
import json
import multiprocessing
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from file_manager.storage_connections import Connections, connection_settings
from rag import env_file


class ConnectionsTest(unittest.TestCase):
    def test_video_decode_settings_use_cpu_limit_and_preserve_existing_config(self):
        """JSON・旧形式で自動設定、保存、上限適用を確認する。"""
        for name, original in (("nook.config.json", '{"OTHER": "keep"}'), (".env", "# keep\nOTHER=keep\n")):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                config = root / name
                config.write_text(original, encoding="utf-8")
                manager = Connections(root / "state", [], config)
                with patch.object(env_file, "video_decode_limit", return_value=24):
                    self.assertEqual(env_file.video_decode_settings(config), {"threads": None, "limit": 24, "effective": 24})
                    for invalid in (True, 0, 25, 2.5, "12"):
                        with self.assertRaises(ValueError):
                            manager.save_video_decode_threads(invalid)
                    self.assertEqual(config.read_text(encoding="utf-8"), original)
                    self.assertEqual(manager.save_video_decode_threads(12)["effective"], 12)
                with patch.object(env_file, "video_decode_limit", return_value=8):
                    self.assertEqual(env_file.video_decode_settings(config)["effective"], 8)
                    self.assertEqual(manager.save_video_decode_threads(None), {"threads": None, "limit": 8, "effective": 8})
                self.assertEqual(env_file.load_env(config)["OTHER"], "keep")
                if name == ".env":
                    self.assertTrue(config.read_text(encoding="utf-8").startswith(original))

    def test_grouped_smb_expands_in_position_before_s3(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / "nook.config.json"
            ident = "a" * 32
            config.write_text(json.dumps({"STORAGE_CONNECTIONS": [
                {"kind": "smb", "source": "//nas/share", "mount": "/mnt/share", "roots": [
                    {"path": "/mnt/share/first", "label": "共有フォルダー"}, "second",
                ]},
                {"kind": "s3", "id": ident, "label": "test"},
            ]}), encoding="utf-8")
            state = home / "state"
            manager = Connections(state, [], config)
            self.assertEqual(manager.names(), ["共有フォルダー", "second", "test"])
            self.assertEqual(manager.roots(), [Path("/mnt/share/first"), Path("/mnt/share/second"), state / "mounts" / ident / "objects"])
            self.assertEqual([item["root"] for item in manager.describe()], [0, 1, 2])
            self.assertEqual([item["kind"] for item in manager.describe()], ["smb", "smb", "s3"])
            self.assertEqual([item["label"] for item in manager.describe()], manager.names())

    def test_json_persists_connections_without_changing_other_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            added = root / "local"
            added.mkdir()
            config = root / "nook.config.json"
            original = {"FILE_MANAGER_ROOTS": ["/mnt/a|b"]}
            config.write_text(json.dumps(original), encoding="utf-8")
            manager = Connections(root / "state", [], config)
            self.assertEqual(manager.add({"kind": "local", "path": str(added), "label": "追加"}), 0)
            stored = json.loads(config.read_text(encoding="utf-8"))
            self.assertEqual(stored.pop("STORAGE_CONNECTIONS"), manager.records)
            self.assertEqual(stored, original)
            self.assertEqual(Connections(root / "state", [], config).roots(), [added])

    def test_s3_connection_error_does_not_signal_a_deleted_file(self):
        from file_manager.ledger import path_missing

        with patch("file_manager.ledger.os.lstat", side_effect=OSError(errno.EIO, "offline")):
            self.assertFalse(path_missing("/unreachable.txt"))
        with patch("file_manager.ledger.os.lstat", side_effect=FileNotFoundError):
            self.assertTrue(path_missing("/removed.txt"))

    def test_append_and_restore_local_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first, added = root / "first", root / "added"
            first.mkdir()
            added.mkdir()
            config = root / ".env"
            config.write_bytes(b"# local settings\r\nSEARCH_ROOTS=/mnt/example\r\n")
            manager = Connections(root / "state", [first], config)
            self.assertFalse(manager.authorized("wrong"))
            self.assertTrue(manager.authorized(manager.code))
            self.assertEqual(manager.add({"kind": "local", "path": str(added), "label": "追加"}), 1)
            restored = Connections(root / "state", [first], config)
            self.assertEqual(restored.roots(), [first, added])
            self.assertEqual(restored.names(), ["first", "追加"])
            self.assertTrue(config.read_bytes().startswith(b"# local settings\r\nSEARCH_ROOTS=/mnt/example\r\nSTORAGE_CONNECTIONS="))
            self.assertFalse((root / "state" / "connections.json").exists())
            with self.assertRaisesRegex(ValueError, "登録済み"):
                restored.add({"kind": "local", "path": str(added)})

    def test_legacy_mount_id_is_migrated_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = root / "state"
            state.mkdir()
            config = root / ".env"
            config.write_text("SEARCH_ROOTS=/mnt/example\n", encoding="utf-8")
            ident = "a" * 32
            legacy = state / "connections.json"
            data = [{"id": ident, "kind": "s3", "label": "test", "bucket": "demo-bucket", "prefix": "test"}]
            legacy.write_text(json.dumps(data), encoding="utf-8")
            manager = Connections(state, [], config)
            self.assertEqual(manager.roots(), [state / "mounts" / ident / "objects"])
            self.assertEqual(manager.records, data)
            self.assertFalse(legacy.exists())
            self.assertIn(ident, config.read_text(encoding="utf-8"))
            config.write_text("STORAGE_CONNECTIONS=[]\n", encoding="utf-8")
            self.assertEqual(Connections(state, [], config).records, [])

    def test_s3_settings_keep_prefix_and_reject_traversal(self):
        settings = {"kind": "s3", "bucket": "example-bucket", "region": "ap-northeast-1", "profile": "nook"}
        result = connection_settings({**settings, "prefix": "/library/video/"})
        self.assertEqual(result["prefix"], "library/video")
        with self.assertRaises(ValueError):
            connection_settings({**settings, "prefix": "library/../private"})

    def test_grouped_s3_restores_each_prefix_and_keeps_existing_mount(self):
        """既存IDと表示順を維持し、各プレフィックスへ操作を振り分ける。"""
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / "nook.config.json"
            ident = "a" * 32
            s3 = {"kind": "s3", "bucket": "demo-bucket", "profile": "nook", "roots": [
                {"path": "test/", "label": "Test", "id": ident},
                {"path": "data/photos/", "label": "Photos"},
            ]}
            local = {"kind": "local", "roots": [
                {"path": "D:/storage/inbox", "label": "Inbox"},
                {"path": "/mnt/d/storage/archive/videos", "label": "Videos"},
            ]}
            config.write_text(json.dumps({"STORAGE_CONNECTIONS": [s3, local]}), encoding="utf-8")
            manager = Connections(home / "state", [], config)
            first, second = manager.remote_roots()
            self.assertEqual(first, home / "state" / "mounts" / ident / "objects")
            self.assertNotEqual(first, second)
            self.assertEqual(manager.roots(), [
                first, second, Path("/mnt/d/storage/inbox"), Path("/mnt/d/storage/archive/videos"),
            ])
            self.assertEqual(manager.names(), ["Test", "Photos", "Inbox", "Videos"])
            with patch.object(manager, "_mount") as mount:
                manager.restore()
            self.assertEqual([call.args[0]["prefix"] for call in mount.call_args_list], ["test", "data/photos"])
            with patch("file_manager.s3_storage.connect_s3", return_value=S3Memory()):
                backend, key = manager.remote(second / "folder" / "photo.jpg")
                self.assertEqual(backend.key(key), "data/photos/folder/photo.jpg")
            s3["roots"].reverse()
            config.write_text(json.dumps({"STORAGE_CONNECTIONS": [s3]}), encoding="utf-8")
            self.assertEqual(Connections(home / "state", [], config).remote_roots(), (second, first))
            s3["roots"].append({"path": "data/", "label": "Overlapping"})
            config.write_text(json.dumps({"STORAGE_CONNECTIONS": [s3]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "重複"):
                Connections(home / "state", [], config)

    def test_s3_add_persists_prefix_in_roots(self):
        """画面から追加したS3接続も同じroots形式で保存する。"""
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / "nook.config.json"
            manager = Connections(home / "state", [], config)
            with patch.object(manager, "_mount") as mount:
                self.assertEqual(manager.add({"kind": "s3", "bucket": "demo-bucket",
                                              "prefix": "data/photos/", "label": "Photos"}), 0)
            mounted = mount.call_args.args[0]
            stored = json.loads(config.read_text(encoding="utf-8"))["STORAGE_CONNECTIONS"][0]
            self.assertEqual(stored["roots"], [{"path": "data/photos", "label": "Photos"}])
            restored = Connections(home / "state", [], config)
            self.assertEqual(restored.remote_roots(), (home / "state" / "mounts" / mounted["id"] / "objects",))

    def test_s3_move_does_not_delete_changed_object(self):
        from file_manager.s3_storage import S3Storage

        client = S3Memory()
        storage = S3Storage(client, "example-bucket", "video")
        client.put_object("example-bucket", "video/a.txt", b"old")
        versions = storage.snapshot("a.txt", False)
        client.put_object("example-bucket", "video/a.txt", b"new")
        with self.assertRaises(OSError):
            storage.remove_snapshot("a.txt", False, versions)
        self.assertEqual(client.objects["video/a.txt"][0], b"new")

    def test_s3_trash_survives_remount_and_keeps_legacy_mark_protected(self):
        """マウントの属性が変わっても同じ版だけを消し、旧マークは入れ直すまで保護する。"""
        from file_manager import ledger, server
        from file_manager.s3_storage import S3Storage

        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            root = home / "mount"
            item = root / "demo"
            item.mkdir(parents=True)
            client = S3Memory()
            backend = S3Storage(client, "example-bucket", "test")
            backend.mkdir("demo")
            client.put_object("example-bucket", "test/demo/item.txt", b"sample")
            remote = SimpleNamespace(remote_roots=lambda: (root,),
                                     remote=lambda path: (backend, path.relative_to(root).as_posix()))
            with patch.object(server.ExplorerRequestHandler, "storage", remote), closing(ledger.connect(home / "ledger")) as db:
                self.assertTrue(server.mark_trash([root], db, ["0/demo"], "first")[0]["ok"])
                identity, = db.execute("SELECT id FROM trash").fetchone()
                db.execute("UPDATE trash SET stamp = ?", (server._operation_stamp(item, check_ctime=False),))
                db.commit()
                result, = server.empty_trash([root], db, [identity], home / "stars.json", None, None)
                self.assertFalse(result["ok"])
                self.assertIn("もう一度ゴミ箱", result["error"])
                self.assertIn("test/demo/item.txt", client.objects)
                self.assertTrue(server.restore_trash([root], db, [identity])["results"][0]["ok"])
                self.assertTrue(server.mark_trash([root], db, ["0/demo"], "second")[0]["ok"])
                identity, = db.execute("SELECT id FROM trash").fetchone()
                old_inode = item.stat().st_ino
                item.rename(home / "old-mount")
                item.mkdir()
                self.assertNotEqual(item.stat().st_ino, old_inode)
                backend = S3Storage(client, "example-bucket", "test")
                result, = server.empty_trash([root], db, [identity], home / "stars.json", None, None)
                self.assertTrue(result["ok"], result)
                self.assertFalse(client.objects)
                self.assertIsNone(db.execute("SELECT 1 FROM trash").fetchone())

    def test_s3_trash_rejects_changes_and_retries_remaining_versions(self):
        """削除中の上書きも条件付き削除で保護し、削除済みのキーは再試行で飛ばす。"""
        from file_manager.s3_storage import S3Storage

        client = S3Memory()
        backend = S3Storage(client, "example-bucket", "test")
        first, last = "test/demo/z.txt", "test/demo/a.txt"
        for key in (first, last):
            client.put_object("example-bucket", key, b"old")
        versions = backend.trash_versions("demo")
        original_delete = client.delete_object

        def interrupt(Bucket, Key, IfMatch):
            """途中の1件だけ失敗させる。"""
            if Key == last:
                client._error(500)
            original_delete(Bucket, Key, IfMatch)

        with patch.object(client, "delete_object", side_effect=interrupt), self.assertRaises(OSError):
            backend.remove_trash_versions("demo", versions)
        self.assertEqual(set(client.objects), {last})
        backend.remove_trash_versions("demo", versions)
        self.assertFalse(client.objects)

        def overwrite(Bucket, Key, IfMatch):
            """事前照合と条件付き削除の間に別の版を作る。"""
            client.put_object(Bucket, Key, b"new")
            original_delete(Bucket, Key, IfMatch)

        client.put_object("example-bucket", last, b"old")
        versions = backend.trash_versions("demo")
        with patch.object(client, "delete_object", side_effect=overwrite), self.assertRaises(OSError):
            backend.remove_trash_versions("demo", versions)
        self.assertEqual(client.objects[last][0], b"new")
        with self.assertRaises(OSError):
            backend.remove_trash_versions("demo", versions)
        self.assertEqual(client.objects[last][0], b"new")


class S3Memory:
    """HTTPを使用せず、S3の版チェックとデータを検査する。"""

    def __init__(self):
        self.objects = {}
        self.serial = 0
        self.meta = SimpleNamespace(endpoint_url="https://s3.example.test")

    def _error(self, status):
        from botocore.exceptions import ClientError

        raise ClientError({"Error": {"Code": str(status)}, "ResponseMetadata": {"HTTPStatusCode": status}}, "test")

    def _condition(self, key, IfMatch=None, IfNoneMatch=None):
        current = self.objects.get(key)
        if (IfMatch and (current is None or current[1] != IfMatch)) or (IfNoneMatch and current):
            self._error(412)

    def put_object(self, Bucket, Key, Body, IfMatch=None, IfNoneMatch=None, **kwargs):
        self._condition(Key, IfMatch, IfNoneMatch)
        self.serial += 1
        self.objects[Key] = (Body if isinstance(Body, bytes) else Body.read(), str(self.serial), datetime.now(timezone.utc))
        return {"ETag": str(self.serial)}

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            self._error(404)
        value, etag, modified = self.objects[Key]
        return {"ContentLength": len(value), "ETag": etag, "LastModified": modified}

    def list_objects_v2(self, Bucket, Prefix, Delimiter=None, MaxKeys=None):
        files, folders = [], set()
        for key, (value, etag, modified) in self.objects.items():
            if not key.startswith(Prefix):
                continue
            remaining = key[len(Prefix):]
            if Delimiter and Delimiter in remaining:
                folders.add(Prefix + remaining.split(Delimiter)[0] + Delimiter)
            else:
                files.append({"Key": key, "ETag": etag, "Size": len(value), "LastModified": modified})
        return {"Contents": files[:MaxKeys], "CommonPrefixes": [{"Prefix": folder} for folder in sorted(folders)]}

    def get_object(self, Bucket, Key, IfMatch, Range=None):
        self._condition(Key, IfMatch)
        value = self.objects[Key][0]
        if Range:
            start, end = map(int, Range.removeprefix("bytes=").split("-"))
            value = value[start:end + 1]
        return {"Body": io.BytesIO(value)}

    def copy_object(self, Bucket, Key, CopySource, CopySourceIfMatch, IfMatch=None, IfNoneMatch=None):
        source = CopySource["Key"]
        self._condition(source, CopySourceIfMatch)
        return {"CopyObjectResult": self.put_object(Bucket, Key, self.objects[source][0], IfMatch, IfNoneMatch)}

    def delete_object(self, Bucket, Key, IfMatch):
        self._condition(Key, IfMatch)
        del self.objects[Key]


# 関数: テスト専用のマウントを終了可能な別プロセスで動かす。
def mount_memory(mount, cache):
    from mfusepy import FUSE
    from file_manager.s3_mount import S3Mount
    from file_manager.s3_storage import S3Storage

    fs = S3Mount(S3Storage(S3Memory(), "test-bucket"), "objects", cache)
    FUSE(fs, str(mount), foreground=True, default_permissions=True, auto_unmount=True,
         attr_timeout=0, entry_timeout=0, negative_timeout=0, max_threads=16)


@unittest.skipUnless(sys.platform == "linux" and Path("/dev/fuse").exists() and ctypes.util.find_library("fuse3"), "FUSEが利用できません")
class S3MountTest(unittest.TestCase):
    def test_file_and_folder_operations(self):
        if not importlib.util.find_spec("mfusepy"):
            self.skipTest("mfusepyが利用できません")
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            mount, cache = temp / "mount", temp / "cache"
            mount.mkdir()
            cache.mkdir()
            process = multiprocessing.get_context("fork").Process(target=mount_memory, args=(mount, cache))
            process.start()
            try:
                expires = time.monotonic() + 10
                while not os.path.ismount(mount) and process.is_alive() and time.monotonic() < expires:
                    time.sleep(0.05)
                self.assertTrue(os.path.ismount(mount))
                root = mount / "objects"
                folder = root / "folder"
                folder.mkdir()
                source = folder / "見本.txt"
                source.write_bytes(b"S3 content")
                with source.open("rb") as stream:
                    stream.seek(3)
                    self.assertEqual(stream.read(3), b"con")
                cache = root / ".thumb"
                cache.mkdir()
                staged = cache / "staged.txt"
                staged.write_text("replacement", encoding="utf-8")
                shutil.copyfile(staged, root / "copied.txt")
                self.assertEqual((root / "copied.txt").read_text(encoding="utf-8"), "replacement")
                staged.replace(source)
                self.assertEqual(source.read_text(encoding="utf-8"), "replacement")
                moved = root / "moved"
                folder.rename(moved)
                self.assertFalse(folder.exists())
                self.assertEqual((moved / source.name).read_text(encoding="utf-8"), "replacement")
                shutil.rmtree(moved)
                self.assertFalse(moved.exists())
                (root / "copied.txt").unlink()
                self.assertEqual(list(root.iterdir()), [root / ".thumb"])
                self.check_nook_workflow(root, temp)
            finally:
                if os.path.ismount(mount):
                    subprocess.run(["fusermount3", "-u", str(mount)], check=True)
                    process.join(5)
                if process.is_alive():
                    process.terminate()
                    process.join(5)
                if process.is_alive():
                    process.kill()
                    process.join()

    # 関数: 既存の台帳、ファイル操作、名前検索からS3を扱えることを確認する。
    def check_nook_workflow(self, root, temp):
        from file_manager import ledger, server

        local = temp / "local"
        local.mkdir()
        (local / "upload.txt").write_text("test content", encoding="utf-8")
        db_path = temp / "ledger.sqlite3"
        roots = [local, root]
        connection = SimpleNamespace(remote_roots=lambda: (root,))
        with patch.object(server.ExplorerRequestHandler, "storage", connection), closing(ledger.connect(db_path)) as db:
            ledger.update_ledger(db, roots, progress=lambda _: None, full_folders=(root,))
            server.create_folder(roots, db, "1", "folder")
            uploaded = server.save_dropped_file(roots, db_path, "1", "browser.txt", "b" * 32,
                                                io.BytesIO(b"browser content"), 15, track_rag=True)
            self.assertEqual((root / "browser.txt").read_bytes(), b"browser content")
            self.assertEqual(uploaded["path"], "1/browser.txt")
            result = server.move_entries(roots, db, ["0/upload.txt"], "1/folder")
            self.assertTrue(result[0]["ok"], result)
            self.assertFalse((local / "upload.txt").exists())
            destination = root / "folder" / "upload.txt"
            self.assertEqual(destination.read_text(encoding="utf-8"), "test content")
            self.assertEqual(db.execute("SELECT mtime_ns FROM files WHERE path=?", (str(destination),)).fetchone()[0],
                             destination.stat().st_mtime_ns)
            result = server.delete_entries(roots, db, [uploaded["path"]])
            self.assertTrue(result[0]["ok"], result)
            self.assertFalse((root / "browser.txt").exists())
