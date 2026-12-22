"""Amazon S3のファイル操作。オブジェクトの版を確認してから書き換える。"""

import errno
import math
import mimetypes
import os
import shutil
from contextlib import closing

# 定数: 小さいファイルは一度に送信し、大きいファイルは分割する。
PART_SIZE = 32 * 1024**2
COPY_LIMIT = 5 * 1024**3
OBJECT_HEADERS = ("ContentType", "CacheControl", "ContentDisposition", "ContentEncoding", "ContentLanguage", "Metadata")


# 関数: サーバー側のAWS設定から、認証情報を保存せず接続する。
def connect_s3(settings):
    import boto3
    from botocore.config import Config

    session = boto3.Session(profile_name=settings.get("profile") or None, region_name=settings.get("region") or None)
    return session.client("s3", config=Config(connect_timeout=5, read_timeout=30, retries={"max_attempts": 2}))


# 関数: S3の応答をファイル操作で扱えるエラーへ変換する。
def _os_error(error):
    status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0)
    code = str(error.response.get("Error", {}).get("Code", ""))
    if status == 404 or code in {"404", "NoSuchKey", "NotFound"}:
        return FileNotFoundError(errno.ENOENT, "S3オブジェクトが見つかりません")
    if status in {401, 403}:
        return PermissionError(errno.EACCES, "S3へのアクセスが拒否されました")
    if status in {409, 412}:
        return OSError(errno.ESTALE, "S3オブジェクトが操作中に変更されました")
    return OSError(errno.EIO, f"S3操作に失敗しました ({code or status or 'unknown'})")


class S3Storage:
    """バケットの指定範囲だけを扱う。"""

    def __init__(self, client, bucket, prefix=""):
        self.client = client
        self.bucket = bucket
        self.prefix = prefix + "/" if prefix else ""

    # 関数: 接続範囲の外に出ないオブジェクトキーを組み立てる。
    def key(self, name=""):
        if name and (name.startswith("/") or any(not self._valid_component(p) for p in name.rstrip("/").split("/"))):
            raise ValueError("使えないS3パスです")
        return self.prefix + name

    # 関数: S3独自のキーがローカルの特殊パスに解釈されるのを防ぐ。
    @staticmethod
    def _valid_component(name):
        return name not in {"", ".", ".."} and "/" not in name and "\\" not in name and not any(ord(c) < 32 for c in name)

    # 関数: プロバイダー固有の例外をファイル操作へ渡さない。
    def _call(self, operation, **kwargs):
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            return getattr(self.client, operation)(Bucket=self.bucket, **kwargs)
        except ClientError as error:
            raise _os_error(error) from error
        except BotoCoreError as error:
            raise OSError(errno.EIO, "S3との通信に失敗しました") from error

    # 関数: バケット内の一覧を最後のページまで取得する。
    def pages(self, name="", *, delimiter=None):
        options = {"Prefix": self.key(name)}
        if delimiter:
            options["Delimiter"] = delimiter
        while True:
            page = self._call("list_objects_v2", **options)
            yield page
            if not page.get("IsTruncated"):
                break
            token = page.get("NextContinuationToken")
            if not token or token == options.get("ContinuationToken"):
                raise OSError(errno.EIO, "S3の一覧を最後まで取得できませんでした")
            options["ContinuationToken"] = token

    # 関数: 認証と一覧権限を確認する。
    def check(self):
        self._call("list_objects_v2", Prefix=self.prefix, MaxKeys=1)

    # 関数: 指定名の直下にあるディレクトリとオブジェクトを列挙する。
    def children(self, name):
        prefix = self.key(f"{name}/" if name else "")
        children = {}
        for page in self.pages(f"{name}/" if name else "", delimiter="/"):
            for obj in page.get("Contents", ()):
                item = obj["Key"][len(prefix):]
                if item:
                    if not self._valid_component(item):
                        raise OSError(errno.EINVAL, "フォルダー内にNookで扱えないS3キーがあります")
                    if item in children and children[item] is None:
                        raise OSError(errno.EIO, "同名のS3ファイルとフォルダーがあります")
                    children[item] = obj
            for item in page.get("CommonPrefixes", ()):
                folder = item["Prefix"][len(prefix):-1]
                if not self._valid_component(folder):
                    raise OSError(errno.EINVAL, "フォルダー内にNookで扱えないS3キーがあります")
                if folder in children and children[folder] is not None:
                    raise OSError(errno.EIO, "同名のS3ファイルとフォルダーがあります")
                children[folder] = None
        return children

    # 関数: オブジェクトが存在する場合だけ、その属性を返す。
    def head(self, name):
        try:
            return self._call("head_object", Key=self.key(name))
        except FileNotFoundError:
            return None

    # 関数: ディレクトリに対応する接頭辞が存在するか確認する。
    def is_directory(self, name):
        return not name or bool(self._call("list_objects_v2", Prefix=self.key(name + "/"), MaxKeys=1).get("Contents"))

    # 関数: 指定した版から、必要な範囲のデータを読む。
    def read(self, name, etag, start, count):
        if not count:
            return b""
        with closing(self._call("get_object", Key=self.key(name), IfMatch=etag, Range=f"bytes={start}-{start + count - 1}")["Body"]) as data:
            return data.read()

    # 関数: 既存ファイルを編集用のローカル一時ファイルへ読み出す。
    def download(self, name, etag, destination):
        with closing(self._call("get_object", Key=self.key(name), IfMatch=etag)["Body"]) as data:
            shutil.copyfileobj(data, destination, 1024**2)

    # 関数: ディレクトリの存在をS3に記録する。
    def mkdir(self, name):
        self._call("put_object", Key=self.key(name + "/"), Body=b"", IfNoneMatch="*")

    # 関数: 指定した版だけを取り除く。
    def delete(self, name, etag):
        self._call("delete_object", Key=self.key(name), IfMatch=etag)

    # 関数: ローカル一時ファイルを送信し、既存オブジェクトの版を保護する。
    def upload(self, name, stream, etag=None, headers=None):
        stream.seek(0)
        size = os.fstat(stream.fileno()).st_size
        options = headers or {"ContentType": mimetypes.guess_type(name)[0] or "application/octet-stream"}
        condition = {"IfMatch": etag} if etag else {"IfNoneMatch": "*"}
        if size < PART_SIZE:
            response = self._call("put_object", Key=self.key(name), Body=stream, ContentLength=size, **condition, **options)
        else:
            part_size = max(PART_SIZE, math.ceil(size / 10_000))

            def upload_part(upload_id, i, start, count):
                """ファイルの一部分をアップロードする。"""
                stream.seek(start)
                return self._call("upload_part", Key=self.key(name), UploadId=upload_id, PartNumber=i, Body=stream.read(count))["ETag"]

            response = self._multipart(name, size, part_size, options, condition, upload_part)
        current = self.head(name)
        if current is None or current["ContentLength"] != size or current["ETag"] != response["ETag"]:
            raise OSError(errno.EIO, "S3の書き込みを確認できませんでした")
        return current

    # 関数: 部分送信が失敗した場合は未完成のアップロードを破棄する。
    def _multipart(self, name, size, part_size, headers, condition, action):
        key = self.key(name)
        ident = self._call("create_multipart_upload", Key=key, **headers)["UploadId"]
        try:
            parts = [
                {"PartNumber": i, "ETag": action(ident, i, start, min(part_size, size - start))}
                for i, start in enumerate(range(0, size, part_size), 1)
            ]
            return self._call("complete_multipart_upload", Key=key, UploadId=ident, MultipartUpload={"Parts": parts}, **condition)
        except BaseException:
            try:
                self._call("abort_multipart_upload", Key=key, UploadId=ident)
            except OSError:
                pass
            raise

    # 関数: 同じバケット内で版を確認しながらコピーし、コピー先を検証する。
    def copy(self, source, target, info, target_etag=None):
        size = info["ContentLength"]
        source_id = {"Bucket": self.bucket, "Key": self.key(source)}
        query = {"CopySource": source_id, "CopySourceIfMatch": info["ETag"]}
        condition = {"IfMatch": target_etag} if target_etag else {"IfNoneMatch": "*"}
        if size <= COPY_LIMIT:
            result = self._call("copy_object", Key=self.key(target), **query, **condition)["CopyObjectResult"]
        else:
            headers = {name: info[name] for name in OBJECT_HEADERS if name in info}
            part_size = max(PART_SIZE, math.ceil(size / 10_000))

            def copy_part(upload_id, i, start, length):
                """S3上でオブジェクトの一部を複製する。"""
                data = self._call("upload_part_copy", Key=self.key(target), UploadId=upload_id, PartNumber=i,
                                  CopySourceRange=f"bytes={start}-{start + length - 1}", **query)
                return data["CopyPartResult"]["ETag"]

            result = self._multipart(target, size, part_size, headers, condition, copy_part)
        current = self.head(target)
        if current is None or current["ContentLength"] != size or current["ETag"] != result["ETag"]:
            raise OSError(errno.EIO, "S3のコピーを確認できませんでした")

    # 関数: ディレクトリを全件複製してから、元の版を順に削除する。
    def rename_directory(self, source, target):
        prefix = self.key(source + "/")
        objects = [obj for page in self.pages(source + "/") for obj in page.get("Contents", ())]
        if not objects:
            raise FileNotFoundError(errno.ENOENT, source)
        items = [(obj["Key"][len(self.prefix):], target + "/" + obj["Key"][len(prefix):], obj) for obj in objects]
        for old, new, obj in items:
            info = self.head(old) if obj["Size"] > COPY_LIMIT else {"ContentLength": obj["Size"], "ETag": obj["ETag"]}
            if not info or info["ETag"] != obj["ETag"]:
                raise OSError(errno.ESTALE, "S3オブジェクトが操作中に変更されました")
            self.copy(old, new, info)
        for old, _new, obj in reversed(items):
            self.delete(old, obj["ETag"])

    # 関数: 共有をまたぐ移動の前に、削除可能な版を記録する。
    def snapshot(self, name, directory):
        if not directory:
            obj = self.head(name)
            if obj is None:
                raise FileNotFoundError(errno.ENOENT, name)
            return {name: obj["ETag"]}
        objects = self._directory_objects(name)
        if not objects:
            raise FileNotFoundError(errno.ENOENT, name)
        return {key: obj["ETag"] for key, obj in objects.items()}

    # 関数: フォルダーのマーカーと配下のオブジェクトを列挙する。
    def _directory_objects(self, name):
        objects = {obj["Key"][len(self.prefix):]: obj
                   for page in self.pages(name + "/") for obj in page.get("Contents", ())}
        if any(".thumb" in key.split("/") for key in objects):
            raise OSError(errno.EINVAL, "フォルダーにNookの作業名と重なるS3オブジェクトがあります")
        return objects

    # 関数: 再マウント後も同じ接続先かを判定する。
    def trash_scope(self):
        return [self.client.meta.endpoint_url, self.bucket, self.prefix]

    # 関数: マウントの属性に依存せず、現在のオブジェクトの版を取得する。
    def trash_versions(self, name):
        obj = self.head(name)
        if obj is not None:
            return {name: [obj["ETag"], obj["ContentLength"], obj["LastModified"].isoformat()]}
        return {key: [item["ETag"], item["Size"], item["LastModified"].isoformat()]
                for key, item in self._directory_objects(name).items()}

    # 関数: 記録済みの版だけを消し、再試行では既に消えたキーを許容する。
    def remove_trash_versions(self, name, versions):
        current = self.trash_versions(name)
        if any(versions.get(key) != version for key, version in current.items()):
            raise OSError(errno.ESTALE, "操作後に項目が変更されました")
        for key in sorted(current, reverse=True):
            self.delete(key, current[key][0])
        if self.trash_versions(name):
            raise OSError(errno.ESTALE, "操作後に項目が変更されました")

    # 関数: 転送中の変更がない場合に限り、記録した版を削除する。
    def remove_snapshot(self, name, directory, versions):
        if self.snapshot(name, directory) != versions:
            raise OSError(errno.ESTALE, "転送中に移動元のS3オブジェクトが変更されました")
        for key in sorted(versions, reverse=True):
            self.delete(key, versions[key])
