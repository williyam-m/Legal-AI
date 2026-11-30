"""Split long text into retrieval-sized chunks."""
from __future__ import annotations

import re

from langchain_text_splitters import RecursiveCharacterTextSplitter

_splitter = RecursiveCharacterTextSplitter(
    chunk_size=900,
    chunk_overlap=120,
    separators=["\n\n", "\n", ". ", "। ", "; ", ", ", " ", ""],
)


def chunk_text(text: str) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text or "").strip()
    if not text:
        return []
    if len(text) <= 900:
        return [text]
    return [c.strip() for c in _splitter.split_text(text) if c.strip()]


def split_markdown_sections(body: str) -> list[tuple[str, str]]:
    """Split markdown on level-2 headings -> [(heading, content)]; long sections are chunked."""
    sections: list[tuple[str, str]] = []
    heading = ""
    buf: list[str] = []
    for line in (body or "").splitlines():
        if line.startswith("## "):
            if "".join(buf).strip():
                sections.append((heading, "\n".join(buf).strip()))
            heading, buf = line[3:].strip(), []
        else:
            buf.append(line)
    if "".join(buf).strip():
        sections.append((heading, "\n".join(buf).strip()))
    out: list[tuple[str, str]] = []
    for head, content in sections:
        for piece in chunk_text(content):
            out.append((head, piece))
    return out
