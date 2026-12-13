from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import unicodedata

from app.core.config import Settings, get_settings
from app.services.agro_rag_v2.curated import CuratedReleaseError, active_curated_release
from app.services.rag.retrieval import get_embedder


SUPPORTED_CROP_IDS = frozenset({"cai_xanh", "xa_lach", "rau_muong", "ngo", "cai_cuc"})
PUBLISHED_REVIEW_STATUSES = ("PUBLISHED",)
FACT_SCOPES = frozenset({"AGE_SPECIFIC", "STAGE_SPECIFIC", "CROP_GENERAL"})


def _fold_query(value: str) -> str:
    """Normalize Vietnamese weather words without changing the user request."""
    return "".join(
        character
        for character in unicodedata.normalize("NFD", value.casefold())
        if not unicodedata.combining(character)
    ).replace("đ", "d")


def enrich_weather_query(question: str) -> str:
    """Add small English topic anchors for the multilingual embedding model.

    Published V2 facts are currently Vietnamese source statements while the
    configured E5 embedding model ranks a number of English weather terms more
    consistently.  This keeps the farmer's question intact, only appending
    deterministic retrieval vocabulary.  It neither changes the server-side
    fact filters nor turns a general fact into a risk threshold.
    """
    folded = _fold_query(question)
    anchors: list[str] = []
    topic_groups = (
        (("nhiet do", "nong", "lanh", "temperature", "heat", "cold"), "temperature heat cold"),
        (("mua", "ngap", "ung", "thoat nuoc", "rain", "precipitation", "waterlogging"), "rain precipitation waterlogging drainage"),
        (("tuoi", "nuoc", "am dat", "irrigation", "soil moisture", "water"), "irrigation water soil moisture"),
        (("do am", "doam", "vpd", "humidity", "relative humidity"), "humidity relative-humidity vpd"),
        (("gio", "wind", "gust"), "wind gust"),
        (("anh sang", "buc xa", "radiation", "light", "daylight"), "light radiation daylight"),
    )
    for markers, anchor in topic_groups:
        if any(marker in folded for marker in markers):
            anchors.append(anchor)
    if not anchors:
        return question
    return f"{question}\nWeather topic anchors: {'; '.join(dict.fromkeys(anchors))}."


def resolve_fact_scope(
    payload: dict[str, Any],
    *,
    age_basis: str | None,
    age_min_days: int | None,
    age_max_days: int | None,
    stage_code: str | None,
) -> str:
    """Return the explicit (or legacy-inferred) applicability of one fact.

    The three scopes intentionally do not overlap.  In particular a stage
    label without source-supplied DAS/DAT stays ``STAGE_SPECIFIC``; code never
    manufactures an age range for it.
    """
    requested = str(payload.get("fact_scope") or "").strip().upper()
    has_any_age = age_basis is not None or age_min_days is not None or age_max_days is not None
    has_complete_age = (
        bool(age_basis)
        and age_min_days is not None
        and age_max_days is not None
        and age_min_days >= 0
        and age_max_days >= age_min_days
    )
    if requested and requested not in FACT_SCOPES:
        raise ValueError("fact_scope must be AGE_SPECIFIC, STAGE_SPECIFIC, or CROP_GENERAL.")
    scope = requested or (
        "AGE_SPECIFIC" if has_complete_age else "STAGE_SPECIFIC" if stage_code else "CROP_GENERAL"
    )
    if scope == "AGE_SPECIFIC":
        if not has_complete_age:
            raise ValueError("AGE_SPECIFIC facts require a complete, valid source age scope.")
    elif scope == "STAGE_SPECIFIC":
        if has_any_age:
            raise ValueError("STAGE_SPECIFIC facts must not carry DAS/DAT; use AGE_SPECIFIC instead.")
        if not stage_code:
            raise ValueError("STAGE_SPECIFIC facts require a source-supplied stage_code.")
    else:
        if has_any_age or stage_code:
            raise ValueError("CROP_GENERAL facts must not carry a source age range or stage_code.")
    return scope


class AgroRagV2Unavailable(RuntimeError):
    """The V2 reader cannot safely satisfy a request from approved V2 data."""


class UnsupportedCropError(AgroRagV2Unavailable):
    pass


class V2ScopeError(AgroRagV2Unavailable):
    pass


@dataclass(frozen=True)
class V2QueryScope:
    crop_id: str
    production_system: str
    age_basis: str
    age_days: int
    release_id: str


@dataclass(frozen=True)
class V2RetrievedChunk:
    source_id: str
    source_version_id: str
    evidence_ids: tuple[str, ...]
    fact_ids: tuple[str, ...]
    chunk_id: str
    text: str
    title: str
    source_org: str | None
    source_url: str | None
    locator: dict[str, Any]
    crop_id: str
    production_system: str
    age_basis: str
    age_min_days: int | None
    age_max_days: int | None
    fact_scope: str
    stage_code: str | None
    score: float


def validate_scope(
    crop_id: str | None,
    production_system: str | None,
    age_basis: str | None,
    age_days: int | None,
    settings: Settings | None = None,
) -> V2QueryScope:
    """Validate all V2 filters before embedding or querying Qdrant.

    V2 deliberately asks for scope rather than inferring agronomic context.  In
    particular, ``rau_muong`` is V2's terrestrial/upland scope only.
    """
    configured = (settings or get_settings()).rag_v2_crop_ids
    allowed = SUPPORTED_CROP_IDS.intersection(configured)
    if crop_id not in allowed:
        raise UnsupportedCropError("UNSUPPORTED_CROP: crop_id is outside the five-crop study scope.")
    if not production_system or not production_system.strip():
        raise V2ScopeError("KNOWLEDGE_UNAVAILABLE: production_system is required for an evidence-safe V2 search.")
    normalized_system = production_system.strip().lower()
    if crop_id == "rau_muong" and normalized_system != "upland":
        raise V2ScopeError("KNOWLEDGE_UNAVAILABLE: V2 rau_muong evidence is limited to terrestrial/upland production.")
    if not age_basis or not age_basis.strip() or age_days is None:
        raise V2ScopeError("KNOWLEDGE_UNAVAILABLE: age_basis and age_days are required for V2 evidence retrieval.")
    if age_days < 0:
        raise V2ScopeError("KNOWLEDGE_UNAVAILABLE: age_days cannot be negative.")
    active_settings = settings or get_settings()
    return V2QueryScope(
        crop_id=crop_id,
        production_system=normalized_system,
        age_basis=age_basis.strip().upper(),
        age_days=age_days,
        release_id=active_settings.rag_v2_release_id,
    )


class V2KnowledgeRetriever:
    """Read-only V2 Qdrant adapter with mandatory server-side scope filters.

    Unlike V1's compatibility retriever, this reader never calls
    ``create_collection``. A missing collection or missing approved evidence
    is a controlled unavailable result, never a fallback to V1.
    """

    def __init__(
        self,
        *,
        client: Any | None = None,
        embedder: Any | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.collection = self.settings.rag_v2_collection
        if not self.collection or self.collection == self.settings.qdrant_collection:
            raise AgroRagV2Unavailable("V2 collection must be configured separately from the V1 collection.")
        try:
            from qdrant_client import QdrantClient
            from qdrant_client.models import FieldCondition, Filter, MatchAny, MatchValue
        except ImportError as error:  # pragma: no cover - runtime dependency failure
            raise AgroRagV2Unavailable("qdrant-client is not installed.") from error
        self._models = {
            "FieldCondition": FieldCondition,
            "Filter": Filter,
            "MatchAny": MatchAny,
            "MatchValue": MatchValue,
        }
        self.client = client if client is not None else QdrantClient(url=self.settings.qdrant_url)
        self.embedder = embedder if embedder is not None else get_embedder()

    def collection_available(self) -> bool:
        try:
            return bool(self.client.collection_exists(self.collection))
        except Exception as error:
            raise AgroRagV2Unavailable("KNOWLEDGE_UNAVAILABLE: V2 collection cannot be reached.") from error

    def search(
        self,
        question: str,
        *,
        crop_id: str | None,
        production_system: str | None,
        age_basis: str | None,
        age_days: int | None,
        top_k: int | None = None,
    ) -> list[V2RetrievedChunk]:
        scope = validate_scope(crop_id, production_system, age_basis, age_days, self.settings)
        try:
            curated = active_curated_release(self.settings)
        except CuratedReleaseError as error:
            raise AgroRagV2Unavailable(f"KNOWLEDGE_UNAVAILABLE: {error}") from error
        allowed_fact_ids = frozenset(curated["fact_ids"]) if curated else None
        if not self.collection_available():
            raise AgroRagV2Unavailable("KNOWLEDGE_UNAVAILABLE: V2 collection is not provisioned.")
        limit = top_k or self.settings.rag_v2_top_k
        retrieval_query = enrich_weather_query(question)
        age_chunks = self._search_scope(
            retrieval_query,
            scope,
            fact_scope="AGE_SPECIFIC",
            limit=limit,
            required_age_basis=scope.age_basis,
            allowed_fact_ids=allowed_fact_ids,
        )
        resolved_stages = tuple(
            dict.fromkeys(chunk.stage_code for chunk in age_chunks if chunk.stage_code)
        )
        stage_chunks = (
            self._search_scope(
                retrieval_query,
                scope,
                fact_scope="STAGE_SPECIFIC",
                limit=limit,
                stage_codes=resolved_stages,
                allowed_fact_ids=allowed_fact_ids,
            )
            if resolved_stages
            else []
        )
        general_chunks = self._search_scope(
            retrieval_query,
            scope,
            fact_scope="CROP_GENERAL",
            limit=limit,
            allowed_fact_ids=allowed_fact_ids,
        )
        chunks: list[V2RetrievedChunk] = []
        seen_fact_ids: set[str] = set()
        for candidate in [*age_chunks, *stage_chunks, *general_chunks]:
            fact_id = candidate.fact_ids[0] if candidate.fact_ids else candidate.chunk_id
            if fact_id in seen_fact_ids:
                continue
            seen_fact_ids.add(fact_id)
            chunks.append(candidate)
            if len(chunks) >= limit:
                break
        if not chunks:
            raise AgroRagV2Unavailable(
                "KNOWLEDGE_UNAVAILABLE: no approved V2 fact matches this crop, release, and production system."
            )
        return chunks

    def _search_scope(
        self,
        question: str,
        scope: V2QueryScope,
        *,
        fact_scope: str,
        limit: int,
        required_age_basis: str | None = None,
        stage_codes: tuple[str, ...] = (),
        allowed_fact_ids: frozenset[str] | None = None,
    ) -> list[V2RetrievedChunk]:
        """Search one fact scope only, with all broad filters enforced by Qdrant."""
        must = [
            self._models["FieldCondition"](key="is_active", match=self._models["MatchValue"](value=True)),
            self._models["FieldCondition"](
                key="review_status", match=self._models["MatchAny"](any=list(PUBLISHED_REVIEW_STATUSES))
            ),
            self._models["FieldCondition"](key="release_id", match=self._models["MatchValue"](value=scope.release_id)),
            self._models["FieldCondition"](key="crop_id", match=self._models["MatchValue"](value=scope.crop_id)),
            self._models["FieldCondition"](
                key="production_system", match=self._models["MatchValue"](value=scope.production_system)
            ),
            self._models["FieldCondition"](key="fact_scope", match=self._models["MatchValue"](value=fact_scope)),
        ]
        if required_age_basis:
            must.append(
                self._models["FieldCondition"](
                    key="age_basis", match=self._models["MatchValue"](value=required_age_basis)
                )
            )
        if stage_codes:
            must.append(
                self._models["FieldCondition"](
                    key="stage_code", match=self._models["MatchAny"](any=list(stage_codes))
                )
            )
        if allowed_fact_ids is not None:
            must.append(self._models["FieldCondition"](
                key="fact_ids", match=self._models["MatchAny"](any=sorted(allowed_fact_ids))
            ))
        query_filter = self._models["Filter"](must=must)
        try:
            result = self.client.query_points(
                collection_name=self.collection,
                query=self.embedder.encode_query(question),
                query_filter=query_filter,
                limit=limit * 3,
                with_payload=True,
            )
        except Exception as error:
            raise AgroRagV2Unavailable("KNOWLEDGE_UNAVAILABLE: V2 evidence search failed.") from error
        chunks: list[V2RetrievedChunk] = []
        for point in result.points:
            payload = point.payload or {}
            if payload.get("is_active") is not True or payload.get("review_status") not in PUBLISHED_REVIEW_STATUSES:
                continue
            payload_fact_ids = payload.get("fact_ids") or []
            if allowed_fact_ids is not None and (not payload_fact_ids
                    or not set(map(str, payload_fact_ids)).issubset(allowed_fact_ids)):
                continue
            try:
                point_scope = resolve_fact_scope(
                    payload,
                    age_basis=str(payload["age_basis"]) if payload.get("age_basis") else None,
                    age_min_days=_as_int(payload.get("age_min_days")),
                    age_max_days=_as_int(payload.get("age_max_days")),
                    stage_code=str(payload["stage_code"]) if payload.get("stage_code") else None,
                )
            except ValueError:
                continue
            if point_scope != fact_scope:
                continue
            minimum = _as_int(payload.get("age_min_days"))
            maximum = _as_int(payload.get("age_max_days"))
            if point_scope == "AGE_SPECIFIC" and (
                (minimum is not None and scope.age_days < minimum) or (maximum is not None and scope.age_days > maximum)
            ):
                continue
            if float(point.score) < self.settings.rag_v2_score_threshold:
                continue
            if not all(payload.get(key) for key in ("source_id", "source_version_id", "chunk_id", "text", "locator")):
                # A malformed V2 point must never become uncitable advice.
                continue
            chunks.append(
                V2RetrievedChunk(
                    source_id=str(payload["source_id"]),
                    source_version_id=str(payload["source_version_id"]),
                    evidence_ids=tuple(str(item) for item in payload.get("evidence_ids", [])),
                    fact_ids=tuple(str(item) for item in payload.get("fact_ids", [])),
                    chunk_id=str(payload["chunk_id"]),
                    text=str(payload["text"]),
                    title=str(payload.get("title") or "Untitled V2 source"),
                    source_org=str(payload["source_org"]) if payload.get("source_org") else None,
                    source_url=str(payload["source_url"]) if payload.get("source_url") else None,
                    locator=dict(payload["locator"]),
                    crop_id=str(payload.get("crop_id") or ""),
                    production_system=str(payload.get("production_system") or ""),
                    age_basis=str(payload.get("age_basis") or ""),
                    age_min_days=minimum,
                    age_max_days=maximum,
                    fact_scope=point_scope,
                    stage_code=str(payload["stage_code"]) if payload.get("stage_code") else None,
                    score=float(point.score),
                )
            )
            if len(chunks) >= limit:
                break
        return chunks


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
