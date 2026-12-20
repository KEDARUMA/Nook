"""EPUBの目次順に本文を読み出す。"""

from contextlib import closing
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from posixpath import dirname, join, normpath
from struct import unpack_from
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZipFile

# 定数: EPUB標準のフォント難読化方式と、読み込むメタデータ・本文の上限。
FONT_OBFUSCATION = {"http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC"}
MAX_MEMBER_SIZE = 16 * 1024 * 1024
# 定数: MOBIのEXTHに記録された表紙画像・縮小画像の識別子。
MOBI_COVER_FIELDS = (201, 202)


def _read_member(archive: ZipFile, name: str) -> bytes:
    """EPUB内の1要素を読み出す。"""
    info = archive.getinfo(name)
    if info.file_size > MAX_MEMBER_SIZE:
        raise ValueError("EPUB内の本文またはメタデータが大きすぎます")
    return archive.read(info)


def check_epub_protection(archive: ZipFile) -> None:
    """本文などが暗号化されたEPUBを検出する。"""
    try:
        protection = _read_member(archive, "META-INF/encryption.xml")
    except KeyError:
        return
    root = ET.fromstring(protection)
    for encrypted in root.findall(".//{*}EncryptedData"):
        method = encrypted.find("{*}EncryptionMethod")
        if method is None or method.get("Algorithm") not in FONT_OBFUSCATION:
            raise ValueError("DRM付きのEPUBは開けません")


def _epub_package(archive: ZipFile) -> tuple[str, ET.Element]:
    """書籍情報を読み出す。"""
    container = ET.fromstring(_read_member(archive, "META-INF/container.xml"))
    package = container.find(".//{*}rootfile")
    if package is None or not package.get("full-path"):
        raise ValueError("EPUBの書籍情報がありません")
    path = package.attrib["full-path"]
    return path, ET.fromstring(_read_member(archive, path))


def _epub_member_path(package_path: str, href: str) -> str | None:
    """EPUB内の相対参照を解決する。"""
    parsed = urlsplit(href)
    if not parsed.scheme and not parsed.netloc:
        return normpath(join(dirname(package_path), unquote(parsed.path)))
    return None


class _ChapterText(HTMLParser):
    """章の本文から検索用テキストを抽出する。"""

    def __init__(self, *, skip_ruby: bool = False):
        super().__init__()
        self.parts: list[str] = []
        self._hidden = 0
        self._ignored_tags = {"head", "script", "style"}
        if skip_ruby:
            self._ignored_tags.update({"rt", "rp"})

    def handle_starttag(self, tag, attrs):
        """本文以外を読み飛ばし、段落や改行の境界を残す。"""
        if tag in self._ignored_tags:
            self._hidden += 1
        elif not self._hidden and tag in {"p", "div", "h1", "h2", "h3", "li", "br", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        """読み飛ばしを終了する。"""
        if tag in self._ignored_tags and self._hidden:
            self._hidden -= 1

    def handle_data(self, data):
        """本文の文字列を保持する。"""
        if not self._hidden:
            self.parts.append(data)


def _epub_sections(archive: ZipFile, package_path: str, book: ET.Element, *, skip_ruby: bool = False):
    """読む順番に章番号・内部パス・本文を返す。"""
    entries = {item.get("id"): item for item in book.findall("./{*}manifest/{*}item")}
    spine = (entries.get(ref.get("idref")) for ref in book.findall("./{*}spine/{*}itemref"))
    for chapter, item in enumerate(item for item in spine if item is not None):
        if item.get("media-type") not in {"application/xhtml+xml", "text/html"}:
            continue
        name = _epub_member_path(package_path, item.attrib["href"])
        if name is None:
            continue
        parser = _ChapterText(skip_ruby=skip_ruby)
        raw = _read_member(archive, name)
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        parser.feed(raw.decode(encoding, errors="replace"))
        parser.close()
        yield chapter, name, "".join(parser.parts).strip()


def epub_chapters(path: Path):
    """読む順番（spine）と同じ位置番号で、EPUB本文の章を順に返す。"""
    with ZipFile(path) as archive:
        check_epub_protection(archive)
        package_path, book = _epub_package(archive)
        for chapter, _, text in _epub_sections(archive, package_path, book):
            yield chapter, text


def _epub_chapter_titles(archive: ZipFile, package: str, book: ET.Element) -> dict[str, str]:
    """EPUBの目次から、本文ファイルに対応する見出しを読む。"""
    items = book.findall("./{*}manifest/{*}item")
    navigation = next((item for item in items if "nav" in item.get("properties", "").split()), None)
    ncx = navigation is None
    if ncx:
        navigation = next((item for item in items if item.get("media-type") == "application/x-dtbncx+xml"), None)
    if navigation is None:
        return {}
    path = _epub_member_path(package, navigation.get("href", ""))
    if not path:
        return {}
    try:
        root = ET.fromstring(_read_member(archive, path))
    except (KeyError, SyntaxError, ValueError):
        return {}
    if ncx:
        links = (
            (node.findtext("./{*}navLabel/{*}text", ""), content.get("src", ""))
            for node in root.findall(".//{*}navPoint")
            if (content := node.find("./{*}content")) is not None
        )
    else:
        toc = next(
            (nav for nav in root.findall(".//{*}nav")
             if "toc" in nav.get("{http://www.idpf.org/2007/ops}type", "").split()),
            None,
        )
        if toc is None:
            return {}
        links = (("".join(link.itertext()), link.get("href", "")) for link in toc.findall(".//{*}a"))
    titles = {}
    for title, href in links:
        if href and title.strip() and (name := _epub_member_path(path, href)):
            titles.setdefault(name, " ".join(title.split()))
    return titles


@lru_cache(maxsize=16)
def epub_search_text(path: Path, version: tuple[int, int, int, int]) -> tuple[str, tuple[tuple[int, str, str], ...]]:
    """EPUBの作品名と照合用本文を返す。versionはファイルの更新に追従するキャッシュキー。"""
    with ZipFile(path) as archive:
        check_epub_protection(archive)
        package, book = _epub_package(archive)
        title = book.findtext("./{*}metadata/{*}title") or ""
        chapter_titles = _epub_chapter_titles(archive, package, book)
        chapters = tuple(
            (chapter, chapter_titles.get(name, ""), " ".join(text.split()))
            for chapter, name, text in _epub_sections(archive, package, book, skip_ruby=True)
        )
        return " ".join(title.split()), chapters


def epub_preview(path: Path) -> tuple[bytes | None, str, str]:
    """EPUBの表紙画像、または書名と本文の書き出しを返す。"""
    with ZipFile(path) as archive:
        check_epub_protection(archive)
        package, book = _epub_package(archive)
        title = book.findtext("./{*}metadata/{*}title") or path.stem
        cover_meta = book.find("./{*}metadata/{*}meta[@name='cover']")
        cover_id = cover_meta.get("content") if cover_meta is not None else None
        images = [
            item for item in book.findall("./{*}manifest/{*}item")
            if item.get("media-type") in {"image/jpeg", "image/png", "image/gif", "image/webp"}
        ]
        images.sort(key=lambda item: not (
            "cover-image" in item.get("properties", "").split() or (cover_id and item.get("id") == cover_id)
        ))
        for item in images:
            name = _epub_member_path(package, item.attrib["href"])
            if name and name in archive.namelist():
                return _read_member(archive, name), title, ""
    with closing(epub_chapters(path)) as chapters:
        preview = next((text[:220] for _, text in chapters if text), "")
    return None, title, preview


def mobi_preview(path: Path) -> tuple[bytes | None, str, str]:
    """DRMなしのMOBI・AZW3から表紙の画像レコードと書名を読む。"""
    with path.open("rb") as stream:
        header = stream.read(78)
        if len(header) != 78 or header[60:68] != b"BOOKMOBI":
            raise ValueError("MOBIの書籍情報がありません")
        count = unpack_from(">H", header, 76)[0]
        table = stream.read(count * 8)
        if not count or len(table) != count * 8:
            raise ValueError("MOBIのレコード一覧が不正です")
        offsets = [unpack_from(">I", table, index * 8)[0] for index in range(count)]
        offsets.append(path.stat().st_size)

        def read_record(index: int) -> bytes:
            """範囲内のレコードだけを読む。"""
            if not 0 <= index < count:
                raise ValueError("MOBIの画像レコード番号が不正です")
            start, end = offsets[index:index + 2]
            if not 0 < end - start <= MAX_MEMBER_SIZE or end > offsets[-1]:
                raise ValueError("MOBIのレコードサイズが不正です")
            stream.seek(start)
            return stream.read(end - start)

        metadata = read_record(0)
        if len(metadata) < 132 or metadata[16:20] != b"MOBI":
            raise ValueError("MOBIの書籍情報が不正です")
        if unpack_from(">H", metadata, 12)[0]:
            raise ValueError("DRM付きの電子書籍は開けません")
        title_start, title_length = unpack_from(">II", metadata, 84)
        encoding = "utf-8" if unpack_from(">I", metadata, 28)[0] == 65001 else "cp1252"
        title = metadata[title_start:title_start + title_length].decode(encoding, errors="replace").strip() or path.stem
        exth = 16 + unpack_from(">I", metadata, 20)[0]
        if metadata[exth:exth + 4] != b"EXTH" or len(metadata) < exth + 12:
            return None, title, ""
        end, entries = unpack_from(">II", metadata, exth + 4)
        end = min(len(metadata), exth + end)
        position = exth + 12
        images = {}
        for _ in range(entries):
            if position + 8 > end:
                break
            field, length = unpack_from(">II", metadata, position)
            if length < 8 or position + length > end:
                break
            if field in MOBI_COVER_FIELDS and length == 12:
                images[field] = unpack_from(">I", metadata, position + 8)[0]
            position += length
        start = unpack_from(">I", metadata, 108)[0]
        for field in MOBI_COVER_FIELDS:
            image = start + images.get(field, count)
            if 0 <= image < count:
                return read_record(image), title, ""
        return None, title, ""
