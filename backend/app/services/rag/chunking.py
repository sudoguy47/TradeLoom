"""Variable / Semantic Chunking & Contextual Metadata Injection.

Implements:
1. Semantic Chunking: Splitting by legal Article & Section rather than naive character counts.
2. Contextual RAG: Prefixing each chunk with hierarchical statutory metadata.
"""
import hashlib
from dataclasses import dataclass, field
from typing import Optional

from .corpus import ISBP821_CORPUS, UCP600_CORPUS


@dataclass
class RegulatoryChunk:
    chunk_id: str
    regulation: str
    article: str
    title: str
    category: str
    content: str
    contextual_header: str
    full_chunk_text: str
    metadata: dict = field(default_factory=dict)
    source_id: str = ""
    source_title: str = ""
    source_type: str = "licensed_reference"
    edition_version: str = "2007"
    publication_date: str = ""
    effective_date: str = ""
    jurisdiction: str = "ICC Global"
    page_reference: str = ""
    source_reference: str = ""
    content_hash: str = ""
    organization_id: Optional[str] = None


def chunk_regulatory_corpus(custom_corpus: Optional[list[dict]] = None) -> list[RegulatoryChunk]:
    """Semantic chunking pass over ICC trade finance regulatory texts.

    Preserves whole statutory articles and injects contextual metadata
    headers to ensure complete semantic grounding during retrieval.
    """
    corpus_items = custom_corpus if custom_corpus is not None else (UCP600_CORPUS + ISBP821_CORPUS)
    chunks = []

    for idx, item in enumerate(corpus_items):
        reg = item["regulation"]
        art = item["article"]
        title = item["title"]
        cat = item["category"]
        raw_text = item["text"]

        # If an article has multiple distinct sub-articles (e.g. Article 14(a)-(f)),
        # split semantically by sub-article paragraph breaks if text exceeds 800 chars
        sub_sections = [raw_text]
        if len(raw_text) > 800 and "\n" in raw_text:
            parts = [p.strip() for p in raw_text.split("\n") if p.strip()]
            if len(parts) > 1:
                sub_sections = parts

        for s_idx, sub_text in enumerate(sub_sections):
            chunk_id = f"{reg.replace(' ', '_')}_{art.replace(' ', '_')}_{idx}_{s_idx}"
            edition = str(item.get("edition_version") or ("2023" if "821" in reg else "2007"))
            source_id = str(item.get("source_id") or f"{reg.lower().replace(' ', '-')}-{edition}")
            source_title = str(item.get("source_title") or ("ICC ISBP 821" if "821" in reg else "ICC UCP 600"))
            source_type = str(item.get("source_type") or ("isbp821" if "821" in reg else "ucp600"))
            content_hash = hashlib.sha256(f"{source_id}:{art}:{sub_text}".encode("utf-8")).hexdigest()[:32]
            contextual_header = f"[Regulation: {reg} | Edition: {edition} | Article: {art} | Topic: {title} | Category: {cat}]"
            full_text = f"{contextual_header}\n{sub_text}"

            chunk = RegulatoryChunk(
                chunk_id=chunk_id,
                regulation=reg,
                article=art,
                title=title,
                category=cat,
                content=sub_text,
                contextual_header=contextual_header,
                full_chunk_text=full_text,
                source_id=source_id,
                source_title=source_title,
                source_type=source_type,
                edition_version=edition,
                publication_date=str(item.get("publication_date") or ("2023-07-01" if "821" in reg else "2007-07-01")),
                effective_date=str(item.get("effective_date") or ("2023-07-01" if "821" in reg else "2007-07-01")),
                jurisdiction=str(item.get("jurisdiction") or "ICC Global"),
                page_reference=str(item.get("page_reference") or ""),
                source_reference=str(item.get("source_reference") or f"{source_title} ({edition})"),
                content_hash=content_hash,
                organization_id=item.get("organization_id"),
                metadata={
                    "regulation": reg,
                    "article": art,
                    "title": title,
                    "category": cat,
                    "edition_version": edition,
                    "source_id": source_id,
                    "source_type": source_type,
                    "jurisdiction": str(item.get("jurisdiction") or "ICC Global"),
                    "content_hash": content_hash,
                    "chunk_index": idx,
                    "sub_index": s_idx,
                }
            )
            chunks.append(chunk)

    return chunks
