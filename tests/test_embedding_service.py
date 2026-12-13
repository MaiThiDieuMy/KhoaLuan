from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.services.rag import retrieval


def _settings() -> SimpleNamespace:
    return SimpleNamespace(
        embedding_service_url="http://embedding:80",
        embedding_service_timeout_seconds=3.0,
        embedding_model="intfloat/multilingual-e5-base",
        embedding_dimension=3,
    )


def test_remote_e5_embedder_preserves_e5_prefix_and_contract(monkeypatch) -> None:
    calls: list[tuple[str, dict, float]] = []

    def transport(url: str, body: bytes, timeout: float) -> bytes:
        payload = json.loads(body)
        calls.append((url, payload, timeout))
        return json.dumps([[0.1, 0.2, 0.3] for _ in payload["inputs"]]).encode()

    monkeypatch.setattr(retrieval, "get_settings", _settings)
    embedder = retrieval.RemoteE5Embedder(transport=transport)

    assert embedder.encode_query("mưa ngày mai") == [0.1, 0.2, 0.3]
    assert embedder.encode_passages(["nguồn một", "nguồn hai"]) == [
        [0.1, 0.2, 0.3],
        [0.1, 0.2, 0.3],
    ]
    assert calls[0] == (
        "http://embedding:80/embed",
        {"inputs": ["query: mưa ngày mai"], "normalize": True},
        3.0,
    )
    assert calls[1][1]["inputs"] == ["passage: nguồn một", "passage: nguồn hai"]


@pytest.mark.parametrize(
    "response",
    [
        [[0.1, 0.2]],
        [[0.1, float("nan"), 0.3]],
        {"embeddings": [[0.1, 0.2, 0.3]]},
    ],
)
def test_remote_e5_embedder_rejects_incompatible_output(monkeypatch, response) -> None:
    monkeypatch.setattr(retrieval, "get_settings", _settings)
    embedder = retrieval.RemoteE5Embedder(transport=lambda *_: json.dumps(response).encode())

    with pytest.raises(retrieval.RagUnavailableError):
        embedder.encode_query("test")
