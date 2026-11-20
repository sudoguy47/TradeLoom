"""Hybrid Search & Agentic Multi-Step Retrieval Service.

Implements:
1. Hybrid Search (Lexical BM25 keyword matching + Dense Vector Cosine Similarity).
2. Contextual RAG (Metadata-aware retrieval over enriched statutory chunks).
3. Agentic Multi-Step Retrieval (Multi-hop reasoning across UCP 600 and ISBP 821).
"""
import re
from typing import Optional

import numpy as np
from rapidfuzz import fuzz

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

    def lexical_search(self, query: str, top_k: int = 5) -> list[tuple[RegulatoryChunk, float]]:
        """Exact and fuzzy token-level keyword search (BM25 surrogate)."""
        scored = []
        query_lower = query.lower()
        for chunk in self.chunks:
            ratio = fuzz.token_set_ratio(query_lower, chunk.full_chunk_text.lower())
            scored.append((chunk, ratio / 100.0))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]

    def vector_search(self, query: str, top_k: int = 5) -> list[tuple[RegulatoryChunk, float]]:
        """Dense vector cosine similarity search."""
        q_vec = self._embed_query(query)
        if np.linalg.norm(q_vec) == 0:
            return [(c, 0.0) for c in self.chunks[:top_k]]
        # Cosine similarities
        sims = np.dot(self.doc_vectors, q_vec)
        top_indices = np.argsort(sims)[::-1][:top_k]
        return [(self.chunks[i], float(sims[i])) for i in top_indices]

    def hybrid_search(self, query: str, top_k: int = 5, alpha: float = 0.5) -> list[dict]:
        """Hybrid search combining Keyword / Lexical matching with Dense Vector Cosine Similarity.

        Args:
            query: User or discrepancy search prompt.
            top_k: Number of chunks to return.
            alpha: Weight for vector search (1.0 = pure vector, 0.0 = pure lexical).
        """
        lex_results = {c.chunk_id: score for c, score in self.lexical_search(query, top_k=len(self.chunks))}
        vec_results = {c.chunk_id: score for c, score in self.vector_search(query, top_k=len(self.chunks))}

        combined = []
        for chunk in self.chunks:
            lex_score = lex_results.get(chunk.chunk_id, 0.0)
            vec_score = vec_results.get(chunk.chunk_id, 0.0)
            hybrid_score = (1.0 - alpha) * lex_score + alpha * vec_score
            combined.append({
                "chunk_id": chunk.chunk_id,
                "regulation": chunk.regulation,
                "article": chunk.article,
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
