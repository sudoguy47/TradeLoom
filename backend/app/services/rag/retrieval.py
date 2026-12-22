"""Hybrid Search & Agentic Multi-Step Retrieval Service.

Implements:
1. Hybrid Search (Lexical BM25 keyword matching + Dense Vector Cosine Similarity).
2. Contextual RAG (Metadata-aware retrieval over enriched statutory chunks).
3. Agentic Multi-Step Retrieval (Multi-hop reasoning across UCP 600 and ISBP 821).
"""
import hashlib
import re
from typing import Any, Dict, List, Optional

import numpy as np
from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from ...models import RegulatoryChunkRecord
from .chunking import RegulatoryChunk, chunk_regulatory_corpus


class ComplianceRAGService:
    def __init__(self, chunks: Optional[list[RegulatoryChunk]] = None):
        self.chunks: list[RegulatoryChunk] = chunks or chunk_regulatory_corpus()
        self._build_vector_index()

    def _build_vector_index(self):
        """Construct a dense term-frequency vector representation for fast cosine similarity."""
        # Build vocabulary across all chunks
        vocab = set()
        tokenized_corpus = []
        for c in self.chunks:
            tokens = self._tokenize(c.full_chunk_text)
            tokenized_corpus.append(tokens)
            vocab.update(tokens)

        self.vocab: list[str] = sorted(vocab)
        self.word2idx: dict[str, int] = {w: i for i, w in enumerate(self.vocab)}
        dim = len(self.vocab)

        # Build TF-IDF / Normalized dense matrix
        doc_count = len(self.chunks)
        df = np.zeros(dim, dtype=np.float32)
        for tokens in tokenized_corpus:
            unique = set(tokens)
            for w in unique:
                df[self.word2idx[w]] += 1.0

        # IDF calculation with smoothing
        self.idf = np.log((1.0 + doc_count) / (1.0 + df)) + 1.0

        # Matrix: (doc_count, dim)
        self.doc_vectors = np.zeros((doc_count, dim), dtype=np.float32)
        for i, tokens in enumerate(tokenized_corpus):
            for w in tokens:
                self.doc_vectors[i, self.word2idx[w]] += 1.0
            # Apply TF-IDF
            self.doc_vectors[i] = self.doc_vectors[i] * self.idf
            norm = np.linalg.norm(self.doc_vectors[i])
            if norm > 0:
                self.doc_vectors[i] /= norm

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        return re.findall(r"\b[a-zA-Z0-9_\-\.]{2,}\b", text.lower())

    def _embed_query(self, query: str) -> np.ndarray:
        dim = len(self.vocab)
        vec = np.zeros(dim, dtype=np.float32)
        tokens = self._tokenize(query)
        for w in tokens:
            idx = self.word2idx.get(w)
            if idx is not None:
                vec[idx] += 1.0
        vec = vec * self.idf
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec /= norm
        return vec

    def lexical_search(self, query: str, top_k: int = 5, chunks: Optional[list[RegulatoryChunk]] = None) -> list[tuple[RegulatoryChunk, float]]:
        """Exact and fuzzy token-level keyword search (BM25 surrogate)."""
        pool = chunks if chunks is not None else self.chunks
        scored = []
        query_lower = query.lower()
        for chunk in pool:
            ratio = fuzz.token_set_ratio(query_lower, chunk.full_chunk_text.lower())
            scored.append((chunk, ratio / 100.0))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]

    def vector_search(self, query: str, top_k: int = 5, chunks: Optional[list[RegulatoryChunk]] = None) -> list[tuple[RegulatoryChunk, float]]:
        """Dense vector cosine similarity search."""
        pool = chunks if chunks is not None else self.chunks
        q_vec = self._embed_query(query)
        if chunks is not None:
            scored = []
            for c in pool:
                tokens = self._tokenize(c.full_chunk_text)
                c_vec = np.zeros(len(self.vocab), dtype=np.float32)
                for w in tokens:
                    idx = self.word2idx.get(w)
                    if idx is not None:
                        c_vec[idx] += 1.0
                c_vec = c_vec * self.idf
                norm = np.linalg.norm(c_vec)
                if norm > 0:
                    c_vec /= norm
                sim = float(np.dot(c_vec, q_vec)) if np.linalg.norm(q_vec) > 0 else 0.0
                scored.append((c, sim))
            scored.sort(key=lambda x: x[1], reverse=True)
            return scored[:top_k]

        if np.linalg.norm(q_vec) == 0:
            return [(c, 0.0) for c in self.chunks[:top_k]]
        # Cosine similarities
        sims = np.dot(self.doc_vectors, q_vec)
        top_indices = np.argsort(sims)[::-1][:top_k]
        return [(self.chunks[i], float(sims[i])) for i in top_indices]

    def _effective_pool(
        self,
        *,
        db: Optional[Session] = None,
        organization_id: Optional[str] = None,
        regulation: Optional[str] = None,
        edition_version: Optional[str] = None,
        source_type: Optional[str] = None,
        jurisdiction: Optional[str] = None,
    ) -> list[RegulatoryChunk]:
        pool: list[RegulatoryChunk] = list(self.chunks)
        if db is not None:
            q = db.query(RegulatoryChunkRecord)
            if organization_id:
                q = q.filter(
                    (RegulatoryChunkRecord.organization_id.is_(None))
                    | (RegulatoryChunkRecord.organization_id == organization_id)
                )
            else:
                q = q.filter(RegulatoryChunkRecord.organization_id.is_(None))
            for rec in q.all():
                pool.append(
                    RegulatoryChunk(
                        chunk_id=rec.id,
                        regulation=rec.regulation,
                        article=rec.article_or_paragraph,
                        title=rec.title,
                        category=rec.category,
                        content=rec.content,
                        contextual_header=rec.contextual_header,
                        full_chunk_text=f"{rec.contextual_header}\n{rec.content}" if rec.contextual_header else rec.content,
                        source_id=rec.source_id,
                        source_title=rec.source_title,
                        source_type=rec.source_type,
                        edition_version=rec.edition_version,
                        publication_date=rec.publication_date or "",
                        effective_date=rec.effective_date or "",
                        jurisdiction=rec.jurisdiction,
                        page_reference=rec.page_reference or "",
                        source_reference=rec.source_reference or "",
                        content_hash=rec.content_hash,
                        organization_id=rec.organization_id,
                    )
                )

        if regulation:
            pool = [c for c in pool if c.regulation.lower() == regulation.strip().lower()]
        if edition_version:
            pool = [c for c in pool if c.edition_version.lower() == edition_version.strip().lower()]
        if source_type:
            pool = [c for c in pool if c.source_type.lower() == source_type.strip().lower()]
        if jurisdiction:
            pool = [c for c in pool if c.jurisdiction.lower() == jurisdiction.strip().lower()]
        return pool

    def hybrid_search(
        self,
        query: str,
        top_k: int = 5,
        alpha: float = 0.5,
        *,
        db: Optional[Session] = None,
        organization_id: Optional[str] = None,
        regulation: Optional[str] = None,
        edition_version: Optional[str] = None,
        source_type: Optional[str] = None,
        jurisdiction: Optional[str] = None,
        rerank: bool = True,
    ) -> list[dict]:
        """Hybrid search combining lexical matching, dense cosine similarity, metadata filters, and reranking."""
        pool = self._effective_pool(
            db=db,
            organization_id=organization_id,
            regulation=regulation,
            edition_version=edition_version,
            source_type=source_type,
            jurisdiction=jurisdiction,
        )
        if not pool:
            return []

        use_custom_pool = any([db is not None, regulation, edition_version, source_type, jurisdiction])
        search_pool = pool if use_custom_pool else None
        lex_results = {c.chunk_id: score for c, score in self.lexical_search(query, top_k=len(pool), chunks=search_pool)}
        vec_results = {c.chunk_id: score for c, score in self.vector_search(query, top_k=len(pool), chunks=search_pool)}

        q_tokens = set(self._tokenize(query))
        combined = []
        for chunk in pool:
            lex_score = lex_results.get(chunk.chunk_id, 0.0)
            vec_score = vec_results.get(chunk.chunk_id, 0.0)
            hybrid_score = (1.0 - alpha) * lex_score + alpha * vec_score
            if rerank and q_tokens:
                title_tokens = set(self._tokenize(f"{chunk.title} {chunk.article}"))
                overlap = len(q_tokens & title_tokens) / max(1, len(q_tokens))
                hybrid_score = min(1.0, hybrid_score + 0.15 * overlap)
            combined.append({
                "chunk_id": chunk.chunk_id,
                "source_id": chunk.source_id,
                "source_title": chunk.source_title,
                "source_type": chunk.source_type,
                "regulation": chunk.regulation,
                "article": chunk.article,
                "edition_version": chunk.edition_version,
                "effective_date": chunk.effective_date,
                "jurisdiction": chunk.jurisdiction,
                "page_reference": chunk.page_reference,
                "source_reference": chunk.source_reference,
                "content_hash": chunk.content_hash,
                "organization_id": chunk.organization_id,
                "title": chunk.title,
                "category": chunk.category,
                "content": chunk.content,
                "contextual_header": chunk.contextual_header,
                "lexical_score": round(lex_score, 4),
                "vector_score": round(vec_score, 4),
                "score": round(hybrid_score, 4),
            })

        combined.sort(key=lambda x: x["score"], reverse=True)
        return combined[:top_k]

    def verify_citation(
        self,
        regulation: str,
        article: str,
        *,
        edition_version: Optional[str] = None,
        excerpt: str = "",
        db: Optional[Session] = None,
        organization_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Verify whether a regulatory citation exists under explicit edition/tenant bounds."""
        pool = self._effective_pool(
            db=db,
            organization_id=organization_id,
            regulation=regulation,
            edition_version=edition_version,
        )
        req_art = re.sub(r"[^a-z0-9]", "", (article or "").lower())
        matched = None
        for c in pool:
            c_art = re.sub(r"[^a-z0-9]", "", (c.article or "").lower())
            if req_art and (req_art == c_art or req_art in c_art or c_art in req_art):
                matched = c
                break

        if not matched:
            return {
                "verified": False,
                "status": "REGULATORY_REFERENCE_UNVERIFIED",
                "regulation": regulation,
                "article": article,
                "edition_version": edition_version or "unspecified",
                "reason": "Citation could not be matched to any indexed regulatory or policy chunk for this edition.",
            }

        excerpt_match = True
        if excerpt.strip():
            excerpt_match = fuzz.partial_ratio(excerpt.lower(), matched.content.lower()) >= 55

        return {
            "verified": excerpt_match,
            "status": "VERIFIED" if excerpt_match else "REGULATORY_REFERENCE_UNVERIFIED",
            "chunk_id": matched.chunk_id,
            "source_id": matched.source_id,
            "source_title": matched.source_title,
            "source_type": matched.source_type,
            "regulation": matched.regulation,
            "article": matched.article,
            "edition_version": matched.edition_version,
            "source_reference": matched.source_reference,
            "citation_excerpt": matched.content[:400],
            "applicability_explanation": f"Grounded in {matched.source_title} ({matched.edition_version}) {matched.article}: {matched.title}.",
            "reason": "" if excerpt_match else "Provided excerpt does not match authoritative passage.",
        }

    def ingest_custom_chunks(
        self,
        db: Session,
        items: List[Dict[str, Any]],
        *,
        organization_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Persist authorized external regulations or tenant-approved internal policies idempotently."""
        created = 0
        skipped = 0
        ingested_ids: List[str] = []
        for idx, item in enumerate(items):
            reg = str(item.get("regulation") or "Internal Policy").strip()
            art = str(item.get("article_or_paragraph") or f"Section-{idx + 1}").strip()
            edition = str(item.get("edition_version") or "1.0").strip()
            source_id = str(item.get("source_id") or f"{reg.lower().replace(' ', '-')}-{edition}").strip()
            content = str(item.get("content") or "").strip()
            if not content:
                skipped += 1
                continue
            chash = hashlib.sha256(f"{source_id}:{art}:{edition}:{content}".encode("utf-8")).hexdigest()[:32]
            existing = (
                db.query(RegulatoryChunkRecord)
                .filter(
                    RegulatoryChunkRecord.organization_id == organization_id,
                    RegulatoryChunkRecord.source_id == source_id,
                    RegulatoryChunkRecord.content_hash == chash,
                )
                .first()
            )
            if existing:
                skipped += 1
                ingested_ids.append(existing.id)
                continue

            vec = self._embed_query(content).tolist() if getattr(self, "vocab", None) else []
            title = str(item.get("title") or art).strip()
            cat = str(item.get("category") or "policy").strip()
            header = f"[Regulation: {reg} | Edition: {edition} | Article: {art} | Topic: {title} | Category: {cat}]"
            rec = RegulatoryChunkRecord(
                organization_id=organization_id,
                source_id=source_id,
                source_title=str(item.get("source_title") or reg),
                source_type=str(item.get("source_type") or "internal_policy"),
                regulation=reg,
                article_or_paragraph=art,
                edition_version=edition,
                publication_date=str(item.get("publication_date") or ""),
                effective_date=str(item.get("effective_date") or ""),
                jurisdiction=str(item.get("jurisdiction") or "Organization Policy"),
                page_reference=str(item.get("page_reference") or ""),
                source_reference=str(item.get("source_reference") or ""),
                category=cat,
                title=title,
                content=content,
                contextual_header=header,
                content_hash=chash,
                embedding_json=vec[:128],
            )
            db.add(rec)
            db.flush()
            created += 1
            ingested_ids.append(rec.id)
        db.commit()
        return {"created": created, "skipped": skipped, "chunk_ids": ingested_ids}

    def multi_step_retrieval(self, discrepancy_title: str, category: str, evidence: str = "") -> dict:
        """Agentic Multi-Step Retrieval:
        Step 1: Retrieve governing primary UCP 600 rule.
        Step 2: Cross-examine supplementary ISBP 821 standard practice.
        Step 3: Synthesize structured legal compliance finding.
        """
        combined_query = f"{category} {discrepancy_title} {evidence}".strip()

        # Step 1: Filter and search UCP 600
        ucp_query = f"UCP 600 {combined_query}"
        ucp_hits = [h for h in self.hybrid_search(ucp_query, top_k=10) if h["regulation"] == "UCP 600"]
        primary_rule = ucp_hits[0] if ucp_hits else None

        # Step 2: Cross-reference ISBP 821
        isbp_query = f"ISBP 821 {category} {discrepancy_title}"
        isbp_hits = [h for h in self.hybrid_search(isbp_query, top_k=10) if h["regulation"] == "ISBP 821"]
        secondary_rule = isbp_hits[0] if isbp_hits else None

        # Step 3: Synthesis
        return {
            "query": combined_query,
            "category": category,
            "discrepancy_title": discrepancy_title,
            "governing_rules": {
                "primary_ucp600": {
                    "article": primary_rule["article"] if primary_rule else "UCP 600 Art. 14",
                    "title": primary_rule["title"] if primary_rule else "Standard for Examination of Documents",
                    "text": primary_rule["content"] if primary_rule else "",
                    "relevance_score": primary_rule["score"] if primary_rule else 0.0,
                },
                "supplementary_isbp821": {
                    "article": secondary_rule["article"] if secondary_rule else "ISBP 821 General Principles",
                    "title": secondary_rule["title"] if secondary_rule else "Standard Banking Practice",
                    "text": secondary_rule["content"] if secondary_rule else "",
                    "relevance_score": secondary_rule["score"] if secondary_rule else 0.0,
                }
            },
            "compliance_synthesis": (
                f"Under {primary_rule['regulation']} {primary_rule['article']} ('{primary_rule['title']}'), "
                f"banking presentation requires compliance regarding {category.lower()}. "
                f"Supplementary guidance under {secondary_rule['regulation']} {secondary_rule['article']} confirms "
                f"standard banking examination rules."
            ) if primary_rule and secondary_rule else "Consult standard UCP 600 guidelines."
        }


_RAG_SERVICE_INSTANCE: Optional[ComplianceRAGService] = None


def get_rag_service() -> ComplianceRAGService:
    global _RAG_SERVICE_INSTANCE
    if _RAG_SERVICE_INSTANCE is None:
        _RAG_SERVICE_INSTANCE = ComplianceRAGService()
    return _RAG_SERVICE_INSTANCE
