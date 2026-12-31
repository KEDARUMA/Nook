"""ファイルマネージャーで追加した接続と、そのマウントを管理する。"""

import atexit
import json
import logging
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

from rag import env_file

# 定数: 接続設定名と旧設定の移行元。
STORAGE_KEY = "STORAGE_CONNECTIONS"
LEGACY_SETTINGS = "connections.json"
ADMIN_CODE = "admin-code"
LOGGER = logging.getLogger(__name__)


# 関数: Windows、UNC、WSLのパスを接続済みのフォルダーに変換する。
def mounted_folder(value, *, smb=False):
    if not isinstance(value, str) or any(ord(c) < 32 for c in value):
        raise ValueError("フォルダーのパスを指定してください")
    path = value.strip()
    unc = None
    if match := re.fullmatch(r"([a-zA-Z]):[\\/](.*)", path):
        path = f"/mnt/{match[1].lower()}/" + match[2].replace("\\", "/")
    elif path.startswith("\\\\"):
        parts = path.strip("\\").split("\\")
        if len(parts) < 2 or not all(parts):
            raise ValueError("UNCのサーバー名と共有名を指定してください")
        unc = "//" + "/".join(parts[:2]).casefold()
        # 既存のNook構成と同じ、WSLにマウント済みの共有名へ対応付ける。
        path = "/mnt/" + "/".join(parts[1:])
    folder = Path(path)
    if not folder.is_absolute() or not folder.is_dir():
        raise ValueError("接続済みのフォルダーが見つかりません")
    folder = folder.resolve(strict=True)
    if smb or unc:
        mounted = subprocess.run(["findmnt", "--json", "--target", str(folder), "-o", "SOURCE,FSTYPE"],
                                 capture_output=True, text=True, check=False)
        if mounted.returncode:
            raise ValueError("SMBのマウント情報を確認できません")
        filesystem = json.loads(mounted.stdout)["filesystems"][0]
        source = filesystem.get("source", "").replace("\\", "/").casefold()
        if filesystem.get("fstype") not in ("cifs", "smb3") and not source.startswith("//"):
            raise ValueError("SMB共有のマウント先を指定してください")
        if unc and source.rstrip("/") != unc:
            raise ValueError("指定されたUNCと実際のSMB接続先が一致しません")
    return folder


# 関数: 設定値を検証し、認証情報を含まない永続化形式にそろえる。
def connection_settings(body):
    protocol = body.get("kind")
    label = body.get("label", "")
    if not isinstance(label, str) or any(ord(c) < 32 for c in label) or len(label) > 80:
        raise ValueError("ストレージ名が不正です")
    if protocol in ("local", "smb"):
        folder = mounted_folder(body.get("path"), smb=protocol == "smb")
        return {"kind": protocol, "label": label.strip() or folder.name or str(folder), "path": str(folder)}
    if protocol != "s3":
        raise ValueError("接続方式を選択してください")
    fields = {key: body.get(key, "") for key in ("bucket", "prefix", "region", "profile")}
    if any(not isinstance(v, str) or any(ord(c) < 32 for c in v) for v in fields.values()):
        raise ValueError("S3の接続設定が不正です")
    fields = {key: value.strip() for key, value in fields.items()}
    bucket = fields["bucket"]
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket):
        raise ValueError("S3バケット名を指定してください")
    prefix = fields["prefix"].strip("/")
    if "\\" in prefix or any(part in ("", ".", "..", ".thumb") for part in prefix.split("/") if prefix):
        raise ValueError("S3のプレフィックスが不正です")
    if fields["region"] and not re.fullmatch(r"[a-z]{2}(?:-[a-z0-9]+)+-[0-9]+", fields["region"]):
        raise ValueError("AWSリージョンが不正です")
    fields["prefix"] = prefix
    return {"kind": protocol, "label": label.strip() or bucket, **fields}


# 関数: S3接続の各プレフィックスを、独立したマウント設定に展開する。
def s3_mount_settings(item):
    if "roots" not in item:
        return [item]
    mounts = []
    for root in env_file.root_settings(item):
        prefix = root["path"]
        if prefix.startswith("/") or prefix.strip() != prefix:
            raise ValueError("S3のrootsのpathにはバケット内のプレフィックスを指定してください")
        settings = connection_settings({**item, "prefix": prefix, "label": root["label"]})
        if "id" in root:
            settings["id"] = root["id"]
        else:
            identity = json.dumps([settings[key] for key in ("profile", "region", "bucket", "prefix")])
            settings["id"] = uuid.uuid5(uuid.NAMESPACE_URL, identity).hex
        mounts.append(settings)
    return mounts


# 関数: 同じバケット内で同じ範囲や親子の範囲を二重に公開しない。
def s3_scopes_overlap(first, second):
    if first.get("bucket") != second.get("bucket"):
        return False
    a, b = first.get("prefix", ""), second.get("prefix", "")
    return not a or not b or a == b or a.startswith(b + "/") or b.startswith(a + "/")


class Connections:
    """既存ルートを先頭に残し、追加順を永続化する。"""

    def __init__(self, state, initial, config_path):
        self.state = state
        self.initial = list(initial)
        self.config_path = config_path
        self.lock = threading.RLock()
        self.processes = {}
        self.s3_clients = {}
        self.records = self._read()
        self.state.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.code = self._admin_code()
        atexit.register(self.close)

    # 関数: .envの設定行を探し、同じ設定が複数ある場合は更新を止める。
    def _env_settings(self, text, setting_key=STORAGE_KEY):
        positions = []
        lines = text.splitlines(keepends=True)
        for index, line in enumerate(lines):
            key, equal, value = line.lstrip("\ufeff \t").partition("=")
            if equal and key.strip() == setting_key:
                positions.append((index, value.strip()))
        if len(positions) > 1:
            raise ValueError(f".env に {setting_key} が複数あります")
        return lines, positions[0] if positions else (None, None)

    # 関数: JSON設定では接続先を配列として読み込む。
    def _storage_setting(self, original):
        if self.config_path.suffix.casefold() == ".json":
            config = json.loads(original.decode("utf-8-sig")) if original else {}
            if not isinstance(config, dict):
                raise ValueError("JSONの設定はオブジェクトで指定してください")
            if STORAGE_KEY in config and not isinstance(config[STORAGE_KEY], list):
                raise ValueError(f"{STORAGE_KEY} はJSONの配列で指定してください")
            return config.get(STORAGE_KEY), config
        lines, (index, value) = self._env_settings(original.decode("utf-8"))
        return (json.loads(value or "[]") if index is not None else None), (lines, index)

    # 関数: 読み込んだ接続の形式と登録IDを検証する。
    def _validate(self, data):
        if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
            raise ValueError("ストレージ設定を読み込めません")
        ids = set()
        s3_mounts = []
        for item in data:
            if item.get("kind") not in {"local", "smb", "s3"}:
                raise ValueError("ストレージの接続方式が不正です")
            if item["kind"] == "s3":
                id_records = s3_mount_settings(item)
                for mount in id_records:
                    if any(s3_scopes_overlap(mount, old) for old in s3_mounts):
                        raise ValueError("S3接続先の範囲が重複しています")
                    s3_mounts.append(mount)
            else:
                env_file.connection_paths(item)
                id_records = [] if "roots" in item and "id" not in item else [item]
            for record in id_records:
                ident = record.get("id")
                if not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{32}", ident):
                    raise ValueError("ストレージの登録IDが不正です")
                if ident in ids:
                    raise ValueError("ストレージの登録IDが重複しています")
                ids.add(ident)
        return data

    # 関数: 旧設定を初回だけ移行し、以降は共通設定から接続先を読み込む。
    def _read(self):
        original = self.config_path.read_bytes() if self.config_path.exists() else b""
        value, _ = self._storage_setting(original)
        legacy = self.state / LEGACY_SETTINGS
        if value is not None:
            data = self._validate(value)
        elif legacy.is_file():
            data = self._validate(json.loads(legacy.read_text(encoding="utf-8")))
            self._write_settings(data, original)
        else:
            return []
        if legacy.is_file():
            backup = legacy.with_name(f"{legacy.name}.migrated-{uuid.uuid4().hex[:8]}")
            legacy.rename(backup)
        return data

    # 関数: ブラウザーから取得できない管理用コードを用意する。
    def _admin_code(self):
        path = self.state / ADMIN_CODE
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return path.read_text(encoding="ascii").strip()
        token = secrets.token_urlsafe(24)
        with os.fdopen(descriptor, "w", encoding="ascii") as handle:
            handle.write(token + "\n")
        return token

    # 関数: 設定変更にはローカルで保管するコードを照合する。
    def authorized(self, code):
        return isinstance(code, str) and code.isascii() and bool(self.code) and secrets.compare_digest(code, self.code)

    # 関数: 追加先のパスを安定した順序で返す。
    def root(self, item):
        if item["kind"] == "s3":
            # マウントが外れた状態では、この子パス自体が存在しない。
            return self.state / "mounts" / item["id"] / "objects"
        return Path(item["path"])

    # 関数: ストレージ内の複数フォルダーを登録順に展開する。
    def _folders(self, item):
        if item["kind"] == "s3":
            return [(self.root(mount), mount["label"]) for mount in s3_mount_settings(item)]
        if item["kind"] == "local" and "roots" in item:
            return env_file.local_roots(item)
        share = env_file.smb_mount(item)
        if share is not None:
            return env_file.smb_roots(item, share[1])
        return [(self.root(item), item["label"])]

    # 関数: 既存のフォルダー番号を維持して全ルートを組み立てる。
    def roots(self):
        return self.initial + [path for item in self.records for path, _ in self._folders(item)]

    # 関数: 登録された各S3プレフィックスのマウント設定を返す。
    def _s3_mounts(self):
        return (mount for item in self.records if item["kind"] == "s3" for mount in s3_mount_settings(item))

    # 関数: S3の疑似ディレクトリは、更新日時で一覧を省略しない。
    def remote_roots(self):
        return tuple(self.root(mount) for mount in self._s3_mounts())

    # 関数: ネットワーク上の実体を確認せずに表示名を返す。
    def names(self):
        return [root.name or str(root) for root in self.initial] + [label for item in self.records for _, label in self._folders(item)]

    # 関数: S3上のファイルに対応するバックエンドとキーを得る。
    def remote(self, path):
        for item in self._s3_mounts():
            if path.is_relative_to(self.root(item)):
                from .s3_storage import S3Storage, connect_s3

                with self.lock:
                    if item["id"] not in self.s3_clients:
                        self.s3_clients[item["id"]] = S3Storage(connect_s3(item), item["bucket"], item["prefix"])
                    backend = self.s3_clients[item["id"]]
                return backend, path.relative_to(self.root(item)).as_posix()
        return None

    # 関数: 画面用の名前と接続状態を返す。
    def describe(self):
        with self.lock:
            values = [{"label": root.name or str(root), "kind": "configured", "root": i} for i, root in enumerate(self.initial)]
            for item in self.records:
                for path, label in self._folders(item):
                    try:
                        online = path.is_dir()
                    except OSError:
                        online = False
                    values.append({"label": label, "kind": item["kind"], "root": len(values), "online": online})
            return values

    # 関数: 再起動時に登録済みS3マウントを復元する。
    def restore(self):
        with self.lock:
            for item in self._s3_mounts():
                process = self.processes.get(item["id"])
                if process is not None and process.poll() is None:
                    continue
                try:
                    self._mount(item)
                except (OSError, ValueError):
                    LOGGER.warning("S3に再接続できません: %s", item["label"])

    # 関数: 旧形式の指定された設定行だけを置き換える。
    def _legacy_text(self, setting, original, lines, index):
        text = original.decode("utf-8")
        newline = "\r\n" if "\r\n" in text else "\n"
        if index is None:
            return text + (newline if text and not text.endswith(("\n", "\r")) else "") + setting + newline
        old = lines[index]
        ending = "\r\n" if old.endswith("\r\n") else "\n" if old.endswith("\n") else ""
        lines[index] = ("\ufeff" if old.startswith("\ufeff") else "") + setting + ending
        return "".join(lines)

    # 関数: 他の設定を保ったまま、共有設定ファイルを原子的に確定する。
    def _write_settings(self, records, original):
        _, document = self._storage_setting(original)
        if isinstance(document, dict):
            document[STORAGE_KEY] = records
            updated = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
        else:
            setting = f"{STORAGE_KEY}=" + json.dumps(records, ensure_ascii=False, separators=(",", ":"))
            updated = self._legacy_text(setting, original, *document)
        self._replace_config(updated, original)

    # 関数: CPU復号の指定値を保存し、空欄では自動設定に戻す。
    def save_video_decode_threads(self, threads):
        limit = env_file.video_decode_limit()
        if threads is not None and (type(threads) is not int or not 1 <= threads <= limit):
            raise ValueError(f"スレッド数は1〜{limit}の整数で指定してください")
        key = env_file.VIDEO_DECODE_KEY
        with self.lock:
            original = self.config_path.read_bytes() if self.config_path.exists() else b""
            _, document = self._storage_setting(original)
            if isinstance(document, dict):
                if threads is None:
                    document.pop(key, None)
                else:
                    document[key] = threads
                updated = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
            else:
                lines, (index, _) = self._env_settings(original.decode("utf-8"), key)
                updated = self._legacy_text(f"{key}={threads or ''}", original, lines, index)
            self._replace_config(updated, original)
            return env_file.video_decode_settings(self.config_path)

    # 関数: 書き込み中に別の変更があれば上書きしない。
    def _replace_config(self, updated, original):
        descriptor, path = tempfile.mkstemp(prefix=".nook-config-", dir=self.config_path.parent)
        try:
            with os.fdopen(descriptor, "wb") as output:
                output.write(updated.encode("utf-8"))
                output.flush()
                os.fsync(output.fileno())
            if self.config_path.exists():
                os.chmod(path, stat.S_IMODE(self.config_path.stat().st_mode))
            current = self.config_path.read_bytes() if self.config_path.exists() else b""
            if current != original:
                raise ValueError("設定ファイルが書き込み中に変更されました")
            os.replace(path, self.config_path)
        finally:
            Path(path).unlink(missing_ok=True)

    # 関数: 動作中に接続設定が手動変更された場合、追加で上書きしない。
    def _save(self, records):
        current = self.config_path.read_bytes() if self.config_path.exists() else b""
        value, _ = self._storage_setting(current)
        if self._validate([] if value is None else value) != self.records:
            raise ValueError("ストレージ設定が変更されています。Nookを再起動してください")
        self._write_settings(records, current)

    # 関数: 接続が利用できると確認した後で一覧に追加する。
    def add(self, body):
        item = connection_settings(body)
        with self.lock:
            if item["kind"] == "s3":
                if any(s3_scopes_overlap(item, old) for old in self._s3_mounts()):
                    raise ValueError("既存のS3接続先と範囲が重複しています")
            else:
                folder = Path(item["path"])
                for path in self.roots():
                    known = path.resolve()
                    if folder.is_relative_to(known) or known.is_relative_to(folder):
                        raise ValueError("既存のフォルダーと範囲が重複しています（登録済み）")
            if item["kind"] == "s3":
                record = {key: item[key] for key in ("kind", "bucket", "profile", "region")}
                record["roots"] = [{"path": item["prefix"], "label": item["label"]}]
                item = s3_mount_settings(record)[0]
                self._mount(item)
            elif item["kind"] == "local":
                record = {"kind": "local", "roots": [{"path": item["path"], "label": item["label"]}]}
            else:
                item["id"] = uuid.uuid4().hex
                record = item
            try:
                self._save([*self.records, record])
            except BaseException:
                if item["kind"] == "s3":
                    self._stop(item["id"])
                raise
            self.records.append(record)
            return len(self.roots()) - 1

    # 関数: AWS SDKを利用するS3マウントを専用プロセスで開始する。
    def _mount(self, item):
        root = self.root(item)
        mount = root.parent
        mount.mkdir(mode=0o700, parents=True, exist_ok=True)
        cache = self.state / "cache" / item["id"]
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        report = cache / "mount.log"
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1]), "PYTHONDONTWRITEBYTECODE": "1"}
        with report.open("ab") as log:
            process = subprocess.Popen(
                [sys.executable, "-B", "-m", "file_manager.s3_mount", str(mount), str(cache)],
                stdin=subprocess.PIPE, stdout=log, stderr=log, env=env,
            )
        self.processes[item["id"]] = process
        try:
            with process.stdin as stream:
                stream.write(json.dumps({**item, "label": root.name, "owner": os.getpid()}).encode())
            deadline = time.monotonic() + 30
            while process.poll() is None and time.monotonic() < deadline:
                if os.path.ismount(mount) and root.is_dir():
                    return
                time.sleep(0.1)
        except OSError:
            self._stop(item["id"])
            raise
        self._stop(item["id"])
        raise OSError("S3に接続できません。AWSプロファイル、バケット、FUSEの状態を確認してください")

    # 関数: このサービスが立ち上げた接続だけを終了する。
    def _stop(self, ident):
        process = self.processes.pop(ident, None)
        if process is None or process.poll() is not None:
            return
        mount = self.state / "mounts" / ident
        if os.path.ismount(mount):
            subprocess.run(["fusermount3", "-u", str(mount)], capture_output=True, check=False)
            try:
                process.wait(2)
                return
            except subprocess.TimeoutExpired:
                pass
        process.terminate()
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    # 関数: サーバーの終了に合わせて管理している接続を閉じる。
    def close(self):
        for ident in tuple(self.processes):
            self._stop(ident)
