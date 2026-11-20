"""MCP regulatory resources for UCP 600 and ISBP 821."""
import json
import re
from typing import Any, Dict, List

from ...services.rag.corpus import ISBP821_CORPUS, UCP600_CORPUS


def _clean_key(s: str) -> str:
    """Strip spaces, hyphens, and underscores for tolerant matching."""
    return re.sub(r"[\s\-_]+", "", s).lower()


def get_ucp600_all_text() -> str:
    """Return all UCP 600 articles in structured JSON format."""
    return json.dumps(
        {
            "regulation": "ICC Uniform Customs and Practice for Documentary Credits (UCP 600)",
            "revision": "2007 Revision, ICC Publication no. 600",
            "articles_count": len(UCP600_CORPUS),
            "articles": UCP600_CORPUS,
        },
        indent=2,
    )


def get_ucp600_article_text(article: str) -> str:
    """Return specific UCP 600 article by number or title."""
    target = _clean_key(article)
    for art in UCP600_CORPUS:
        if target in _clean_key(art["article"]) or target in _clean_key(art["title"]):
            return json.dumps(art, indent=2)

    return json.dumps(
        {"error": f"UCP 600 article '{article}' not found.", "available_articles": [a["article"] for a in UCP600_CORPUS]},
        indent=2,
    )


def get_isbp821_all_text() -> str:
    """Return all ISBP 821 paragraphs in structured JSON format."""
    return json.dumps(
        {
            "regulation": "International Standard Banking Practice (ISBP 821)",
            "revision": "2023 Revision, ICC Publication no. 821",
            "paragraphs_count": len(ISBP821_CORPUS),
            "paragraphs": ISBP821_CORPUS,
        },
        indent=2,
    )


def get_isbp821_paragraph_text(paragraph: str) -> str:
    """Return specific ISBP 821 paragraph."""
    target = _clean_key(paragraph)
    for p in ISBP821_CORPUS:
        if target in _clean_key(p["article"]) or target in _clean_key(p["title"]):
            return json.dumps(p, indent=2)

    return json.dumps(
        {"error": f"ISBP 821 paragraph '{paragraph}' not found.", "available_paragraphs": [p["article"] for p in ISBP821_CORPUS]},
        indent=2,
    )
