from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import app
from app.core.config import settings

client = TestClient(app)

VALID_PDF_CONTENT = (
    b"%PDF-1.4\n"
    b"1 0 obj << /Type /Catalog >> endobj\n"
    b"%%EOF\n"
)


@pytest.fixture()
def temp_upload_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect uploads and metadata to isolated temp directories for each test."""
    upload_dir = tmp_path / "annual_reports"
    metadata_dir = tmp_path / "report_metadata"
    upload_dir.mkdir(parents=True, exist_ok=True)
    metadata_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    monkeypatch.setattr(settings, "metadata_dir", metadata_dir)
    return upload_dir


def test_health_endpoint() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "app": "FinSight"}


def test_upload_valid_pdf(temp_upload_dir: Path) -> None:
    response = client.post(
        "/api/v1/reports/upload",
        files={"file": ("company_report.pdf", VALID_PDF_CONTENT, "application/pdf")},
    )

    assert response.status_code == 201
    data = response.json()
    assert data["success"] is True
    assert data["message"] == "Annual report uploaded successfully"
    assert data["filename"] == "company_report.pdf"
    assert data["status"] == "uploaded"
    assert data["report_id"]

    stored_files = list(temp_upload_dir.glob("*.pdf"))
    assert len(stored_files) == 1
    assert stored_files[0].name == f"{data['report_id']}.pdf"
    assert stored_files[0].read_bytes() == VALID_PDF_CONTENT


def test_upload_invalid_extension(temp_upload_dir: Path) -> None:
    response = client.post(
        "/api/v1/reports/upload",
        files={"file": ("notes.txt", VALID_PDF_CONTENT, "text/plain")},
    )

    assert response.status_code == 400
    assert "extension" in response.json()["detail"].lower()
    assert list(temp_upload_dir.iterdir()) == []


def test_upload_non_pdf_content(temp_upload_dir: Path) -> None:
    response = client.post(
        "/api/v1/reports/upload",
        files={"file": ("fake.pdf", b"not actually a pdf file", "application/pdf")},
    )

    assert response.status_code == 400
    assert "not a valid pdf" in response.json()["detail"].lower()
    assert list(temp_upload_dir.iterdir()) == []


def test_upload_empty_file(temp_upload_dir: Path) -> None:
    response = client.post(
        "/api/v1/reports/upload",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )

    assert response.status_code == 400
    assert "empty" in response.json()["detail"].lower()
    assert list(temp_upload_dir.iterdir()) == []


def test_upload_exceeds_max_size(
    temp_upload_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Verify default configured limit is 50 MB, then lower for fast testing
    assert settings.max_upload_size_mb == 50
    monkeypatch.setattr(settings, "max_upload_size_mb", 1)

    oversized_pdf = VALID_PDF_CONTENT + (b"0" * (1024 * 1024))
    response = client.post(
        "/api/v1/reports/upload",
        files={"file": ("huge_report.pdf", oversized_pdf, "application/pdf")},
    )

    assert response.status_code == 413
    assert "maximum allowed size" in response.json()["detail"].lower()
    assert list(temp_upload_dir.iterdir()) == []


def test_upload_prevents_path_traversal_and_conflicts(temp_upload_dir: Path) -> None:
    first = client.post(
        "/api/v1/reports/upload",
        files={"file": ("../../evil/company_report.pdf", VALID_PDF_CONTENT, "application/pdf")},
    )
    second = client.post(
        "/api/v1/reports/upload",
        files={"file": ("..\\..\\evil\\company_report.pdf", VALID_PDF_CONTENT, "application/pdf")},
    )

    assert first.status_code == 201
    assert second.status_code == 201

    first_data = first.json()
    second_data = second.json()
    assert first_data["filename"] == "company_report.pdf"
    assert second_data["filename"] == "company_report.pdf"
    assert first_data["report_id"] != second_data["report_id"]

    stored_names = {p.name for p in temp_upload_dir.iterdir()}
    assert stored_names == {
        f"{first_data['report_id']}.pdf",
        f"{second_data['report_id']}.pdf",
    }
