"""Review of case evidence. All findings are candidates for lawyer confirmation."""
from __future__ import annotations

import asyncio
import json
import re
import sys
import uuid
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import load_only

from app.core import storage
from app.core.deps import DB, LawyerUser
from app.core.errors import bad_request, not_found
from app.core.ratelimit import hit
from app.modules.documents.analysis import DATE_NUM_RE, DATE_TXT_RE, _to_date
from app.modules.documents.models import Document
from app.modules.studio import service

router = APIRouter(prefix="/cases/{case_id}", tags=["evidence"])
_render_slot = asyncio.Semaphore(1)
_ACTION = re.compile(r"\b(?:by|before|on or before|no later than|not later than|deadline|due|file by|last date|expires?)\b", re.I)
_ISO = re.compile(r"\b(?:19|20)\d\d-\d\d-\d\d\b")
_NEGATED = re.compile(r"\b(?:not|never|no)\b", re.I)
_QUANTITY = re.compile(r"\b\d+(?:[.,/-]\d+)*\b")
_PAGE = re.compile(r"\b(?:pg|page|p)\.?\s*[:#-]?\s*(\d{1,5})\b", re.I)
_QUOTE = re.compile(r'["“]([^"”\n]{4,900})["”]')


class Selection(BaseModel):
    documents: list[uuid.UUID] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_order(self):
        if len(set(self.documents)) != len(self.documents):
            raise ValueError("Select each file once.")
        return self


class PaperBook(Selection):
    notes: str = Field(default="", max_length=16000)


async def files_for(db, principal, case_id, selection, *, pdf=False):
    await service.get_case(db, principal, case_id)
    fields = [Document.id, Document.title, Document.original_name, Document.size_bytes, Document.mime_type]
    fields += [Document.stored_path] if pdf else [Document.text_content]
    rows = await db.scalars(select(Document).options(load_only(*fields)).where(
        Document.tenant_id == principal.tenant_id, Document.case_id == case_id,
        Document.id.in_(selection.documents), Document.status == "ready",
    ))
    found = {d.id: d for d in rows}
    if len(found) != len(selection.documents):
        raise not_found("Ready case file")
    result = [found[i] for i in selection.documents]
    if pdf and (any(d.mime_type != "application/pdf" for d in result)
                or sum(d.size_bytes for d in result) > 40 * 1024**2):
        raise bad_request("Select up to 40 MB of PDF files.")
    return result


def findings(records):
    deadlines, conflicts, skipped = [], [], []
    statements = {}
    for identifier, name, text in records:
        if not text or not text.strip():
            skipped.append(name)
            continue
        for line in re.split(r"[\n]+|(?<=[.!?])\s+", text[:120_000]):
            line = " ".join(line.split())
            if not 8 <= len(line) <= 900:
                continue
            source = {"id": identifier, "name": name, "quote": line}
            if len(deadlines) < 50:
                for action in _ACTION.finditer(line):
                    fragment = line[action.end():action.end()+65]
                    candidates = [m for rx in (DATE_NUM_RE, DATE_TXT_RE, _ISO) if (m := rx.search(fragment))]
                    if candidates and (day := _to_date(min(candidates, key=lambda m: m.start())[0])):
                        deadlines.append({**source, "date": day.isoformat()})
                        break
            if len(conflicts) >= 30 or not (_QUANTITY.search(line) or len(line.split()) >= 5):
                continue
            skeleton = _QUANTITY.sub("#", _NEGATED.sub("", line.casefold()))
            skeleton = " ".join(re.findall(r"[\w#]+", skeleton))
            if len(skeleton.replace("#", "").strip()) < 12:
                continue
            values = (_QUANTITY.findall(line), bool(_NEGATED.search(line)))
            if skeleton in statements:
                previous, other = statements[skeleton]
                if previous["id"] != identifier and values != other:
                    conflicts.append({"first": previous, "second": source,
                                      "reason": "Different figures or dates" if values[0] != other[0] else "Possible negation"})
            else:
                statements[skeleton] = source, values
    return {"deadlines": deadlines, "conflicts": conflicts, "skipped": skipped}


def verify_pages(book, notes):
    pages = book.pop("pages")
    checks = []
    for line in notes.splitlines():
        line = line.strip()
        if not line:
            continue
        refs, quotes = _PAGE.findall(line), _QUOTE.findall(line)
        row = {"line": line, "result": "Use one page number and one double-quoted passage per line"}
        if len(refs) == 1:
            n = int(refs[0])
            if not 2 <= n <= len(pages)+1:
                row["result"] = "Index page or outside the record"
            else:
                section = next(s for s in book["sections"] if s["first"] <= n <= s["last"])
                text = pages[n-2]
                row.update(file_id=section["id"], original=n-section["first"]+1, name=section["name"])
                if len(quotes) == 1:
                    phrase = " ".join(quotes[0].split())
                    pos = text.find(phrase) if len(phrase) >= 4 else -1
                    row["result"] = ("Exact wording on page" if pos >= 0 else "Wording not found" if text
                                     else "No text layer · inspect the scan")
                    row["excerpt"] = text[max(0, pos-80):max(0, pos)+len(phrase)+120]
                    if pos < 0 and len(phrase) >= 4:
                        row["alternatives"] = [i for i, p in enumerate(pages, 2) if phrase in p][:5]
        checks.append(row)
        if len(checks) > 50:
            raise bad_request("Check up to 50 references per pass.")
    return {**book, "checks": checks, "page_count": len(pages)+1}


async def render_book(records, export):
    async with _render_slot:
        files = [{"id": str(d.id), "name": d.title or d.original_name, "size": d.size_bytes} for d in records]
        payload = bytearray(json.dumps({"export": export, "files": files}).encode() + b"\n")
        for d in records:
            try:
                data = await asyncio.to_thread(storage.read_bytes, d.stored_path)
            except OSError:
                raise bad_request("A selected original is unavailable.") from None
            if len(data) != d.size_bytes:
                raise bad_request("File size changed. Refresh the case and retry.")
            payload.extend(data)
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-I", str(Path(__file__).with_name("paperbook.py")),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, env={},
        )
        try:
            result, _ = await asyncio.wait_for(proc.communicate(bytes(payload)), timeout=48)
        except TimeoutError:
            raise bad_request("Rendering took too long. Try a smaller selection.") from None
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        if proc.returncode or not result:
            raise bad_request("Cannot assemble these PDFs. Use readable files with up to 100 pages in total.")
        return result


@router.post("/paper-book")
async def paper_book(case_id: uuid.UUID, body: PaperBook, principal: LawyerUser, db: DB, download: bool = False):
    await hit(f"paper-book:{principal.id}", 12, 300)
    docs = await files_for(db, principal, case_id, body, pdf=True)
    data = await render_book(docs, download)
    if download:
        return Response(data, media_type="application/pdf", headers={
            "Content-Disposition": 'attachment; filename="paper-book.pdf"', "Cache-Control": "private, no-store",
        })
    return verify_pages(json.loads(data), body.notes)


@router.post("/evidence")
async def review_evidence(case_id: uuid.UUID, body: Selection, principal: LawyerUser, db: DB):
    await hit(f"evidence:{principal.id}", 30, 300)
    docs = await files_for(db, principal, case_id, body)
    return await asyncio.to_thread(findings, [(d.id, d.title or d.original_name, d.text_content) for d in docs])
