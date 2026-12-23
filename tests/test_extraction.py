import json
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app import app
from app.core.config import settings

client = TestClient(app)


def _build_pdf_bytes(
    pages_text: list[str],
    metadata: dict[str, str] | None = None,
    password: str | None = None,
) -> bytes:
    """Create an in-memory PDF with one page per entry in ``pages_text``."""
    doc = pymupdf.open()
    for text in pages_text:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    if metadata:
        doc.set_metadata(metadata)
    save_kwargs: dict[str, object] = {}
    if password:
        save_kwargs["encryption"] = pymupdf.PDF_ENCRYPT_AES_256
        save_kwargs["user_pw"] = password
        save_kwargs["owner_pw"] = password
    data = doc.tobytes(**save_kwargs)
    doc.close()
    return data


def _upload_pdf(pdf_bytes: bytes, filename: str = "annual_report.pdf") -> str:
    """Upload a PDF through the API and return its generated report_id."""
    response = client.post(
        "/api/v1/reports/upload",
        files={"file": (filename, pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 201
    return response.json()["report_id"]


@pytest.fixture()
def temp_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Isolate uploads, metadata, and extracted JSON files inside tmp_path."""
    upload_dir = tmp_path / "annual_reports"
    metadata_dir = tmp_path / "report_metadata"
    extracted_dir = tmp_path / "extracted_text"
    for directory in (upload_dir, metadata_dir, extracted_dir):
        directory.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    monkeypatch.setattr(settings, "metadata_dir", metadata_dir)
    monkeypatch.setattr(settings, "extracted_text_dir", extracted_dir)
    return {
        "upload_dir": upload_dir,
        "metadata_dir": metadata_dir,
        "extracted_dir": extracted_dir,
    }


def test_extract_single_page_pdf_and_save_json(temp_dirs: dict[str, Path]) -> None:
    text = "FinSight Annual Report 2026: Revenue increased by 18 percent year over year."
    pdf_bytes = _build_pdf_bytes([text], metadata={"title": "Annual Report 2026", "author": "Acme Corp"})
    report_id = _upload_pdf(pdf_bytes, filename="acme_2026.pdf")

    response = client.post(f"/api/v1/reports/{report_id}/extract")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["report_id"] == report_id
    assert data["filename"] == "acme_2026.pdf"
    assert data["extraction_status"] == "completed"
    assert data["total_pages"] == 1
    assert data["pages_with_text"] == 1
    assert data["pages_without_text"] == 0
    assert data["usable_text_pages"] == 1
    assert data["low_text_pages"] == 0
    assert data["usable_text_percentage"] == 100.0
    assert data["is_potentially_scanned"] is False
    assert data["cached"] is False
    assert data["pdf_metadata"]["title"] == "Annual Report 2026"
    assert data["pdf_metadata"]["author"] == "Acme Corp"

    page = data["page_details"][0]
    assert page["page_number"] == 1
    assert page["has_text"] is True
    assert page["character_count"] == len(page["extracted_text"])
    assert data["total_characters"] == page["character_count"]
    assert "Revenue increased by 18 percent" in page["extracted_text"]

    # Ensure internal filesystem paths are not exposed
    serialized = json.dumps(data)
    assert str(temp_dirs["upload_dir"]) not in serialized
    assert str(temp_dirs["extracted_dir"]) not in serialized

    # Verify JSON saved on disk
    saved_json_path = temp_dirs["extracted_dir"] / f"{report_id}.json"
    assert saved_json_path.is_file()
    saved = json.loads(saved_json_path.read_text(encoding="utf-8"))
    assert saved["report_id"] == report_id
    assert saved["filename"] == "acme_2026.pdf"
    assert saved["extracted_at"]
    assert saved["statistics"]["total_pages"] == 1
    assert saved["statistics"]["total_characters"] == data["total_characters"]
    assert len(saved["pages"]) == 1
    assert saved["pages"][0]["page_number"] == 1


def test_extract_multipage_pdf_preserves_page_numbers_and_counts(
    temp_dirs: dict[str, Path],
) -> None:
    pages = [
        "Page one executive summary discussing strong revenue growth and profit margins.",
        "Page two balance sheet overview covering total assets, liabilities, and equity.",
        "Page three cash flow statement detailing operating and investing activities.",
    ]
    report_id = _upload_pdf(_build_pdf_bytes(pages), filename="multi_page.pdf")

    response = client.post(f"/api/v1/reports/{report_id}/extract")

    assert response.status_code == 200
    data = response.json()
    assert data["extraction_status"] == "completed"
    assert data["total_pages"] == 3
    assert data["pages_with_text"] == 3
    assert data["pages_without_text"] == 0
    assert [p["page_number"] for p in data["page_details"]] == [1, 2, 3]
    assert sum(p["character_count"] for p in data["page_details"]) == data["total_characters"]
    assert "Page one" in data["page_details"][0]["extracted_text"]
    assert "Page two" in data["page_details"][1]["extracted_text"]
    assert "Page three" in data["page_details"][2]["extracted_text"]


def test_extract_partially_extracted_pdf(temp_dirs: dict[str, Path]) -> None:
    pages = [
        "Page one contains substantial financial performance disclosures and analysis.",
        "Page two includes detailed risk factors and management discussion content.",
        "",  # blank / image-only page
    ]
    report_id = _upload_pdf(_build_pdf_bytes(pages), filename="partial.pdf")

    response = client.post(f"/api/v1/reports/{report_id}/extract")

    assert response.status_code == 200
    data = response.json()
    assert data["extraction_status"] == "partially_extracted"
    assert data["total_pages"] == 3
    assert data["pages_with_text"] == 2
    assert data["pages_without_text"] == 1
    assert data["usable_text_pages"] == 2
    assert data["is_potentially_scanned"] is False
    assert data["page_details"][2]["page_number"] == 3
    assert data["page_details"][2]["has_text"] is False
    assert data["page_details"][2]["character_count"] == 0


def test_extract_pdf_with_no_extractable_text_flags_scanned(
    temp_dirs: dict[str, Path],
) -> None:
    report_id = _upload_pdf(_build_pdf_bytes(["", ""]), filename="scanned_like.pdf")

    response = client.post(f"/api/v1/reports/{report_id}/extract")

    assert response.status_code == 200
    data = response.json()
    assert data["extraction_status"] == "scanned_or_image_based"
    assert data["is_potentially_scanned"] is True
    assert data["total_pages"] == 2
    assert data["pages_with_text"] == 0
    assert data["pages_without_text"] == 2
    assert data["usable_text_pages"] == 0
    assert data["usable_text_percentage"] == 0.0
    assert data["total_characters"] == 0


def test_extract_pdf_with_very_little_text_marks_low_text_page(
    temp_dirs: dict[str, Path],
) -> None:
    report_id = _upload_pdf(_build_pdf_bytes(["12"]), filename="tiny_text.pdf")

    response = client.post(f"/api/v1/reports/{report_id}/extract")

    assert response.status_code == 200
    data = response.json()
    assert data["extraction_status"] == "scanned_or_image_based"
    assert data["pages_with_text"] == 1
    assert data["usable_text_pages"] == 0
    assert data["low_text_pages"] == 1
    assert data["page_details"][0]["has_very_little_text"] is True


def test_extract_corrupted_pdf_returns_422_and_does_not_save_json(
    temp_dirs: dict[str, Path],
) -> None:
    corrupted_bytes = b"%PDF-1.4\nthis is corrupted garbage content\n"
    report_id = _upload_pdf(corrupted_bytes, filename="corrupted.pdf")

    response = client.post(f"/api/v1/reports/{report_id}/extract")

    assert response.status_code == 422
    assert "corrupted" in response.json()["detail"].lower()
    assert not (temp_dirs["extracted_dir"] / f"{report_id}.json").exists()


def test_extract_empty_zero_page_pdf_returns_422(temp_dirs: dict[str, Path]) -> None:
    # Write a minimal PDF header with no pages directly into temp upload dir
    report_id = "empty-zero-page-report"
    pdf_path = temp_dirs["upload_dir"] / f"{report_id}.pdf"
    pdf_path.write_bytes(
        b"%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\n%%EOF\n"
    )

    response = client.post(f"/api/v1/reports/{report_id}/extract")

    assert response.status_code == 422
    assert not (temp_dirs["extracted_dir"] / f"{report_id}.json").exists()


def test_extract_password_protected_pdf_returns_422(
    temp_dirs: dict[str, Path],
) -> None:
    pdf_bytes = _build_pdf_bytes(
        ["Confidential annual report financial figures."],
        password="secret",
    )
    report_id = _upload_pdf(pdf_bytes, filename="protected.pdf")

    response = client.post(f"/api/v1/reports/{report_id}/extract")

    assert response.status_code == 422
    assert "password-protected" in response.json()["detail"].lower()
    assert not (temp_dirs["extracted_dir"] / f"{report_id}.json").exists()


def test_extract_nonexistent_report_id_returns_404(temp_dirs: dict[str, Path]) -> None:
    response = client.post("/api/v1/reports/nonexistent-report-id/extract")

    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_extract_uses_cache_unless_reextract_requested(
    temp_dirs: dict[str, Path],
) -> None:
    report_id = _upload_pdf(
        _build_pdf_bytes(["Annual report cached extraction verification content."]),
        filename="cache_test.pdf",
    )

    first = client.post(f"/api/v1/reports/{report_id}/extract")
    assert first.status_code == 200
    assert first.json()["cached"] is False

    second = client.post(f"/api/v1/reports/{report_id}/extract")
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert second.json()["extracted_at"] == first.json()["extracted_at"]

    third = client.post(f"/api/v1/reports/{report_id}/extract?reextract=true")
    assert third.status_code == 200
    assert third.json()["cached"] is False
