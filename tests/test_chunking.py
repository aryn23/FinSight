import json
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app import app
from app.core.config import settings
from app.services.text_chunking_service import chunk_preprocessed_pages
from app.services.text_preprocessing_service import preprocess_text

client = TestClient(app)


def _build_pdf_bytes(pages_text: list[str]) -> bytes:
    """Create an in-memory PDF with one page per text entry."""
    doc = pymupdf.open()
    for text in pages_text:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _write_extraction_json(
    extracted_dir: Path,
    report_id: str,
    filename: str,
    pages: list[tuple[int, str]],
    extraction_status: str = "completed",
) -> Path:
    """Write a synthetic Phase 4 extraction JSON file for isolated testing."""
    payload = {
        "report_id": report_id,
        "filename": filename,
        "extracted_at": "2026-12-23T10:00:00+00:00",
        "extraction_status": extraction_status,
        "is_potentially_scanned": extraction_status == "scanned_or_image_based",
        "pdf_metadata": {},
        "statistics": {
            "total_pages": len(pages),
            "pages_with_text": sum(1 for _, t in pages if t.strip()),
            "pages_without_text": sum(1 for _, t in pages if not t.strip()),
            "usable_text_pages": sum(1 for _, t in pages if len(t.strip()) >= 20),
            "low_text_pages": sum(1 for _, t in pages if 0 < len(t.strip()) < 20),
            "usable_text_percentage": 100.0,
            "total_characters": sum(len(t) for _, t in pages),
        },
        "pages": [
            {
                "page_number": num,
                "extracted_text": text,
                "character_count": len(text),
                "has_text": bool(text.strip()),
                "has_very_little_text": 0 < len(text.strip()) < 20,
            }
            for num, text in pages
        ],
    }
    path = extracted_dir / f"{report_id}.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


@pytest.fixture()
def temp_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Redirect all storage dirs to isolated temporary folders."""
    dirs = {
        "upload_dir": tmp_path / "annual_reports",
        "metadata_dir": tmp_path / "report_metadata",
        "extracted_dir": tmp_path / "extracted_text",
        "chunks_dir": tmp_path / "chunks",
    }
    for path in dirs.values():
        path.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(settings, "upload_dir", dirs["upload_dir"])
    monkeypatch.setattr(settings, "metadata_dir", dirs["metadata_dir"])
    monkeypatch.setattr(settings, "extracted_text_dir", dirs["extracted_dir"])
    monkeypatch.setattr(settings, "chunks_dir", dirs["chunks_dir"])
    return dirs


def test_preprocess_normalizes_whitespace_and_control_chars() -> None:
    raw = "Revenue   summary\t\t2026\r\n\r\n\r\n\x00\x07\u200bNet profit   grew.\r\n   "
    cleaned = preprocess_text(raw)
    assert cleaned == "Revenue summary 2026\n\nNet profit grew."


def test_preprocess_preserves_financial_figures_and_currency_symbols() -> None:
    raw = (
        "Acme Corp. FY2025-26 (ended 2026-03-31): Revenue ₹1,250.75 Cr (+18.5%), "
        "USD equivalent $150.25M, Operating loss -$12.40M, Net margin -4.2%, "
        "EUR €8.50M, GBP £6.20M, Debt reduction (₹45.00 Cr)."
    )
    cleaned = preprocess_text(raw)
    for token in (
        "Acme Corp.",
        "FY2025-26",
        "2026-03-31",
        "₹1,250.75",
        "+18.5%",
        "$150.25M",
        "-$12.40M",
        "-4.2%",
        "€8.50M",
        "£6.20M",
        "(₹45.00 Cr)",
    ):
        assert token in cleaned


def test_chunk_respects_paragraph_boundaries_and_config() -> None:
    p1 = "First paragraph covers revenue performance. " * 6  # ~264 chars
    p2 = "Second paragraph explains operating expenses. " * 6  # ~276 chars
    p3 = "Third paragraph reviews cash flow highlights. " * 6  # ~276 chars
    page_text = f"{p1.strip()}\n\n{p2.strip()}\n\n{p3.strip()}"

    chunks = chunk_preprocessed_pages(
        preprocessed_pages=[(1, page_text)],
        report_id="rep-para",
        filename="report.pdf",
        chunk_size=600,
        chunk_overlap=100,
        min_chunk_size=100,
    )

    assert len(chunks) == 2
    assert chunks[0].chunk_index == 0
    assert chunks[1].chunk_index == 1
    assert "First paragraph" in chunks[0].text
    assert "Second paragraph" in chunks[0].text
    assert "Third paragraph" in chunks[1].text
    assert all(c.character_count == len(c.text) for c in chunks)
    assert all(c.character_count <= 600 for c in chunks)
    assert all(c.page_numbers == [1] for c in chunks)


def test_chunk_splits_oversized_paragraph_at_sentence_boundaries() -> None:
    sentences = [
        f"Sentence {i} reports Acme Corp. revenue rose by 12.{i}% to $1.{i}B in Q{(i % 4) + 1}."
        for i in range(1, 12)
    ]
    huge_paragraph = " ".join(sentences)

    chunks = chunk_preprocessed_pages(
        preprocessed_pages=[(1, huge_paragraph)],
        report_id="rep-sent",
        filename="long.pdf",
        chunk_size=300,
        chunk_overlap=80,
        min_chunk_size=50,
    )

    assert len(chunks) > 2
    for chunk in chunks:
        assert chunk.text.strip() != ""
        # Chunks should not cut mid-decimal number or mid-sentence where avoidable
        assert chunk.text.endswith(".")


def test_chunk_overlap_and_uniqueness() -> None:
    sentences = [
        f"Section {i} details capital expenditure of ₹{100 + i}.50 Cr for factory expansion."
        for i in range(1, 10)
    ]
    page_text = "\n\n".join(sentences)

    chunks = chunk_preprocessed_pages(
        preprocessed_pages=[(1, page_text)],
        report_id="rep-overlap",
        filename="overlap.pdf",
        chunk_size=260,
        chunk_overlap=90,
        min_chunk_size=50,
    )

    assert len(chunks) >= 3
    # Consecutive chunks should share at least one overlapping sentence/segment
    for i in range(len(chunks) - 1):
        current_tail = chunks[i].text.split("\n\n")[-1]
        assert current_tail in chunks[i + 1].text

    chunk_ids = [c.chunk_id for c in chunks]
    assert len(chunk_ids) == len(set(chunk_ids))

    chunk_texts = [c.text for c in chunks]
    assert len(chunk_texts) == len(set(chunk_texts))


def test_multipage_chunk_metadata_preserves_all_page_numbers() -> None:
    page1 = "Page one summary: total revenue grew strongly across domestic markets. " * 4
    page2 = "Page two analysis: operating margin expanded due to efficiency gains. " * 4

    chunks = chunk_preprocessed_pages(
        preprocessed_pages=[(1, page1.strip()), (2, page2.strip())],
        report_id="rep-multi",
        filename="multi.pdf",
        chunk_size=1000,
        chunk_overlap=150,
        min_chunk_size=200,
    )

    assert len(chunks) == 1
    assert chunks[0].page_numbers == [1, 2]
    assert "Page one summary" in chunks[0].text
    assert "Page two analysis" in chunks[0].text


def test_chunk_api_saves_json_and_supports_cache_and_rechunk(
    temp_dirs: dict[str, Path],
) -> None:
    report_id = "report-json-001"
    p1 = "Financial overview paragraph describing revenue and EBITDA growth. " * 5
    p2 = "Risk factors paragraph detailing currency volatility and supply chains. " * 5
    _write_extraction_json(
        temp_dirs["extracted_dir"],
        report_id=report_id,
        filename="fy26_annual.pdf",
        pages=[(1, p1), (2, p2)],
    )

    first = client.post(f"/api/v1/reports/{report_id}/chunk")
    assert first.status_code == 200
    data = first.json()
    assert data["success"] is True
    assert data["report_id"] == report_id
    assert data["filename"] == "fy26_annual.pdf"
    assert data["chunk_size"] == 1000
    assert data["chunk_overlap"] == 150
    assert data["min_chunk_size"] == 200
    assert data["total_chunks"] == len(data["chunks"])
    assert data["total_characters"] == sum(c["character_count"] for c in data["chunks"])
    assert data["cached"] is False

    # Verify JSON persisted to disk
    chunks_file = temp_dirs["chunks_dir"] / f"{report_id}.json"
    assert chunks_file.is_file()
    saved = json.loads(chunks_file.read_text(encoding="utf-8"))
    assert saved["report_id"] == report_id
    assert saved["chunking_config"] == {
        "chunk_size": 1000,
        "chunk_overlap": 150,
        "min_chunk_size": 200,
    }
    assert saved["statistics"]["total_chunks"] == data["total_chunks"]
    assert len(saved["chunks"]) == data["total_chunks"]

    # Second call uses cache
    second = client.post(f"/api/v1/reports/{report_id}/chunk")
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert second.json()["chunked_at"] == data["chunked_at"]

    # Explicit rechunk regenerates chunks
    third = client.post(f"/api/v1/reports/{report_id}/chunk?rechunk=true")
    assert third.status_code == 200
    assert third.json()["cached"] is False


def test_chunk_api_accepts_custom_parameters_and_rejects_invalid(
    temp_dirs: dict[str, Path],
) -> None:
    report_id = "report-custom-001"
    long_text = " ".join(
        f"Quarterly performance sentence {i} with ₹{i * 10}.5 Cr net sales."
        for i in range(1, 25)
    )
    _write_extraction_json(
        temp_dirs["extracted_dir"],
        report_id=report_id,
        filename="custom.pdf",
        pages=[(1, long_text)],
    )

    bad = client.post(f"/api/v1/reports/{report_id}/chunk?chunk_size=300&chunk_overlap=300")
    assert bad.status_code == 400

    good = client.post(
        f"/api/v1/reports/{report_id}/chunk?chunk_size=400&chunk_overlap=80&min_chunk_size=100"
    )
    assert good.status_code == 200
    data = good.json()
    assert data["chunk_size"] == 400
    assert data["chunk_overlap"] == 80
    assert data["min_chunk_size"] == 100
    assert data["total_chunks"] >= 3


def test_chunk_api_missing_extraction_returns_404(temp_dirs: dict[str, Path]) -> None:
    response = client.post("/api/v1/reports/missing-extraction-id/chunk")
    assert response.status_code == 404
    assert "extraction" in response.json()["detail"].lower()


def test_chunk_api_invalid_extraction_json_returns_422(
    temp_dirs: dict[str, Path],
) -> None:
    bad_path = temp_dirs["extracted_dir"] / "bad-json-id.json"
    bad_path.write_text("{not valid json", encoding="utf-8")

    response = client.post("/api/v1/reports/bad-json-id/chunk")
    assert response.status_code == 422
    assert "invalid" in response.json()["detail"].lower()


def test_chunk_api_empty_extracted_text_returns_422(
    temp_dirs: dict[str, Path],
) -> None:
    report_id = "empty-text-id"
    _write_extraction_json(
        temp_dirs["extracted_dir"],
        report_id=report_id,
        filename="blank.pdf",
        pages=[(1, ""), (2, "   \n\n  ")],
        extraction_status="scanned_or_image_based",
    )

    response = client.post(f"/api/v1/reports/{report_id}/chunk")
    assert response.status_code == 422
    assert "no usable" in response.json()["detail"].lower()
    assert not (temp_dirs["chunks_dir"] / f"{report_id}.json").exists()


def test_chunk_api_partially_extracted_report_preserves_page_numbers(
    temp_dirs: dict[str, Path],
) -> None:
    report_id = "partial-report-id"
    _write_extraction_json(
        temp_dirs["extracted_dir"],
        report_id=report_id,
        filename="partial.pdf",
        pages=[
            (1, "Page one contains valid financial commentary for investors."),
            (2, ""),
            (3, "Page three contains balance sheet highlights and debt ratios."),
        ],
        extraction_status="partially_extracted",
    )

    response = client.post(f"/api/v1/reports/{report_id}/chunk")
    assert response.status_code == 200
    data = response.json()
    assert data["extraction_status"] == "partially_extracted"
    assert data["total_chunks"] == 1
    assert data["chunks"][0]["page_numbers"] == [1, 3]


def test_end_to_end_upload_extract_and_chunk(temp_dirs: dict[str, Path]) -> None:
    pdf_bytes = _build_pdf_bytes([
        "FY2026 Highlights: Total revenue reached $2,450.5M, up 14.2% year over year.",
        "Net income was INR 1,820.0 Cr with operating margin improving to 21.8%.",
    ])
    upload = client.post(
        "/api/v1/reports/upload",
        files={"file": ("e2e_report.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload.status_code == 201
    report_id = upload.json()["report_id"]

    extract = client.post(f"/api/v1/reports/{report_id}/extract")
    assert extract.status_code == 200
    assert extract.json()["extraction_status"] == "completed"

    chunk = client.post(f"/api/v1/reports/{report_id}/chunk")
    assert chunk.status_code == 200
    data = chunk.json()
    assert data["report_id"] == report_id
    assert data["filename"] == "e2e_report.pdf"
    assert data["total_chunks"] == 1
    assert data["chunks"][0]["page_numbers"] == [1, 2]
    assert "$2,450.5M" in data["chunks"][0]["text"]
    assert "INR 1,820.0 Cr" in data["chunks"][0]["text"]
