import io
import json
import uuid
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

from app.core.errors import AppError
from app.modules.studio import authorities, evidence


def pdf(text):
    writer = PdfWriter()
    page = writer.add_blank_page(360, 500)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")][NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
    data = DecodedStreamObject()
    data.set_data(f"BT /F1 14 Tf 30 300 Td ({text}) Tj ET".encode())
    page[NameObject("/Contents")] = writer._add_object(data)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_paper_book_and_page_references(monkeypatch):
    originals = {"one": pdf("Original one"), "two": pdf("Original two")}
    monkeypatch.setattr(evidence.storage, "read_bytes", lambda p: originals[p])
    docs = [SimpleNamespace(id=uuid.uuid4(), original_name=p + ".pdf", title="", size_bytes=len(originals[p]),
                            stored_path=p) for p in ("two", "one")]
    book = json.loads(await evidence.render_book(docs, False))
    result = evidence.verify_pages(book, 'P. 2 “Original two”\nPage 3 "Original two"\nPage 99 “Outside”')
    assert result["sections"][0]["first"] == 2
    assert result["checks"][0]["result"] == "Exact wording on page"
    assert result["checks"][1]["alternatives"] == [2]
    assert "outside" in result["checks"][2]["result"]
    rendered = PdfReader(io.BytesIO(await evidence.render_book(docs, True)))
    assert len(rendered.pages) == 3
    assert len(rendered.pages[0].annotations) == 2
    assert rendered.get_destination_page_number(rendered.outline[2]) == 2
    assert str(rendered.outline[1].title).endswith("two.pdf")
    originals["one"] = b"x" * docs[1].size_bytes
    with pytest.raises(AppError):
        await evidence.render_book(docs, False)


def test_book_safeguards():
    identifier = uuid.uuid4()
    with pytest.raises(ValidationError):
        evidence.PaperBook(documents=[identifier, identifier])
    result = evidence.verify_pages({"pages": [""], "sections": [
        {"id": "1", "name": "Exhibit A", "first": 2, "last": 2}]}, 'page 2 "missing text"')
    assert "No text layer" in result["checks"][0]["result"]


def test_deadlines_and_differences():
    result = evidence.findings([
        ("a", "Letter", "Please reply by 13 January 2030.\nThe deposit was 25000.\nWe received the original receipt."),
        ("b", "Record", "Email dated 13.01.2030.\nThe deposit was 20000.\nWe never received the original receipt."),
        ("c", "Empty", ""), ("d", "Note", "Deadline 32/03/2029."),
    ])
    assert [item["date"] for item in result["deadlines"]] == ["2030-01-13"]
    assert [p["reason"] for p in result["conflicts"]] == ["Different figures or dates", "Possible negation"]
    assert result["skipped"] == ["Empty"]


def test_citation_boundaries():
    assert authorities.key("கா 12") != authorities.key("கி 12")
    assert authorities.key("धारा 12") != authorities.key("धर 12")
    refs = authorities.references('[[Section 45 Test Act]] “The exact text”\n(2025) 5 SCC 100, AIR 1984 SC 222 "two sources"')
    assert refs[0]["citation"] == "Section 45 Test Act"
    assert len(refs) == 3 and refs[1]["ambiguous"] and not refs[1]["quote"]
    assert authorities.key(" (2024) 2 SCC 35") != authorities.key("(2024) 23 SCC 5")
    assert authorities.key("(2024) 2 SCC 35") == authorities.key("2024   2 scc 35")
    with pytest.raises(AppError):
        authorities.references("AIR 1984 SC 222\n" * 101)


@pytest.mark.asyncio
async def test_propositions_require_verbatim_support(monkeypatch):
    claim = "Appeal was dismissed for delay."
    text = "First page. " * 400 + claim
    parts = authorities.ranked_passages(text, claim)
    assert claim in parts[0]["text"] and len(parts) == 3
    replies = [{"verdict": "supports", "quote": claim},
               {"verdict": "supports", "quote": "Wrong quote outside the source."},
               {"verdict": "wrong", "quote": claim}, None]

    async def model(*args, **kwargs):
        return replies.pop(0)

    monkeypatch.setattr(authorities.llm, "complete_json", model)
    assert await authorities.assess(claim, parts) == {"verdict": "supports", "quote": claim, "offset": text.index(claim)}
    for outcome in ("unclear", "unclear", "unavailable"):
        assert await authorities.assess(claim, parts) == {"verdict": outcome}
