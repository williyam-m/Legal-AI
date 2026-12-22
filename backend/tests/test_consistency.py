import pytest

from app.core.errors import AppError
from app.modules.studio import consistency


def example(text):
    return {"name": "Test exhibit", "text": text}


def test_defined_terms_references_and_document_sources():
    data = consistency.inspect([
        example('1. "Start Date" means 1 January.\n2. Fees\n2.1 See Clause 2 and Clause 4.2.\n'
                '3. The “Payment Notice” follows the Start Date.\n4. "Risk" means delay.\n4. More text.'),
        example('1. “Start Date” means 4 January.\n2. See clause 1 with the Start Date.'),
    ])
    issues = {r["kind"]: r for r in data["findings"]}
    assert data["documents"][0]["terms"] == 2 and data["documents"][0]["references"] == 2
    assert issues["Repeated clause number"]["other"]["line"] == 5
    assert issues["Clause not located"]["label"] == "4.2"
    assert issues["Quoted term without a matching definition"]["label"] == "Payment Notice"
    assert issues["Possibly unused definition"]["label"] == "Risk"
    difference = issues["Different definition wording"]
    assert difference["source"]["name"].startswith("2.") and difference["other"]["line"] == 1
    assert consistency.export(data).startswith(b"PK")


def test_quoted_aliases_and_numbered_subclauses():
    data = consistency.inspect([example('1.1. XYZ Ltd (the "Buyer")\n2. The Buyer relies on clause 1.1.')])
    assert not data["findings"]
    data = consistency.inspect([example('1. "Amount" means 100.\n2. "Amount" means 150.')])
    assert data["findings"][0]["kind"] == "Repeated definition"


def test_review_bounds():
    data = consistency.inspect([example("See Clause 7.2.\n" * 200)])
    assert data["limited"] and len(data["findings"]) == 120
    with pytest.raises(AppError):
        consistency.inspect([example("See clause 8 " * 1001)])


def test_reference_at_start_of_sentence():
    report = consistency.inspect([example("Clause 9 applies to later shipments.\nClause 3. Duration")])
    assert report["documents"][0]["headings"] == 1
    assert report["findings"][0]["label"] == "9"
