"""Excel export of the visible rows of a saved review, in the order selected."""
from collections import Counter
from io import BytesIO

import xlsxwriter

from app.core.errors import bad_request


def workbook(result: dict, selection: list[int] | None = None) -> bytes:
    rows, cols = result["rows"], result["columns"]
    if selection is not None:
        if (not selection or len(selection) != len(set(selection))
                or any(i < 0 or i >= len(rows) for i in selection)):
            raise bad_request("Refresh the table and choose valid rows.")
        rows = [rows[i] for i in selection]
    output = BytesIO()
    # Send even formula-like text and URLs as literal strings. Keep client data off temporary storage.
    with xlsxwriter.Workbook(output, {"in_memory": True, "strings_to_formulas": False,
                                     "strings_to_urls": False}) as book:
        header = book.add_format({"font_color": "#FFFFFF", "bg_color": "#183547", "bold": True,
                                  "text_wrap": True, "valign": "vcenter"})
        body = book.add_format({"text_wrap": True, "valign": "top"})
        attention = book.add_format({"text_wrap": True, "valign": "top", "bg_color": "#FFF1D3"})

        def table(name, headings, widths, count):
            sheet = book.add_worksheet(name)
            sheet.freeze_panes(1, 1)
            sheet.set_row(0, 36)
            sheet.write_row(0, 0, headings, header)
            sheet.autofilter(0, 0, count, len(headings) - 1)
            for i, width in enumerate(widths):
                sheet.set_column(i, i, width, body)
            return sheet

        answers = table("Answers", ["Document", *cols], [36, *([34] * len(cols))], len(rows))
        evidence = table("Sources", ["Document", "Column", "Answer", "Quote status", "Reference", "Source text"],
                         [36, 26, 38, 24, 20, 70], len(rows) * len(cols))
        stats = table("Coverage", ["Column", "Documents", "Matched quote", "Unmatched quote", "Missing answer",
                                   "Extraction failed"], [38, 18, 18, 18, 18, 18], len(cols))
        for i, row in enumerate(rows, 1):
            answers.write_string(i, 0, row["document"])
            for j, col in enumerate(cols, 1):
                cell = row["cells"].get(col) or {}
                status = cell.get("status", "not_found")
                style = body if status == "verified" else attention
                answers.write_string(i, j, cell.get("value") or "", style)
                evidence.write_row((i-1)*len(cols)+j, 0, [
                    row["document"], col, cell.get("value") or "", status, cell.get("ref") or "",
                    cell.get("quote") or "",
                ], style)
        for j, col in enumerate(cols, 1):
            counts = Counter((r["cells"].get(col) or {}).get("status", "not_found") for r in rows)
            stats.write_row(j, 0, [col, len(rows), counts["verified"], counts["unverified"],
                                   counts["not_found"], counts["unavailable"]])
        stats.write_string(len(cols)+2, 0, "Amber cells need source review.")
        stats.write_string(len(cols)+3, 0, "Check legal meaning in the original.")
    return output.getvalue()
