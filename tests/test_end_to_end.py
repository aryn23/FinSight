from pathlib import Path
from typing import Any

import numpy as np
import pymupdf
import pytest
from fastapi.testclient import TestClient

from app import create_app
from app.core.config import Settings, settings
from app.services import embedding_service, rag_service
from app.services.vector_database_service import reset_chromadb_clients


def _make_report_pdf(lines: list[str], title: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    for line in lines:
        page.insert_text((50, y), line)
        y += 18
    doc.set_metadata({"title": title})
    data = doc.tobytes()
    doc.close()
    return data


class DeterministicEmbedder:
    def encode(
        self,
        texts: list[str],
        batch_size: int = 32,
        normalize_embeddings: bool = True,
        convert_to_numpy: bool = True,
        show_progress_bar: bool = False,
    ) -> np.ndarray:
        vectors = []
        for text in texts:
            lower = text.lower()
            v = np.zeros(384, dtype=np.float32)
            if "revenue" in lower:
                v[0] = 1.0
            if "debt" in lower or "borrowings" in lower:
                v[1] = 1.0
            if "cash" in lower:
                v[2] = 1.0
            if np.linalg.norm(v) == 0.0:
                v[3] = 1.0
            vectors.append(v / np.linalg.norm(v))
        return np.vstack(vectors)


def test_full_end_to_end_pipeline_and_restart_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify upload -> extract -> chunk -> index -> search -> RAG -> analysis -> compare
    plus persistence across a simulated application restart.
    """
    reset_chromadb_clients()
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "upload_dir", None)
    monkeypatch.setattr(settings, "metadata_dir", None)
    monkeypatch.setattr(settings, "extracted_text_dir", None)
    monkeypatch.setattr(settings, "chunks_dir", None)
    monkeypatch.setattr(settings, "chromadb_dir", None)
    monkeypatch.setattr(settings, "financial_analysis_dir", None)
    monkeypatch.setattr(
        embedding_service,
        "load_embedding_model",
        lambda _name: DeterministicEmbedder(),
    )
    monkeypatch.setattr(
        rag_service,
        "generate_text",
        lambda **kwargs: "Total revenue rose from $1,000M to $1,250M [Source 1, Page 1].",
    )

    client1 = TestClient(create_app())

    # Security headers present on responses
    health = client1.get("/health")
    assert health.status_code == 200
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"

    pdf_2025 = _make_report_pdf(
        [
            "Acme Corp. Annual Report",
            "Consolidated Statement of Profit and Loss ($ in millions)",
            "For the year ended March 31, 2025 FY2024-25",
            "Total revenue 1,000.00",
            "Operating profit 180.00",
            "Net income 100.00",
            "Total assets 800.00",
            "Total equity 400.00",
            "Total borrowings 200.00",
            "Operating cash flow 120.00",
        ],
        title="Acme FY2025",
    )
    pdf_2026 = _make_report_pdf(
        [
            "Acme Corp. Annual Report",
            "Consolidated Statement of Profit and Loss ($ in millions)",
            "For the year ended March 31, 2026 FY2025-26",
            "Total revenue 1,250.00",
            "Operating profit 250.00",
            "Net income 150.00",
            "Total assets 1,200.00",
            "Total equity 600.00",
            "Total borrowings 180.00",
            "Operating cash flow 180.00",
        ],
        title="Acme FY2026",
    )

    # 1. Upload both reports
    up1 = client1.post(
        "/api/v1/reports/upload",
        files={"file": ("acme_2025.pdf", pdf_2025, "application/pdf")},
    )
    up2 = client1.post(
        "/api/v1/reports/upload",
        files={"file": ("acme_2026.pdf", pdf_2026, "application/pdf")},
    )
    assert up1.status_code == 201 and up2.status_code == 201
    id1, id2 = up1.json()["report_id"], up2.json()["report_id"]

    # 2–4. Extract, chunk, index, and analyze both reports
    for rid in (id1, id2):
        assert client1.post(f"/api/v1/reports/{rid}/extract").status_code == 200
        assert client1.post(f"/api/v1/reports/{rid}/chunk").status_code == 200
        assert client1.post(f"/api/v1/reports/{rid}/index").status_code == 200
        assert client1.post(f"/api/v1/reports/{rid}/financial-analysis").status_code == 200

    # 5. Ask grounded RAG question with citations
    chat = client1.post(
        "/api/v1/chat/ask",
        json={"question": "What was total revenue?", "report_id": id2, "top_k": 3},
    )
    assert chat.status_code == 200
    assert chat.json()["status"] == "answered"
    assert chat.json()["sources"][0]["page_numbers"] == [1]

    # 6. Compare both reports
    comp = client1.get(f"/api/v1/reports/compare?report_ids={id1}&report_ids={id2}")
    assert comp.status_code == 200
    rev = next(s for s in comp.json()["compared_metrics"] if s["metric_name"] == "revenue")
    assert rev["percent_change"] == pytest.approx(25.0)

    # 7. Simulate full server restart (clear client cache + build fresh FastAPI app)
    reset_chromadb_clients()
    client2 = TestClient(create_app())

    listed = client2.get("/api/v1/reports")
    assert listed.status_code == 200
    assert len(listed.json()) == 2
    assert all(r["is_indexed"] and r["is_analyzed"] for r in listed.json())

    persisted_search = client2.post(
        "/api/v1/search",
        json={"query": "total revenue", "report_id": id2, "top_k": 2},
    )
    assert persisted_search.status_code == 200
    assert persisted_search.json()["total_results"] >= 1
    assert persisted_search.json()["results"][0]["page_numbers"] == [1]

    persisted_fin = client2.get(f"/api/v1/reports/{id2}/financial-analysis")
    assert persisted_fin.status_code == 200
    assert persisted_fin.json()["cached"] is True

    reset_chromadb_clients()


def test_cors_origins_parses_comma_separated_env() -> None:
    cfg = Settings(cors_origins="https://finsight.example.com, https://preview.example.com")  # type: ignore[arg-type]
    assert cfg.cors_origins == [
        "https://finsight.example.com",
        "https://preview.example.com",
    ]
