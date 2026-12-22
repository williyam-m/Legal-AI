"""Bounded PDF renderer. The API passes original bytes over stdin, never file names to open."""
from __future__ import annotations

import io
import json
import sys

MAX_PAGES = 100
MAX_OUTPUT = 48 * 1024 * 1024


def render(job, stream):
    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw, ImageFont
    from pypdf import PdfReader, PdfWriter
    from pypdf.annotations import Link

    export = job["export"]
    writer = PdfWriter()
    content = []
    sections = []
    size = 0

    def add(image):
        nonlocal size
        buf = io.BytesIO()
        image.save(buf, "PDF", resolution=180, quality=93)
        size += buf.tell()
        if size > MAX_OUTPUT:
            raise ValueError("Output too large")
        writer.add_page(PdfReader(buf).pages[0])

    def label(draw, xy, text, px, color="#183544", anchor="la"):
        draw.text(xy, text, fill=color, font=ImageFont.load_default(size=px), anchor=anchor)

    if export:
        cover = Image.new("RGB", (1488, 2106), "white")
        draw = ImageDraw.Draw(cover)
        label(draw, (90, 86), "HEARING RECORD    /    WORKING COPY", 26, "#136451")
        label(draw, (90, 155), "Paper book", 76)
        label(draw, (90, 272), "Exhibits     /     Select a row to open the source pages", 33)
        label(draw, (90, 2000), "Rendered copies. Check the original for signatures, metadata and annotations.", 26)
        label(draw, (1390, 2000), "1", 26, anchor="ra")

    for index, entry in enumerate(job["files"], 1):
        raw = stream.read(entry["size"])
        if len(raw) != entry["size"]:
            raise ValueError("Incomplete input")
        first = len(content) + 2
        pdf = pdfium.PdfDocument(raw)
        try:
            if not len(pdf) or len(pdf) + len(content) > MAX_PAGES:
                raise ValueError("Too many pages")
            for i in range(len(pdf)):
                page = pdf[i]
                try:
                    if export:
                        w, h = page.get_size()
                        if min(w, h) <= 0:
                            raise ValueError("Invalid page geometry")
                        scale = min(3, 2200 / max(w, h))
                        bitmap = page.render(scale=scale, draw_annots=True)
                        try:
                            original = bitmap.to_pil().convert("RGB")
                        finally:
                            bitmap.close()
                        canvas = Image.new("RGB", (max(original.width, 540), original.height + 65), "white")
                        canvas.paste(original, ((canvas.width-original.width)//2, 0))
                        caption = ImageDraw.Draw(canvas)
                        label(caption, (18, original.height+18), f"Exhibit {index}    /    Original {i+1}", 25)
                        label(caption, (canvas.width-18, original.height+18), f"Book {len(content)+2}", 25, anchor="ra")
                        add(canvas)
                        content.append(None)
                    else:
                        text_page = page.get_textpage()
                        try:
                            content.append(" ".join(text_page.get_text_range(count=min(60000, text_page.count_chars())).split()))
                        finally:
                            text_page.close()
                finally:
                    page.close()
        finally:
            pdf.close()
        last = len(content) + 1
        sections.append({**entry, "first": first, "last": last})
        if export:
            top = 390 + (index-1)*78
            draw.line((90, top-15, 1398, top-15), fill="#D1D8DA", width=2)
            label(draw, (90, top), f"{index:02}", 31, "#136451")
            name = entry["name"]
            if not name.isascii():
                name = f"Exhibit {index} (see full name in bookmarks)"
            while draw.textlength(name, font=ImageFont.load_default(size=31)) > 930:
                name = name[:-5] + "..."
            label(draw, (178, top), name, 31)
            label(draw, (1390, top), f"{first} - {last}" if first != last else str(first), 31, anchor="ra")

    if not export:
        return json.dumps({"sections": sections, "pages": content}).encode()

    buf = io.BytesIO()
    cover.save(buf, "PDF", resolution=180, quality=95)
    writer.insert_page(PdfReader(buf).pages[0], 0)
    page = writer.pages[0]
    ratio = float(page.mediabox.width) / cover.width
    writer.add_outline_item("Index", 0)
    for i, entry in enumerate(sections):
        target = entry["first"] - 1
        writer.add_outline_item(f"{i+1}. {entry['name']}", target)
        y = cover.height - 390 - i*78
        writer.add_annotation(0, Link(rect=(80*ratio, (y-58)*ratio, 1400*ratio, (y+12)*ratio),
                                      target_page_index=target))
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


if __name__ == "__main__":
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (900 * 1024**2, 900 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (40, 42))
    request = json.loads(sys.stdin.buffer.readline(65536))
    sys.stdout.buffer.write(render(request, sys.stdin.buffer))
