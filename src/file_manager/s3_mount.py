"""S3をNookの既存ファイル操作から利用するためのマウント処理。"""

import argparse
import errno
import json
import os
import signal
import stat
import sys
import tempfile
import threading
import time
import zlib
from dataclasses import dataclass
from pathlib import Path

from mfusepy import FUSE, FuseOSError, Operations

from .s3_storage import S3Storage, connect_s3

# 定数: サムネイルと操作用ファイルはローカルだけに置く。
CACHE_COMPONENT = ".thumb"


@dataclass
class Handle:
    """版を固定した読み取り、またはファイル単位の書き込みを保持する。"""

    name: str
    info: dict | None = None
    stream: object = None
    local_fd: int | None = None
    dirty: bool = False


class S3Mount(Operations):
    """ファイルのclose時にS3への書き込みを確定する。"""

    use_ns = True

    def __init__(self, storage, label, cache):
        self.storage = storage
        self.label = label
        self.cache = cache
        self.handles = {}
        self.locks = threading.RLock()
        self.serial = 0
        self.writers = {}

    # 関数: マウント直下の公開ディレクトリからの相対名を得る。
    def _name(self, path):
        parts = Path(path).parts
        if len(parts) < 2 or parts[1] != self.label:
            raise FuseOSError(errno.ENOENT)
        return "/".join(parts[2:])

    # 関数: キャッシュ作業用のパスをローカル保存先へ対応付ける。
    def _local(self, name):
        if CACHE_COMPONENT in name.split("/"):
            return self.cache / "thumbs" / name
        return None

    # 関数: S3の版をファイルのmtimeに反映する。
    def _attrs(self, info=None):
        modified = 0
        if info:
            # 秒精度が同じ上書きも既存の台帳が検出できるようにする。
            suffix = zlib.crc32(info["ETag"].encode()) % 1_000_000_000
            modified = int(info["LastModified"].timestamp()) * 10**9 + suffix
        kind = stat.S_IFREG | 0o600 if info else stat.S_IFDIR | 0o700
        return {"st_mode": kind, "st_nlink": 1 if info else 2, "st_size": info["ContentLength"] if info else 0,
                "st_mtime": modified, "st_ctime": modified, "st_atime": modified, "st_uid": os.getuid(), "st_gid": os.getgid()}

    # 関数: ファイルハンドルを割り当てる。
    def _handle(self, value):
        with self.locks:
            self.serial += 1
            self.handles[self.serial] = value
            return self.serial

    # 関数: ファイルやフォルダーの属性を返す。
    def getattr(self, path, fh=None):
        if path == "/":
            return self._attrs()
        name = self._name(path)
        local = self._local(name)
        if local is not None:
            info = local.stat()
            values = {key: getattr(info, key) for key in ("st_mode", "st_nlink", "st_size", "st_uid", "st_gid")}
            return {**values, "st_mtime": info.st_mtime_ns, "st_ctime": info.st_ctime_ns, "st_atime": info.st_atime_ns}
        with self.locks:
            writer = self.writers.get(name)
            if writer is not None:
                info = self._attrs(writer.info)
                info.update(st_mode=stat.S_IFREG | 0o600, st_nlink=1, st_size=os.fstat(writer.stream.fileno()).st_size)
                return info
        if not name:
            return self._attrs()
        info = self.storage.head(name)
        if info is not None:
            return self._attrs(info)
        if self.storage.is_directory(name):
            return self._attrs()
        raise FuseOSError(errno.ENOENT)

    # 関数: 直下の一覧を取得する。通信エラーを空一覧に置き換えない。
    def readdir(self, path, fh):
        if path == "/":
            return [".", "..", self.label]
        name = self._name(path)
        local = self._local(name)
        if local is not None:
            return [".", "..", *sorted(p.name for p in local.iterdir())]
        children = self.storage.children(name)
        child_cache = self._local(f"{name}/{CACHE_COMPONENT}" if name else CACHE_COMPONENT)
        children.pop(CACHE_COMPONENT, None)
        if child_cache.is_dir():
            children[CACHE_COMPONENT] = None
        return [".", "..", *sorted(children)]

    # 関数: 既存ファイルの版を固定して開く。
    def open(self, path, flags):
        name = self._name(path)
        local = self._local(name)
        if local is not None:
            return self._handle(Handle(name, local_fd=os.open(local, flags)))
        info = self.storage.head(name)
        if info is None:
            raise FuseOSError(errno.ENOENT)
        if flags & os.O_ACCMODE == os.O_RDONLY:
            return self._handle(Handle(name, info))
        return self._writer(name, flags, info)

    # 関数: 新規ファイルをローカルに書き始める。
    def create(self, path, mode, fi=None):
        name = self._name(path)
        local = self._local(name)
        if local is not None:
            flags = (getattr(fi, "flags", os.O_RDWR) if fi else os.O_RDWR) | os.O_CREAT
            return self._handle(Handle(name, local_fd=os.open(local, flags, mode)))
        info = self.storage.head(name)
        if info is not None or self.storage.is_directory(name):
            raise FuseOSError(errno.EEXIST)
        return self._writer(name, os.O_TRUNC, None)

    # 関数: 書き込み中の同名ファイルが競合しないようにする。
    def _writer(self, name, flags, info):
        with self.locks:
            if name in self.writers:
                raise FuseOSError(errno.EBUSY)
            stream = tempfile.TemporaryFile(dir=self.cache)
            try:
                if info is not None and not flags & os.O_TRUNC:
                    self.storage.download(name, info["ETag"], stream)
                stream.flush()
                handle = Handle(name, info, stream, dirty=bool(flags & os.O_TRUNC))
                self.writers[name] = handle
                return self._handle(handle)
            except BaseException:
                stream.close()
                raise

    # 関数: 開いている版の必要な範囲だけ読む。
    def read(self, path, size, offset, fh):
        handle = self.handles[fh]
        if handle.local_fd is not None:
            return os.pread(handle.local_fd, size, offset)
        if handle.stream is not None:
            return os.pread(handle.stream.fileno(), size, offset)
        count = min(size, max(0, handle.info["ContentLength"] - offset))
        return self.storage.read(handle.name, handle.info["ETag"], offset, count)

    # 関数: 受信したデータを一時ファイルへ書く。
    def write(self, path, data, offset, fh):
        handle = self.handles[fh]
        if handle.local_fd is not None:
            return os.pwrite(handle.local_fd, data, offset)
        with self.locks:
            handle.dirty = True
            return os.pwrite(handle.stream.fileno(), data, offset)

    # 関数: 書き込みをS3で確定させ、失敗は呼び出し元に返す。
    def flush(self, path, fh):
        handle = self.handles[fh]
        if handle.local_fd is not None:
            os.fsync(handle.local_fd)
        elif handle.stream is not None:
            with self.locks:
                if handle.dirty:
                    handle.info = self.storage.upload(handle.name, handle.stream, handle.info["ETag"] if handle.info else None)
                    handle.dirty = False
        return 0

    # 関数: 明示的な同期でも書き込みを確定する。
    def fsync(self, path, datasync, fh):
        return self.flush(path, fh)

    # 関数: 一時ファイルと書き込み予約を解放する。
    def release(self, path, fh):
        with self.locks:
            handle = self.handles.pop(fh)
            if handle.local_fd is not None:
                os.close(handle.local_fd)
            elif handle.stream is not None:
                self.writers.pop(handle.name, None)
                handle.stream.close()
        return 0

    # 関数: 書き込み先の長さを変更する。
    def truncate(self, path, length, fh=None):
        owned = fh is None
        handle_id = self.open(path, os.O_WRONLY) if owned else fh
        try:
            handle = self.handles[handle_id]
            if handle.local_fd is not None:
                os.ftruncate(handle.local_fd, length)
            else:
                with self.locks:
                    os.ftruncate(handle.stream.fileno(), length)
                    handle.dirty = True
            if owned:
                self.flush(path, handle_id)
        finally:
            if owned:
                self.release(path, handle_id)
        return 0

    # 関数: S3またはローカルキャッシュのディレクトリを作成する。
    def mkdir(self, path, mode):
        name = self._name(path)
        local = self._local(name)
        if local is not None:
            local.mkdir(mode=mode, parents=True)
        else:
            if not name or self.storage.head(name) or self.storage.is_directory(name):
                raise FuseOSError(errno.EEXIST)
            self.storage.mkdir(name)
        return 0

    # 関数: 指定したファイルを現在の版に限って削除する。
    def unlink(self, path):
        name = self._name(path)
        local = self._local(name)
        if local is not None:
            local.unlink()
        else:
            with self.locks:
                if name in self.writers:
                    raise FuseOSError(errno.EBUSY)
                info = self.storage.head(name)
                if info is None:
                    raise FuseOSError(errno.ENOENT)
                self.storage.delete(name, info["ETag"])
        return 0

    # 関数: 空になったディレクトリだけを取り除く。
    def rmdir(self, path):
        name = self._name(path)
        local = self._local(name)
        if local is not None:
            local.rmdir()
        else:
            if not name:
                raise FuseOSError(errno.EBUSY)
            if self.storage.children(name):
                raise FuseOSError(errno.ENOTEMPTY)
            info = self.storage.head(name + "/")
            if info is not None:
                self.storage.delete(name + "/", info["ETag"])
        return 0

    # 関数: コピー先の確定を確認してから元ファイルを取り除く。
    def rename(self, old, new, flags=0):
        source, target = self._name(old), self._name(new)
        source_local, target_local = self._local(source), self._local(target)
        if source == target:
            return 0
        if not source or not target or flags not in (0, 1) or target.startswith(source + "/"):
            raise FuseOSError(errno.EINVAL)
        if source_local is not None and target_local is not None:
            os.replace(source_local, target_local)
            return 0
        if target_local is not None:
            raise FuseOSError(errno.EXDEV)
        with self.locks:
            if any(name in (source, target) or name.startswith((source + "/", target + "/")) for name in self.writers):
                raise FuseOSError(errno.EBUSY)
            previous = self.storage.head(target)
            if self.storage.is_directory(target) or (previous and flags):
                raise FuseOSError(errno.EEXIST)
            etag = previous["ETag"] if previous else None
            if source_local is not None:
                with source_local.open("rb") as stream:
                    self.storage.upload(target, stream, etag)
                source_local.unlink()
                return 0
            info = self.storage.head(source)
            if info is None and previous is None:
                self.storage.rename_directory(source, target)
            elif info is None:
                raise FuseOSError(errno.ENOTDIR)
            else:
                self.storage.copy(source, target, info, etag)
                self.storage.delete(source, info["ETag"])
        return 0

    # 関数: ローカルキャッシュ間のハードリンクを扱う。
    def link(self, target, source):
        destination = self._local(self._name(target))
        origin = self._local(self._name(source))
        if destination is None or origin is None:
            raise FuseOSError(errno.EXDEV)
        os.link(origin, destination)
        return 0

    # 関数: クラウド上の権限はAWS側で管理し、作業ファイルの権限だけ変更する。
    def chmod(self, path, mode):
        local = self._local(self._name(path))
        if local is not None:
            local.chmod(mode)
        return 0

    # 関数: S3の最終更新日時を保持し、ローカルキャッシュだけ時刻を設定する。
    def utimens(self, path, times=None):
        local = self._local(self._name(path))
        if local is not None:
            os.utime(local, ns=times)
        return 0


# 関数: 要求スレッドではなく、親のNookプロセスが終了したときだけマウントを閉じる。
def stop_with_parent(owner):
    while os.getppid() == owner:
        time.sleep(0.5)
    os.kill(os.getpid(), signal.SIGTERM)


# 関数: サーバーが起動した専用プロセスで接続を提供する。
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mount", type=Path)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    settings = json.load(sys.stdin)
    owner = settings["owner"]
    if os.getppid() != owner:
        raise RuntimeError("Nookサーバーの状態を確認できません")
    threading.Thread(target=stop_with_parent, args=(owner,), name="nook-parent-watch", daemon=True).start()
    storage = S3Storage(connect_s3(settings), settings["bucket"], settings["prefix"])
    storage.check()
    try:
        FUSE(S3Mount(storage, settings["label"], args.cache), str(args.mount), foreground=True, fsname="nook-s3",
             attr_timeout=1, entry_timeout=1, negative_timeout=0, default_permissions=True, auto_unmount=True, max_threads=16)
    except RuntimeError:
        if os.getppid() == owner:
            raise


if __name__ == "__main__":
    main()
