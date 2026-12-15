"""ZIP・RAR内の対応ファイルを検査し、一時ディレクトリへ取り出す。"""

import os
import re
import stat
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Iterator
from zipfile import BadZipFile, ZipFile

# 定数: 書庫として扱う拡張子。
ARCHIVE_SUFFIXES = {".zip", ".rar"}
# 定数: 書庫内で登録・検索できるファイル形式。
MEMBER_TYPES = {
    ".pdf": "pdf",
    ".txt": "text",
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".mp4": "video",
    ".mov": "video",
    ".mkv": "video",
    ".avi": "video",
    ".webm": "video",
}
# 定数: 書庫のエントリ数、単一ファイル、全体の展開サイズ上限。
MAX_ARCHIVE_ENTRIES = 1000
MAX_MEMBER_BYTES = 512 * 1024 * 1024
MAX_ARCHIVE_BYTES = 1024 * 1024 * 1024
# 定数: 分割RARの2巻目以降を含む名前（part2.rar など）。
SPLIT_RAR_PATTERN = re.compile(r"\.part0*\d+\.rar$", re.IGNORECASE)
# 定数: bsdtarの一覧（-tv）から種類とサイズを取り出す書式。
BSDTAR_LIST_PATTERN = re.compile(r"^(\S)\S*\s+\d+\s+\S+\s+\S+\s+(\d+)\s")
# 定数: bsdtarで書庫内の名前を扱うための環境変数。
BSDTAR_ENV = {**os.environ, "LC_ALL": "C.UTF-8", "LANG": "C.UTF-8"}


@dataclass(frozen=True)
class ArchiveMember:
    """書庫内のパスと、一時ファイルの種別・保存先を保持する。"""

    name: str
    kind: str
    path: Path


def is_archive(path: Path) -> bool:
    """拡張子から書庫（ZIP・RAR）かどうかを返す。"""
    return path.suffix.casefold() in ARCHIVE_SUFFIXES


def _member_name(name: str) -> str:
    """書庫内の相対パスを検査し、区切り文字を正規化する。"""
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    if (
        not normalized
        or "\x00" in normalized
        or path.is_absolute()
        or ".." in path.parts
        or any(":" in part for part in path.parts)
        or not path.name
    ):
        raise ValueError(f"書庫内のパスが不正です: {name!r}")
    return path.as_posix()


@contextmanager
def extract_archive(
    path: Path, temporary_root: Path, member_name: str | None = None
) -> Iterator[list[ArchiveMember]]:
    """検査済みの対応ファイルを取り出し、利用後に一時ファイルを削除する。"""
    if member_name is not None:
        member_name = _member_name(member_name)
    with tempfile.TemporaryDirectory(prefix="rag-archive-", dir=temporary_root) as directory:
        if path.suffix.casefold() == ".rar":
            members = _extract_rar_members(path, Path(directory), member_name)
        else:
            try:
                members = _extract_members(path, Path(directory), member_name)
            except (BadZipFile, NotImplementedError, RuntimeError) as error:
                raise ValueError(f"ZIPを展開できません: {error}") from error
        yield members


def _extract_members(
    path: Path, directory: Path, member_name: str | None
) -> list[ArchiveMember]:
    """ZIP全体を検査してから、対象のファイルだけを一時保存する。"""
    with ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_ARCHIVE_ENTRIES:
            raise ValueError("ZIP内のエントリ数が上限1000件を超えています")
        total_size = 0
        selected = []
        names = set()
        for info in infos:
            if info.is_dir() and PurePosixPath(info.orig_filename.replace("\\", "/")) == PurePosixPath("."):
                continue
            name = _member_name(info.orig_filename)
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError(f"ZIP内のシンボリックリンクは扱えません: {name}")
            if info.is_dir():
                continue
            total_size += info.file_size
            if info.file_size > MAX_MEMBER_BYTES or total_size > MAX_ARCHIVE_BYTES:
                raise ValueError("ZIPの展開サイズが上限（単体512MiB・合計1GiB）を超えています")
            if info.flag_bits & 1:
                raise ValueError(f"暗号化されたZIPは扱えません: {name}")
            kind = MEMBER_TYPES.get(PurePosixPath(name).suffix.casefold())
            if kind is None:
                continue
            if name in names:
                raise ValueError(f"ZIP内のファイルパスが重複しています: {name}")
            names.add(name)
            if member_name is None or name == member_name:
                selected.append((info, name, kind))
        if not selected:
            raise ValueError("ZIP内に対象のTXT・画像・動画・PDFがありません")

        members = []
        for index, (info, name, kind) in enumerate(selected):
            # 定数: 内部パスを直接使わない、一時ファイルの保存先。
            target = directory / f"{index:06d}{PurePosixPath(name).suffix}"
            with archive.open(info) as source, target.open("wb") as output:
                # ZIPの申告サイズを超えた展開も制限する。
                remaining = info.file_size
                while block := source.read(min(64 * 1024, remaining + 1)):
                    remaining -= len(block)
                    if remaining < 0:
                        raise ValueError(f"ZIP内の展開サイズが不正です: {name}")
                    output.write(block)
            members.append(ArchiveMember(name=name, kind=kind, path=target))
        return members


def _run_bsdtar(arguments: list[str]) -> subprocess.CompletedProcess:
    """bsdtarを実行し、失敗時は理由付きのValueErrorにする。"""
    try:
        completed = subprocess.run(
            ["bsdtar", *arguments], capture_output=True, env=BSDTAR_ENV, check=False
        )
    except FileNotFoundError as error:
        raise ValueError("RARの展開に必要なbsdtar（libarchive-tools）がありません") from error
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip() or "展開に失敗しました"
        raise ValueError(f"RARを展開できません: {detail}")
    return completed


def _extract_rar_members(
    path: Path, directory: Path, member_name: str | None
) -> list[ArchiveMember]:
    """RARの一覧で件数・サイズを検査してから展開し、対象のファイルだけを返す。"""
    if SPLIT_RAR_PATTERN.search(path.name):
        raise ValueError(f"分割RARは扱えません: {path.name}")
    listing = _run_bsdtar(["-tvf", str(path)]).stdout.decode("utf-8", "replace").splitlines()
    if len(listing) > MAX_ARCHIVE_ENTRIES:
        raise ValueError("RAR内のエントリ数が上限1000件を超えています")
    total_size = 0
    for line in listing:
        match = BSDTAR_LIST_PATTERN.match(line)
        if match is None:
            raise ValueError(f"RARの一覧を読み取れません: {line[:80]}")
        entry_type, size = match.group(1), int(match.group(2))
        if entry_type == "l":
            raise ValueError("RAR内のシンボリックリンクは扱えません")
        total_size += size
        if size > MAX_MEMBER_BYTES or total_size > MAX_ARCHIVE_BYTES:
            raise ValueError("RARの展開サイズが上限（単体512MiB・合計1GiB）を超えています")

    extract_root = directory / "extracted"
    extract_root.mkdir()
    # bsdtarは既定で絶対パス・親ディレクトリ参照・リンク経由の書き込みを拒否する。
    _run_bsdtar(["-xf", str(path), "-C", str(extract_root)])

    candidates = []
    total_size = 0
    for current, directory_names, file_names in os.walk(extract_root):
        directory_names.sort()
        for file_name in sorted(file_names):
            extracted = Path(current) / file_name
            if extracted.is_symlink():
                raise ValueError(f"RAR内のシンボリックリンクは扱えません: {file_name}")
            name = _member_name(extracted.relative_to(extract_root).as_posix())
            size = extracted.stat().st_size
            total_size += size
            # 一覧の申告サイズを超えた展開も制限する。
            if size > MAX_MEMBER_BYTES or total_size > MAX_ARCHIVE_BYTES:
                raise ValueError("RARの展開サイズが上限（単体512MiB・合計1GiB）を超えています")
            kind = MEMBER_TYPES.get(PurePosixPath(name).suffix.casefold())
            if kind is None:
                continue
            if member_name is None or name == member_name:
                candidates.append((extracted, name, kind))
    if not candidates:
        raise ValueError("RAR内に対象のTXT・画像・動画・PDFがありません")

    members = []
    for index, (extracted, name, kind) in enumerate(candidates):
        # 定数: 内部パスを直接使わない、一時ファイルの保存先。
        target = directory / f"{index:06d}{PurePosixPath(name).suffix}"
        extracted.replace(target)
        members.append(ArchiveMember(name=name, kind=kind, path=target))
    return members
