import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import app
from app.core.config import settings
from app.services.vector_database_service import reset_chromadb_clients

client = TestClient(app)


@pytest.fixture()
def status_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    dirs = {
        "upload_dir": tmp_path / "annual_reports",
        "metadata_dir": tmp_path / "report_metadata",
        "extracted_dir": tmp_path / "extracted_text",
        "chunks_dir": tmp_path / "chunks",
        "chromadb_dir": tmp_path / "chromadb",
        "analysis_dir": tmp_path / "financial_analysis",
    }
    for path in dirs.values():
        path.mkdir(parents=True, exist_ok=True)

    reset_chromadb_clients()
    monkeypatch.setattr(settings, "upload_dir", dirs["upload_dir"])
    monkeypatch.setattr(settings, "metadata_dir", dirs["metadata_dir"])
    monkeypatch.setattr(settings, "extracted_text_dir", dirs["extracted_dir"])
    monkeypatch.setattr(settings, "chunks_dir", dirs["chunks_dir"])
    monkeypatch.setattr(settings, "chromadb_dir", dirs["chromadb_dir"])
    monkeypatch.setattr(settings, "financial_analysis_dir", dirs["analysis_dir"])
    yield dirs
    reset_chromadb_clients()


def test_list_reports_and_get_summary(status_dirs: dict[str, Path]) -> None:
    empty_resp = client.get("/api/v1/reports")
    assert empty_resp.status_code == 200
    assert empty_resp.json() == []

    # Upload a minimal valid PDF
    upload = client.post(
        "/api/v1/reports/upload",
        files={"file": ("demo_fy26.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf")},
    )
    assert upload.status_code == 201
    report_id = upload.json()["report_id"]

    # Add synthetic extraction JSON
    (status_dirs["extracted_dir"] / f"{report_id}.json").write_text(
        json.dumps(
            {
                "report_id": report_id,
                "filename": "demo_fy26.pdf",
                "extracted_at": "2026-12-23T12:00:00+00:00",
                "extraction_status": "completed",
                "is_potentially_scanned": False,
                "pdf_metadata": {"title": "Demo FY26"},
                "statistics": {
                    "total_pages": 1,
                    "pages_with_text": 1,
                    "pages_without_text": 0,
                    "usable_text_pages": 1,
                    "low_text_pages": 0,
                    "usable_text_percentage": 100.0,
                    "total_characters": 42,
                },
                "pages": [
                    {
                        "page_number": 1,
                        "extracted_text": "Demo FY26 Annual Report sample text line.",
                        "character_count": 41,
                        "has_text": True,
                        "has_very_little_text": False,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    listed = client.get("/api/v1/reports")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["report_id"] == report_id
    assert listed.json()[0]["filename"] == "demo_fy26.pdf"
    assert listed.json()[0]["is_extracted"] is True
    assert listed.json()[0]["total_pages"] == 1

    single = client.get(f"/api/v1/reports/{report_id}")
    assert single.status_code == 200
    assert single.json()["report_id"] == report_id

    extracted = client.get(f"/api/v1/reports/{report_id}/extracted-text")
    assert extracted.status_code == 200
    assert extracted.json()["page_details"][0]["page_number"] == 1

    missing = client.get("/api/v1/reports/does-not-exist")
    assert missing.status_code == 404


def test_cors_header_allows_vite_origin() -> None:
    resp = client.options(
        "/api/v1/reports",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
