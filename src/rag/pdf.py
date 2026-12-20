"""PDFをページごとの画像に変換し、画像主体の資料を検索対象にする。"""

import tempfile
import threading
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

# 定数: ページ画像の最大辺と、PDFiumを同時に呼び出さないためのロック。
PDF_MAX_IMAGE_SIDE = 1600
PDF_RENDER_LOCK = threading.RLock()


@dataclass(frozen=True)
class PdfPage:
    """検索用のページ画像と、元PDF上のページ位置を保持する。"""

    path: Path
    number: int
    page_count: int


def _render_pages(document, directory: Path) -> Iterator[PdfPage]:
    """ページを一枚ずつ画像化し、利用済みの画像を削除する。"""
    with PDF_RENDER_LOCK:
        page_count = len(document)
    if page_count == 0:
        raise ValueError("PDFにページがありません")
    for index in range(page_count):
        target = directory / f"page_{index + 1:06d}.jpg"
        target.write_bytes(pdf_page_jpeg(document, index, PDF_MAX_IMAGE_SIDE, max_scale=2.0))
        try:
            yield PdfPage(path=target, number=index + 1, page_count=page_count)
        finally:
            target.unlink(missing_ok=True)


def pdf_page_jpeg(document, index: int, max_side: int, *, max_scale: float = 4.0) -> bytes:
    """指定したPDFページ1枚をJPEGにする。"""
    from io import BytesIO

    with PDF_RENDER_LOCK, closing(document[index]) as page:
        width, height = page.get_size()
        if width <= 0 or height <= 0:
            raise ValueError(f"PDFのページサイズが不正です: {index + 1}")
        scale = min(max_scale, max_side / max(width, height))
        with closing(page.render(scale=scale, limit_image_cache=True)) as bitmap:
            with bitmap.to_pil() as image, image.convert("RGB") as rgb, BytesIO() as buffer:
                rgb.save(buffer, format="JPEG", quality=90)
                return buffer.getvalue()


@contextmanager
def open_pdf(path: Path):
    """PDFiumの呼び出しを直列化してPDFを開く。"""
    import pypdfium2 as pdfium

    try:
        with PDF_RENDER_LOCK:
            document = pdfium.PdfDocument(str(path))
        try:
            yield document
        finally:
            with PDF_RENDER_LOCK:
                document.close()
    except pdfium.PdfiumError as error:
        raise ValueError(f"PDFを読み込めません（破損・暗号化など）: {error}") from error


@contextmanager
def render_pdf_pages(path: Path, temporary_root: Path) -> Iterator[Iterator[PdfPage]]:
    """PDFのページ画像を順に提供し、終了時にPDFと一時領域を解放する。"""
    with open_pdf(path) as document, tempfile.TemporaryDirectory(prefix="rag-pdf-", dir=temporary_root) as directory:
        with closing(_render_pages(document, Path(directory))) as pages:
            yield pages
