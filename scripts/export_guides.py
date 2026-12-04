"""Export the built-in "Know your rights" guides to static JSON for the early-access (Vercel) build.

The early-access site has no backend, so it ships the same guides the API seeds into the database.
Re-run after editing backend/app/modules/knowledge/content.py or the helplines:

    python3 scripts/export_guides.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

# Plain data modules (no third-party imports), loaded without importing the app package.
from app.modules.india.catalog import HELPLINES  # noqa: E402
from app.modules.knowledge.content import ARTICLES, CATEGORIES  # noqa: E402

OUT = ROOT / "frontend" / "src" / "data" / "guides.json"


def main() -> None:
    articles = []
    for a in ARTICLES:
        body = a["body"].strip()
        articles.append({
            "slug": a["slug"], "title": a["title"], "category": a["category"],
            "category_label": CATEGORIES.get(a["category"], a["category"]), "summary": a["summary"],
            "tags": a["tags"], "reading_minutes": max(2, round(len(body.split()) / 200)), "body": body,
        })
    # Same order as the API: category key, then title.
    articles.sort(key=lambda a: (a["category"], a["title"]))
    data = {"categories": [{"key": k, "label": v} for k, v in CATEGORIES.items()], "articles": articles, "helplines": HELPLINES}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {len(articles)} guides to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
