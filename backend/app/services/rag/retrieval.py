from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any
import json
import math
import unicodedata
from urllib.request import Request, urlopen

from app.core.config import get_settings


@dataclass(frozen=True)
class RetrievedChunk:
    source_id: str
    document_id: str
    chunk_id: str
    text: str
    title: str
    source_org: str | None
    source_url: str | None
    published_date: str | None
    page_or_section: str | None
    crop_tags: list[str]
    score: float
    retrieval_scope: str = "advisory"


@dataclass(frozen=True)
class RetrievalDiagnostics:
    """Small, structured audit record; it intentionally excludes chunk text."""

    query: str
    crop: str | None
    scopes: tuple[str, ...]
    candidate_limit: int
    top_k: int
    candidates_returned: int
    substantive_candidates: int
    crop_eligible_candidates: int
    score_eligible_candidates: int


class RagUnavailableError(RuntimeError):
    pass


_NAVIGATION_MARKERS = (
    "ban can dang nhap",
    "phien lam viec da het han",
    "tong luot truy cap",
    "lien ket website",
    "thong ke truy cap",
    "quay lai dau trang",
    "thoi gian cho",
)


def _navigation_fold(value: str) -> str:
    """ASCII-fold Vietnamese navigation labels while preserving positions."""
    return "".join(
        char for char in unicodedata.normalize("NFD", value.casefold())
        if not unicodedata.combining(char)
    ).replace("\u0111", "d")


def strip_navigation_chrome(text: str) -> str:
    """Remove recognizable site chrome while retaining adjacent source content.

    Crawl extraction occasionally appends login/session and visitor-counter text
    to the last agricultural paragraph.  Dropping the whole chunk discards the
    useful paragraph as well.  This helper removes only the known chrome line
    (or its suffix when it is appended to a content line); source files remain
    unchanged in object storage for audit.
    """
    kept: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        normalized = _navigation_fold(line)
        positions = [normalized.find(marker) for marker in _NAVIGATION_MARKERS]
        positions = [position for position in positions if position >= 0]
        if positions:
            # Vietnamese diacritics and ``đ`` fold to one character, so this
            # position is also a valid Python-string boundary in ``line``.
            cut = min(positions)
            prefix = line[:cut].strip(" -:|\t")
            if prefix:
                kept.append(prefix)
            continue
        if line.strip():
            kept.append(line.strip())
    return "\n".join(kept).strip()


def is_substantive_advisory_text(text: str) -> bool:
    """Exclude page chrome accidentally retained by a crawler.

    This intentionally uses a small set of site-navigation/session markers,
    rather than an agricultural keyword filter.  Crop-neutral advice remains
    eligible and the original document is retained in object storage.
    """
    folded = " ".join(strip_navigation_chrome(text).casefold().split())
    if not folded:
        return False
    normalized = _navigation_fold(folded)
    return not any(marker in normalized for marker in _NAVIGATION_MARKERS)


class E5Embedder:
    """Loads the embedding model once per process and applies E5 prefixes."""

    def __init__(self) -> None:
        settings = get_settings()
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as error:  # pragma: no cover
            raise RagUnavailableError("sentence-transformers is not installed.") from error
        self.model_name = settings.embedding_model
        self.model = SentenceTransformer(self.model_name)
        self.dimension = int(self.model.get_sentence_embedding_dimension())

    def encode_passages(self, passages: list[str]) -> list[list[float]]:
        values = self.model.encode(
            [f"passage: {text}" for text in passages], normalize_embeddings=True, show_progress_bar=False
        )
        return values.tolist()

    def encode_query(self, query: str) -> list[float]:
        value = self.model.encode(f"query: {query}", normalize_embeddings=True, show_progress_bar=False)
        return value.tolist()


class RemoteE5Embedder:
    """TEI-backed E5 embedding client for independently scalable API pods."""

    def __init__(self, transport=None) -> None:
        settings = get_settings()
        if not settings.embedding_service_url:
            raise RagUnavailableError("EMBEDDING_SERVICE_URL is not configured.")
        self.model_name = settings.embedding_model
        self.dimension = settings.embedding_dimension
        self.endpoint = f"{settings.embedding_service_url.rstrip('/')}/embed"
        self.timeout = settings.embedding_service_timeout_seconds
        self.transport = transport or self._transport

    @staticmethod
    def _transport(url: str, body: bytes, timeout: float) -> bytes:
        request = Request(
            url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 - operator-controlled URL
            return response.read()

    def _encode(self, values: list[str]) -> list[list[float]]:
        try:
            raw = self.transport(
                self.endpoint,
                json.dumps({"inputs": values, "normalize": True}).encode(),
                self.timeout,
            )
            payload = json.loads(raw)
        except Exception as error:
            raise RagUnavailableError("Embedding service request failed.") from error
        if not isinstance(payload, list) or len(payload) != len(values):
            raise RagUnavailableError("Embedding service returned an invalid batch.")
        result: list[list[float]] = []
        for vector in payload:
            if not isinstance(vector, list) or len(vector) != self.dimension:
                raise RagUnavailableError("Embedding service returned an incompatible dimension.")
            converted = [float(item) for item in vector]
            if not all(math.isfinite(item) for item in converted):
                raise RagUnavailableError("Embedding service returned a non-finite vector.")
            result.append(converted)
        return result

    def encode_passages(self, passages: list[str]) -> list[list[float]]:
        return self._encode([f"passage: {text}" for text in passages])

    def encode_query(self, query: str) -> list[float]:
        return self._encode([f"query: {query}"])[0]


@lru_cache
def get_embedder() -> E5Embedder | RemoteE5Embedder:
    return RemoteE5Embedder() if get_settings().embedding_service_url else E5Embedder()


class KnowledgeRetriever:
    def __init__(self) -> None:
        settings = get_settings()
        try:
            from qdrant_client import QdrantClient
            from qdrant_client.models import Distance, FieldCondition, Filter, MatchAny, MatchValue, VectorParams
        except ImportError as error:  # pragma: no cover
            raise RagUnavailableError("qdrant-client is not installed.") from error
        self._models = {
            "Distance": Distance,
            "FieldCondition": FieldCondition,
            "Filter": Filter,
            "MatchValue": MatchValue,
            "MatchAny": MatchAny,
            "VectorParams": VectorParams,
        }
        self.client = QdrantClient(url=settings.qdrant_url)
        self.collection = settings.qdrant_collection
        self.settings = settings
        self.embedder = get_embedder()

    def ensure_collection(self) -> None:
        if self.client.collection_exists(self.collection):
            return
        self.client.create_collection(
            collection_name=self.collection,
            vectors_config=self._models["VectorParams"](
                size=self.embedder.dimension, distance=self._models["Distance"].COSINE
            ),
        )

    def search(self, question: str, crop: str | None, top_k: int | None = None) -> list[RetrievedChunk]:
        chunks, _ = self.search_with_diagnostics(question, crop, top_k)
        return chunks

    def search_with_diagnostics(
        self, question: str, crop: str | None, top_k: int | None = None
    ) -> tuple[list[RetrievedChunk], RetrievalDiagnostics]:
        self.ensure_collection()
        limit = top_k or self.settings.rag_top_k
        query_filter = self._models["Filter"](
            must=[
                self._models["FieldCondition"](
                    key="is_active", match=self._models["MatchValue"](value=True)
                ),
                # ``archive_clean`` is an operator-enabled local corpus.  It
                # is not a claim of expert approval; the synchronizer assigns
                # it only to files under data/agri_rag/archive/clean.
                self._models["FieldCondition"](
                    key="retrieval_scope",
                    match=self._models["MatchAny"](any=["advisory", "archive_clean"]),
                ),
            ]
        )
        candidate_limit = limit * 4
        result = self.client.query_points(
            collection_name=self.collection,
            query=self.embedder.encode_query(question),
            query_filter=query_filter,
            limit=candidate_limit,
            with_payload=True,
        )
        chunks: list[RetrievedChunk] = []
        substantive_candidates = 0
        crop_eligible_candidates = 0
        score_eligible_candidates = 0
        for point in result.points:
            payload: dict[str, Any] = point.payload or {}
            text = strip_navigation_chrome(str(payload.get("text") or ""))
            # The existing crawl contains a small amount of site chrome.  It
            # stays stored for auditability but cannot become advice evidence.
            if not is_substantive_advisory_text(text):
                continue
            substantive_candidates += 1
            crop_tags = [str(item) for item in payload.get("crop_tags", [])]
            # Crop-neutral sources remain eligible. Crop tags do not form a hard filter.
            if crop and crop_tags and crop not in crop_tags:
                continue
            crop_eligible_candidates += 1
            if point.score < self.settings.rag_score_threshold:
                continue
            score_eligible_candidates += 1
            chunks.append(
                RetrievedChunk(
                    source_id=str(payload["source_id"]),
                    document_id=str(payload["document_id"]),
                    chunk_id=str(payload["chunk_id"]),
                    text=text,
                    title=str(payload.get("title") or "Không rõ tiêu đề"),
                    source_org=payload.get("source_org"),
                    source_url=payload.get("source_url"),
                    published_date=payload.get("published_date"),
                    page_or_section=payload.get("page_or_section"),
                    crop_tags=crop_tags,
                    score=float(point.score),
                    retrieval_scope=str(payload.get("retrieval_scope") or ""),
                )
            )
            if len(chunks) >= limit:
                break
        return chunks, RetrievalDiagnostics(
            query=question,
            crop=crop,
            scopes=("advisory", "archive_clean"),
            candidate_limit=candidate_limit,
            top_k=limit,
            candidates_returned=len(result.points),
            substantive_candidates=substantive_candidates,
            crop_eligible_candidates=crop_eligible_candidates,
            score_eligible_candidates=score_eligible_candidates,
        )
