import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import app
from app.core.config import settings
from app.services import embedding_service
from app.services.vector_database_service import (
    count_indexed_chunks,
    get_collection,
    get_report_chunks,
    reset_chromadb_clients,
)

client = TestClient(app)


class FakeSentenceTransformer:
    """Deterministic local fake model returning 384-d normalized vectors."""

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim
        self.calls: list[list[str]] = []

    def _vector_for(self, text: str) -> np.ndarray:
        lower = text.lower()
        vec = np.zeros(self.dim, dtype=np.float32)
        if any(word in lower for word in ("revenue", "sales", "turnover", "income")):
            vec[0] = 1.0
        if any(word in lower for word in ("debt", "loan", "liability", "borrowing")):
            vec[1] = 1.0
        if any(word in lower for word in ("risk", "supply", "regulatory", "volatility")):
            vec[2] = 1.0
        if np.linalg.norm(vec) == 0.0:
            vec[3] = 1.0
        # Tiny deterministic tie-breaker
        vec[4] = (len(lower) % 7) * 0.01
        norm = np.linalg.norm(vec)
        return vec / norm if norm > 0 else vec

    def encode(
        self,
        texts: list[str],
        batch_size: int = 32,
        normalize_embeddings: bool = True,
        convert_to_numpy: bool = True,
        show_progress_bar: bool = False,
    ) -> np.ndarray:
        self.calls.append(list(texts))
        return np.vstack([self._vector_for(t) for t in texts])


def _write_chunks_json(
    chunks_dir: Path,
    report_id: str,
    filename: str,
    chunks: list[dict[str, Any]],
) -> Path:
    payload = {
        "report_id": report_id,
        "filename": filename,
        "extraction_status": "completed",
        "chunked_at": "2026-12-23T10:30:00+00:00",
        "chunking_config": {
            "chunk_size": 1000,
            "chunk_overlap": 150,
            "min_chunk_size": 200,
        },
        "statistics": {
            "total_chunks": len(chunks),
            "total_characters": sum(len(c["text"]) for c in chunks),
            "average_chunk_size": 100.0,
            "min_chunk_characters": 50,
            "max_chunk_characters": 150,
        },
        "chunks": chunks,
    }
    path = chunks_dir / f"{report_id}.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


@pytest.fixture()
def temp_vector_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, Any]:
    """Isolate chunks dir, ChromaDB persistence dir, and mock embedding model."""
    chunks_dir = tmp_path / "chunks"
    chromadb_dir = tmp_path / "chromadb"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    chromadb_dir.mkdir(parents=True, exist_ok=True)

    reset_chromadb_clients()
    monkeypatch.setattr(settings, "chunks_dir", chunks_dir)
    monkeypatch.setattr(settings, "chromadb_dir", chromadb_dir)
    monkeypatch.setattr(settings, "chromadb_collection_name", "finsight_reports")

    fake_model = FakeSentenceTransformer(dim=384)
    monkeypatch.setattr(
        embedding_service,
        "load_embedding_model",
        lambda _model_name: fake_model,
    )

    yield {
        "chunks_dir": chunks_dir,
        "chromadb_dir": chromadb_dir,
        "fake_model": fake_model,
    }
    reset_chromadb_clients()


def test_embedding_generation_single_batch_and_dimensions(
    temp_vector_env: dict[str, Any],
) -> None:
    single = embedding_service.generate_embeddings(["Total revenue reached $500M."])
    assert len(single) == 1
    assert len(single[0]) == 384
    assert abs(float(np.linalg.norm(single[0])) - 1.0) < 1e-5

    multiple = embedding_service.generate_embeddings([
        "Total revenue increased 15%.",
        "Long-term debt decreased by 10%.",
        "Key supply chain risks remain elevated.",
    ])
    assert len(multiple) == 3
    assert all(len(vec) == 384 for vec in multiple)


def test_embedding_handles_empty_text_safely(temp_vector_env: dict[str, Any]) -> None:
    assert embedding_service.generate_embeddings([]) == []

    with pytest.raises(HTTPException) as exc_info:
        embedding_service.generate_embeddings(["   "])
    assert exc_info.value.status_code == 400

    with pytest.raises(HTTPException) as query_exc:
        embedding_service.generate_query_embedding("")
    assert query_exc.value.status_code == 400


def test_index_persists_to_chromadb_and_preserves_scalar_page_metadata(
    temp_vector_env: dict[str, Any],
) -> None:
    report_id = "rep-001"
    chunks = [
        {
            "chunk_id": "chunk-1",
            "report_id": report_id,
            "filename": "acme_2026.pdf",
            "chunk_index": 0,
            "text": "Total revenue reached $2,450M in FY2026.",
            "page_numbers": [1, 2],
            "character_count": 40,
        },
        {
            "chunk_id": "chunk-2",
            "report_id": report_id,
            "filename": "acme_2026.pdf",
            "chunk_index": 1,
            "text": "Long-term debt dropped to $310M following repayments.",
            "page_numbers": [3],
            "character_count": 53,
        },
    ]
    _write_chunks_json(temp_vector_env["chunks_dir"], report_id, "acme_2026.pdf", chunks)

    response = client.post(f"/api/v1/reports/{report_id}/index")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["report_id"] == report_id
    assert data["total_chunks"] == 2
    assert data["indexed_chunks"] == 2
    assert data["collection"] == "finsight_reports"
    assert data["embedding_model"] == "all-MiniLM-L6-v2"
    assert data["embedding_dimension"] == 384
    assert data["status"] == "indexed"

    # Persistence files exist on disk
    assert (temp_vector_env["chromadb_dir"] / "chroma.sqlite3").is_file()

    # Raw ChromaDB metadata stores scalar comma-separated string
    collection = get_collection()
    raw = collection.get(ids=["chunk-1"], include=["metadatas"])
    assert raw["metadatas"][0]["page_numbers"] == "1,2"

    # Helper parses page_numbers back into list[int]
    stored = get_report_chunks(report_id)
    assert len(stored) == 2
    assert stored[0]["page_numbers"] == [1, 2]
    assert stored[1]["page_numbers"] == [3]


def test_reindexing_same_report_is_idempotent_without_duplicates(
    temp_vector_env: dict[str, Any],
) -> None:
    report_id = "rep-idem"
    chunks = [
        {
            "chunk_id": "idem-1",
            "report_id": report_id,
            "filename": "idem.pdf",
            "chunk_index": 0,
            "text": "Annual revenue summary for FY2026.",
            "page_numbers": [1],
            "character_count": 34,
        }
    ]
    _write_chunks_json(temp_vector_env["chunks_dir"], report_id, "idem.pdf", chunks)

    first = client.post(f"/api/v1/reports/{report_id}/index")
    assert first.status_code == 200
    assert count_indexed_chunks(report_id) == 1

    second = client.post(f"/api/v1/reports/{report_id}/index")
    assert second.status_code == 200
    assert count_indexed_chunks(report_id) == 1
    assert count_indexed_chunks() == 1

    # Simulate re-chunk producing a brand-new chunk ID; stale ID must be removed
    new_chunks = [
        {
            "chunk_id": "idem-new-1",
            "report_id": report_id,
            "filename": "idem.pdf",
            "chunk_index": 0,
            "text": "Updated annual revenue summary for FY2026.",
            "page_numbers": [1],
            "character_count": 42,
        }
    ]
    _write_chunks_json(temp_vector_env["chunks_dir"], report_id, "idem.pdf", new_chunks)
    third = client.post(f"/api/v1/reports/{report_id}/index")
    assert third.status_code == 200
    assert count_indexed_chunks(report_id) == 1
    assert get_report_chunks(report_id)[0]["chunk_id"] == "idem-new-1"


def test_semantic_search_and_report_id_filtering(
    temp_vector_env: dict[str, Any],
) -> None:
    _write_chunks_json(
        temp_vector_env["chunks_dir"],
        "rep-a",
        "company_a.pdf",
        [
            {
                "chunk_id": "a-rev",
                "report_id": "rep-a",
                "filename": "company_a.pdf",
                "chunk_index": 0,
                "text": "Company A total revenue was $1,200M.",
                "page_numbers": [2, 3],
                "character_count": 36,
            },
            {
                "chunk_id": "a-debt",
                "report_id": "rep-a",
                "filename": "company_a.pdf",
                "chunk_index": 1,
                "text": "Company A reduced long-term debt to $200M.",
                "page_numbers": [5],
                "character_count": 42,
            },
        ],
    )
    _write_chunks_json(
        temp_vector_env["chunks_dir"],
        "rep-b",
        "company_b.pdf",
        [
            {
                "chunk_id": "b-rev",
                "report_id": "rep-b",
                "filename": "company_b.pdf",
                "chunk_index": 0,
                "text": "Company B total revenue reached $900M.",
                "page_numbers": [1],
                "character_count": 38,
            },
        ],
    )

    assert client.post("/api/v1/reports/rep-a/index").status_code == 200
    assert client.post("/api/v1/reports/rep-b/index").status_code == 200

    # Filtered search for revenue in rep-a
    filtered = client.post(
        "/api/v1/search",
        json={"query": "What was the company's total revenue?", "report_id": "rep-a", "top_k": 2},
    )
    assert filtered.status_code == 200
    data = filtered.json()
    assert data["report_id"] == "rep-a"
    assert data["total_results"] == 2
    assert data["results"][0]["chunk_id"] == "a-rev"
    assert data["results"][0]["page_numbers"] == [2, 3]
    assert data["results"][0]["filename"] == "company_a.pdf"
    assert all(item["report_id"] == "rep-a" for item in data["results"])
    assert "similarity_score" in data["results"][0]
    assert "distance" in data["results"][0]

    # Unfiltered search returns chunks across both reports
    unfiltered = client.post(
        "/api/v1/search",
        json={"query": "total revenue", "top_k": 5},
    )
    assert unfiltered.status_code == 200
    assert unfiltered.json()["total_results"] == 3


def test_index_missing_chunks_returns_404(temp_vector_env: dict[str, Any]) -> None:
    response = client.post("/api/v1/reports/missing-chunks-id/index")
    assert response.status_code == 404
    assert "chunk" in response.json()["detail"].lower()


def test_search_validation_and_empty_collection_errors(
    temp_vector_env: dict[str, Any],
) -> None:
    # Empty collection
    empty = client.post("/api/v1/search", json={"query": "revenue", "top_k": 3})
    assert empty.status_code == 404

    # Invalid top_k values
    bad_low = client.post("/api/v1/search", json={"query": "revenue", "top_k": 0})
    assert bad_low.status_code == 422

    bad_high = client.post("/api/v1/search", json={"query": "revenue", "top_k": 100})
    assert bad_high.status_code == 422

    # Blank query
    blank = client.post("/api/v1/search", json={"query": "   ", "top_k": 3})
    assert blank.status_code == 400


def _is_minilm_cached() -> bool:
    cache_dir = Path.home() / ".cache" / "huggingface" / "hub"
    return (cache_dir / "models--sentence-transformers--all-MiniLM-L6-v2").exists()


@pytest.mark.skipif(
    not _is_minilm_cached(),
    reason="all-MiniLM-L6-v2 is not cached locally",
)
def test_real_local_embedding_integration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Integration test using the real cached all-MiniLM-L6-v2 model."""
    chunks_dir = tmp_path / "chunks"
    chromadb_dir = tmp_path / "chromadb"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    chromadb_dir.mkdir(parents=True, exist_ok=True)

    reset_chromadb_clients()
    monkeypatch.setattr(settings, "chunks_dir", chunks_dir)
    monkeypatch.setattr(settings, "chromadb_dir", chromadb_dir)

    report_id = "rep-real-embed"
    _write_chunks_json(
        chunks_dir,
        report_id,
        "real_report.pdf",
        [
            {
                "chunk_id": "real-rev",
                "report_id": report_id,
                "filename": "real_report.pdf",
                "chunk_index": 0,
                "text": "Total consolidated revenue increased by 18% to $2.4 billion in FY2026.",
                "page_numbers": [1],
                "character_count": 70,
            },
            {
                "chunk_id": "real-risk",
                "report_id": report_id,
                "filename": "real_report.pdf",
                "chunk_index": 1,
                "text": "Regulatory litigation and supply chain disruptions represent key operational risks.",
                "page_numbers": [14],
                "character_count": 83,
            },
        ],
    )

    try:
        idx = client.post(f"/api/v1/reports/{report_id}/index")
        assert idx.status_code == 200
        assert idx.json()["embedding_dimension"] == 384

        res = client.post(
            "/api/v1/search",
            json={
                "query": "How much revenue did the company earn?",
                "report_id": report_id,
                "top_k": 2,
            },
        )
        assert res.status_code == 200
        top = res.json()["results"][0]
        assert top["chunk_id"] == "real-rev"
        assert top["page_numbers"] == [1]
    finally:
        reset_chromadb_clients()
