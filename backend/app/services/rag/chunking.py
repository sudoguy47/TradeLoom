"""Variable / Semantic Chunking & Contextual Metadata Injection.

Implements:
1. Semantic Chunking: Splitting by legal Article & Section rather than naive character counts.
2. Contextual RAG: Prefixing each chunk with hierarchical statutory metadata.
"""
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
            contextual_header = f"[Regulation: {reg} | Article: {art} | Topic: {title} | Category: {cat}]"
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
                metadata={
                    "regulation": reg,
                    "article": art,
                    "title": title,
                    "category": cat,
                    "chunk_index": idx,
                    "sub_index": s_idx,
                }
            )
            chunks.append(chunk)

    return chunks
