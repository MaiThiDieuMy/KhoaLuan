from __future__ import annotations

from types import SimpleNamespace

import pytest

from pipelines.knowledge.ingest import KnowledgeIngestionPipeline, NeedsOCRError, TextPart, chunk_parts, extract_parts
from app.services.rag.retrieval import is_substantive_advisory_text


def test_text_extraction_and_chunking_preserve_nonempty_source_text() -> None:
    parts = extract_parts("Nội dung trồng rau. " .encode("utf-8") * 300, "guide.txt")
    chunks = chunk_parts(parts, size=300, overlap=30)
    assert len(chunks) > 1
    assert all(chunk.text for chunk in chunks)


def test_empty_text_is_not_silently_indexed() -> None:
    with pytest.raises(Exception):
        extract_parts(b"   ", "guide.txt")


def test_vector_replacement_compensates_when_old_version_deactivation_fails() -> None:
    """Isolated Qdrant failure fixture: new vectors must not remain active."""
    class Client:
        def __init__(self) -> None:
            self.calls: list[tuple[dict, object]] = []
            self.set_calls = 0

        def upsert(self, **kwargs) -> None:
            self.calls.append(({"upsert": True}, kwargs["points"]))

        def set_payload(self, **kwargs) -> None:
            self.set_calls += 1
            self.calls.append((kwargs["payload"], kwargs["points"]))
            if self.set_calls == 2:
                raise RuntimeError("simulated Qdrant failure while retiring old vectors")

    client = Client()
    pipeline = object.__new__(KnowledgeIngestionPipeline)
    pipeline.retriever = SimpleNamespace(
        client=client,
        collection="test_collection",
        ensure_collection=lambda: None,
        embedder=SimpleNamespace(encode_passages=lambda texts: [[0.1, 0.2] for _ in texts]),
    )
    document = SimpleNamespace(
        document_id="document-1", version=2, title="Test", source_org=None, source_url=None,
        published_date=None, crop_tags=[], knowledge_group=None, geography=None,
        retrieval_scope="archive_clean", source_metadata={}, content_hash="hash",
    )

    with pytest.raises(RuntimeError, match="simulated Qdrant failure"):
        pipeline._upsert_chunks(document, [TextPart("Huong dan tuoi cay.", "noi dung")])

    # New points are deactivated when retiring the old version fails.
    assert client.calls[-1][0] == {"is_active": False}
    assert isinstance(client.calls[-1][1], list)


def test_navigation_or_timeout_text_is_not_advisory_evidence() -> None:
    """Synthetic crawl fragments; the source file itself remains retained."""
    assert not is_substantive_advisory_text("Bạn cần đăng nhập để tiếp tục phiên làm việc.")
    assert not is_substantive_advisory_text("Tổng lượt truy cập. Liên kết website. Thống kê truy cập.")
    assert is_substantive_advisory_text("Khi vừa bón thúc, tưới rửa bằng nước ngay.")
