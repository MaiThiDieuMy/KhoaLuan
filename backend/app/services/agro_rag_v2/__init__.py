"""Isolated Agro-RAG V2 services.

Nothing in this package imports the V1 retriever or V1 ``documents`` table.
"""

from app.services.agro_rag_v2.retrieval import (
    AgroRagV2Unavailable,
    UnsupportedCropError,
    V2KnowledgeRetriever,
    V2RetrievedChunk,
    V2ScopeError,
)

__all__ = [
    "AgroRagV2Unavailable",
    "UnsupportedCropError",
    "V2KnowledgeRetriever",
    "V2RetrievedChunk",
    "V2ScopeError",
]
