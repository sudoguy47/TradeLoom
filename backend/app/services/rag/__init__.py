"""TradeLoom Regulatory Compliance RAG Package.
Provides Variable/Semantic Chunking, Contextual RAG metadata injection,
Hybrid Search (BM25 keyword + Cosine vector similarity), and Agentic Multi-Step Retrieval
over ICC UCP 600 and ISBP 821 banking standards.
"""
from .chunking import RegulatoryChunk, chunk_regulatory_corpus
from .corpus import ISBP821_CORPUS, UCP600_CORPUS
from .retrieval import ComplianceRAGService, get_rag_service

__all__ = [
    "ComplianceRAGService",
    "RegulatoryChunk",
    "chunk_regulatory_corpus",
    "get_rag_service",
    "UCP600_CORPUS",
    "ISBP821_CORPUS",
]
