"""Text-only consistency checks for numbered agreements and related instruments."""
import re

from app.core.errors import bad_request
from app.modules.studio import textops

# Match numbered headings, excluding dates, amounts and section references in running prose.
_NUMBER = r"\d{1,3}(?:\.\d{1,3}){0,4}"
_HEADING = re.compile(r"^\s{0,10}(?:#{1,4}\s+)?(?:clause\s+)?(" + _NUMBER + r")(?:[.)]\s+|\s+|$)", re.I)
_REFERENCE = re.compile(r"\b(?:sub[- ]?)?clause\s+(" + _NUMBER + r")(?!\w|\.\d)", re.I)
_TERM = re.compile(r'["“]([A-Z][\w &/’\'-]{1,70})["”]')
_DEFINES = re.compile(r"\s*(?:shall\s+mean|means|includes|refers\s+to|is\s+defined\s+as)\b", re.I)
_ALIAS = re.compile(r"\(\s*(?:the\s+)?$", re.I)
_NOTICE = ("Check the full agreements before accepting any finding. This review uses extracted line numbers, "
           "numeric clause headings and double-quoted English defined terms. Other numbering, schedules, "
           "scans, external references and nonstandard definitions can require manual checks.")


def inspect(sources: list[dict], limit: int = 120_000):
    findings, documents, previous = [], [], {}
    limited = False
    for index, src in enumerate(sources, 1):
        text = src["text"][:limit]
        lines = text.splitlines()
        name = f"{index}. {src['name']}"
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text + name):
            raise bad_request("Remove control characters from the selected text.")
        headings, definitions, references, terms = {}, {}, [], {}
        folded = " ".join(text.casefold().split())

        def point(n, start):
            return {"name": name, "line": n, "excerpt": lines[n-1][max(0, start-80):start+320].strip()}

        def add(kind, label, here, related=None):
            nonlocal limited
            if len(findings) < 120:
                findings.append({"kind": kind, "label": label, "source": here, "other": related})
            else:
                limited = True

        for n, line in enumerate(lines, 1):
            heading = _HEADING.match(line)
            if heading and "clause" in heading[0].lower() and re.match(
                    r"(?:of|is|was|shall|does|will|applies|governs|requires|provides|above|below)\b",
                    line[heading.end():], re.I):
                heading = None
            if heading:
                number = heading[1]
                if number in headings:
                    add("Repeated clause number", number, point(n, 0), headings[number])
                headings[number] = point(n, 0)
            for match in _REFERENCE.finditer(line):
                if heading and match.start() < heading.end():
                    continue
                if len(references) >= 1000:
                    raise bad_request("Use up to 1,000 clause references in each document.")
                references.append((match[1], point(n, match.start())))
            for match in _TERM.finditer(line):
                term = " ".join(match[1].split())
                if not term:
                    continue
                key = term.casefold()
                if len(terms) + len(definitions) >= 500:
                    raise bad_request("Use up to 500 quoted terms per document.")
                site = point(n, match.start())
                rest = line[match.end():]
                intro = _DEFINES.match(rest)
                alias = _ALIAS.search(line[max(0, match.start()-16):match.start()]) and rest.lstrip().startswith(")")
                if not intro and not alias:
                    terms.setdefault(key, (term, site))
                    continue
                if key in definitions:
                    add("Repeated definition", term, site, definitions[key][1])
                definitions[key] = (term, site)
                if intro:
                    meaning = " ".join(rest[intro.end():].split()).strip(" .;").casefold()
                    if not meaning:
                        add("Check definition on next line", term, site)
                    elif key in previous and previous[key][0] != index and previous[key][1] != meaning:
                        add("Different definition wording", term, site, previous[key][2])
                    elif key not in previous:
                        previous[key] = (index, meaning, site)
        for number, site in references:
            if number not in headings:
                add("Clause not located", number, site)
        for key, (term, site) in terms.items():
            if key not in definitions:
                add("Quoted term without a matching definition", term, site)
        for key, (term, site) in definitions.items():
            if len(key) > 1 and folded.count(key) == 1:
                add("Possibly unused definition", term, site)
        documents.append({"name": name, "headings": len(headings), "terms": len(definitions),
                          "references": len(references), "at_limit": len(text) >= limit})
    return {"documents": documents, "findings": findings, "limited": limited, "notice": _NOTICE}


def export(report):
    sections = [("Scope", [report["notice"]])]
    for doc in report["documents"]:
        sections.append((doc["name"], [
            f"{doc['headings']} clause numbers · {doc['terms']} definitions · {doc['references']} references",
            *(["Scanned the first 120,000 characters."] if doc["at_limit"] else []),
        ]))
    if report["limited"]:
        sections.append(("Partial results", ["Showing the first 120 findings."]))
    for item in report["findings"]:
        sections.append((f"{item['kind']} · {item['label']}", [
            f"{row['name']} · Line {row['line']}\n{row['excerpt']}"
            for row in [item["source"], item["other"]] if row]))
    return textops.build_report_docx("Agreement consistency review", sections)
