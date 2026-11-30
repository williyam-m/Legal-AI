"""File type checks and text extraction: PDF text layer, OCR for scans/photos, Word and text files."""
from __future__ import annotations

import io
import logging
from dataclasses import dataclass

import filetype

from app.core.config import settings

log = logging.getLogger(__name__)

MAX_OCR_PAGES = 15
MIN_CHARS_PER_PAGE = 80
MAX_TEXT_CHARS = 400_000

# accepted type -> (mime, extension)
ACCEPTED: dict[str, tuple[str, str]] = {
    "pdf": ("application/pdf", ".pdf"),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
    "jpg": ("image/jpeg", ".jpg"),
    "png": ("image/png", ".png"),
    "webp": ("image/webp", ".webp"),
    "tif": ("image/tiff", ".tif"),
    "txt": ("text/plain", ".txt"),
}
IMAGE_KINDS = {"jpg", "png", "webp", "tif"}


class Unreadable(Exception):
    """The file is damaged, protected or not a supported type (message is user-facing)."""


@dataclass(slots=True)
class Extracted:
    text: str
    pages: int | None
    ocr_used: bool


def detect(data: bytes, filename: str) -> tuple[str, str, str]:
    """Return (kind, mime, extension) by inspecting the content (never trusting the name alone)."""
    name = (filename or "").lower()
    guess = filetype.guess(data[:8192])
    if guess is not None:
        ext = guess.extension
        mapping = {"pdf": "pdf", "docx": "docx", "jpg": "jpg", "png": "png", "webp": "webp", "tif": "tif"}
        if ext in mapping:
            kind = mapping[ext]
            return kind, *ACCEPTED[kind]
        if ext == "zip" and name.endswith(".docx"):
            return "docx", *ACCEPTED["docx"]
        raise Unreadable("This file type isn't supported. Upload a PDF, Word document, photo or text file.")
    if data[:4] == b"PK\x03\x04" and name.endswith(".docx"):
        return "docx", *ACCEPTED["docx"]
    if name.endswith(".txt") or not name.rsplit(".", 1)[-1:] or "." not in name:
        try:
            data[:65536].decode("utf-8")
        except UnicodeDecodeError:
            raise Unreadable("This file type isn't supported. Upload a PDF, Word document, photo or text file.") from None
        return "txt", *ACCEPTED["txt"]
    raise Unreadable("This file type isn't supported. Upload a PDF, Word document, photo or text file.")


def _ocr(img) -> str:
    import pytesseract
    from PIL import ImageOps

    img = ImageOps.exif_transpose(img).convert("L")
    longest = max(img.size)
    if longest < 1600:
        scale = 1600 / max(longest, 1)
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    return pytesseract.image_to_string(img, lang=settings.ocr_languages, config="--oem 1 --psm 3", timeout=120)


def _pdf(data: bytes) -> Extracted:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                if not reader.decrypt(""):
                    raise Unreadable("This PDF is password-protected. Please upload an unlocked copy.")
            except Unreadable:
                raise
            except Exception:
                raise Unreadable("This PDF is password-protected. Please upload an unlocked copy.") from None
        pages = len(reader.pages)
        texts = []
        for page in reader.pages:
            try:
                texts.append((page.extract_text() or "").strip())
            except Exception:
                texts.append("")
    except Unreadable:
        raise
    except (PdfReadError, ValueError, OSError) as exc:
        raise Unreadable("This PDF looks damaged and couldn't be opened.") from exc
    text = "\n\n".join(t for t in texts if t)
    if len(text) >= MIN_CHARS_PER_PAGE * max(pages, 1) * 0.5:
        return Extracted(text, pages, False)
    # Scanned PDF: render pages and read them with OCR.
    import pypdfium2 as pdfium

    out = []
    pdf = pdfium.PdfDocument(data)
    try:
        for i in range(min(len(pdf), MAX_OCR_PAGES)):
            page = pdf[i]
            try:
                out.append(_ocr(page.render(scale=2.5).to_pil()).strip())
            finally:
                page.close()
    finally:
        pdf.close()
    ocr_text = "\n\n".join(t for t in out if t)
    return Extracted(ocr_text if len(ocr_text) > len(text) else text, pages, True)


def _image(data: bytes) -> Extracted:
    from PIL import Image, ImageSequence, UnidentifiedImageError

    try:
        img = Image.open(io.BytesIO(data))
        frames = [f.copy() for _, f in zip(range(10), ImageSequence.Iterator(img))]
    except (UnidentifiedImageError, OSError) as exc:
        raise Unreadable("This image couldn't be opened.") from exc
    text = "\n\n".join(t.strip() for t in (_ocr(f) for f in frames) if t.strip())
    return Extracted(text, len(frames), True)


def _docx(data: bytes) -> Extracted:
    from docx import Document as Docx

    try:
        doc = Docx(io.BytesIO(data))
    except Exception as exc:
        raise Unreadable("This Word document couldn't be opened.") from exc
    parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(dict.fromkeys(cells)))
    return Extracted("\n".join(parts), None, False)


def extract(data: bytes, kind: str) -> Extracted:
    """Blocking; run in a worker thread."""
    if kind == "pdf":
        result = _pdf(data)
    elif kind in IMAGE_KINDS:
        result = _image(data)
    elif kind == "docx":
        result = _docx(data)
    elif kind == "txt":
        result = Extracted(data.decode("utf-8", errors="replace"), None, False)
    else:
        raise Unreadable("This file type isn't supported.")
    result.text = result.text.replace("\x00", "")[:MAX_TEXT_CHARS]
    return result


def kind_from_mime(mime: str) -> str:
    for kind, (m, _) in ACCEPTED.items():
        if m == mime:
            return kind
    return "txt"
