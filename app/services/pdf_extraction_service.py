import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pymupdf
from fastapi import HTTPException, status

from app.core.config import Settings, settings
from app.schemas.report import (
    ExtractionStatus,
    PageExtractionDetail,
    ReportExtractionResponse,
)
from app.services.file_service import get_report_filename, get_report_pdf_path

METADATA_KEYS = (
    "title",
    "author",
    "subject",
    "keywords",
    "creator",
    "producer",
    "creationDate",
    "modDate",
)


def _clean_pdf_metadata(raw_metadata: dict[str, Any] | None) -> dict[str, str]:
    """Keep only non-empty standard PDF metadata fields as strings."""
    if not raw_metadata:
        return {}
    cleaned: dict[str, str] = {}
    for key in METADATA_KEYS:
        value = raw_metadata.get(key)
        if value is not None and str(value).strip():
            cleaned[key] = str(value).strip()
    return cleaned


def _determine_extraction_status(
    total_pages: int,
    usable_text_pages: int,
    usable_text_percentage: float,
    low_text_ratio_threshold: float,
) -> ExtractionStatus:
    """Classify extraction outcome conservatively based on usable text coverage."""
    if total_pages == 0:
        return "extraction_failed"
    if usable_text_pages == 0 or usable_text_percentage < low_text_ratio_threshold:
        return "scanned_or_image_based"
    if usable_text_pages < total_pages:
        return "partially_extracted"
    return "completed"


def _get_extracted_json_path(report_id: str, config: Settings) -> Path:
    """Return the resolved path for a report's saved extraction JSON."""
    extracted_dir = config.resolved_extracted_text_dir.resolve()
    extracted_dir.mkdir(parents=True, exist_ok=True)
    target_path = (extracted_dir / f"{report_id}.json").resolve()
    if target_path.parent != extracted_dir:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid report ID.",
        )
    return target_path


def _load_cached_extraction(
    json_path: Path,
) -> ReportExtractionResponse | None:
    """Load an existing valid extraction JSON file, or return None if unusable."""
    if not json_path.is_file():
        return None
    try:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        stats = payload["statistics"]
        page_details = [
            PageExtractionDetail(**page) for page in payload["pages"]
        ]
        response = ReportExtractionResponse(
            success=True,
            report_id=payload["report_id"],
            filename=payload["filename"],
            extraction_status=payload["extraction_status"],
            total_pages=stats["total_pages"],
            pages_with_text=stats["pages_with_text"],
            pages_without_text=stats["pages_without_text"],
            usable_text_pages=stats["usable_text_pages"],
            low_text_pages=stats["low_text_pages"],
            usable_text_percentage=stats["usable_text_percentage"],
            is_potentially_scanned=payload["is_potentially_scanned"],
            total_characters=stats["total_characters"],
            pdf_metadata=payload.get("pdf_metadata", {}),
            extracted_at=payload["extracted_at"],
            cached=True,
            page_details=page_details,
        )
        # Never treat a saved failed extraction as a valid cached result
        if response.extraction_status == "extraction_failed":
            return None
        return response
    except Exception:
        return None


def _save_extraction_json(
    json_path: Path,
    result: ReportExtractionResponse,
) -> None:
    """Persist a successful extraction result to disk as structured JSON."""
    payload = {
        "report_id": result.report_id,
        "filename": result.filename,
        "extracted_at": result.extracted_at,
        "extraction_status": result.extraction_status,
        "is_potentially_scanned": result.is_potentially_scanned,
        "pdf_metadata": result.pdf_metadata,
        "statistics": {
            "total_pages": result.total_pages,
            "pages_with_text": result.pages_with_text,
            "pages_without_text": result.pages_without_text,
            "usable_text_pages": result.usable_text_pages,
            "low_text_pages": result.low_text_pages,
            "usable_text_percentage": result.usable_text_percentage,
            "total_characters": result.total_characters,
        },
        "pages": [page.model_dump() for page in result.page_details],
    }
    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def extract_text_from_pdf(
    pdf_path: Path,
    report_id: str,
    filename: str,
    config: Settings | None = None,
) -> ReportExtractionResponse:
    """Extract text page-by-page from a PDF using PyMuPDF.

    Preserves 1-indexed page numbers and calculates page-level and document-level
    statistics without performing OCR.
    """
    cfg = config or settings

    if not pdf_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Report PDF file not found.",
        )

    try:
        doc = pymupdf.open(pdf_path)
    except (pymupdf.FileDataError, RuntimeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Unable to read the PDF file. It may be corrupted or invalid.",
        )

    try:
        if doc.needs_pass:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="This PDF is password-protected and cannot be extracted.",
            )

        total_pages = len(doc)
        if total_pages == 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The PDF contains no pages to extract.",
            )

        pdf_metadata = _clean_pdf_metadata(doc.metadata)
        page_details: list[PageExtractionDetail] = []
        pages_with_text = 0
        pages_without_text = 0
        usable_text_pages = 0
        low_text_pages = 0
        total_characters = 0

        for page_number, page in enumerate(doc, start=1):
            raw_text = page.get_text("text") or ""
            cleaned_text = raw_text.strip()
            char_count = len(cleaned_text)
            has_text = char_count > 0
            has_very_little_text = 0 < char_count < cfg.min_usable_chars_per_page
            is_usable = char_count >= cfg.min_usable_chars_per_page

            if has_text:
                pages_with_text += 1
            else:
                pages_without_text += 1

            if is_usable:
                usable_text_pages += 1
            elif has_very_little_text:
                low_text_pages += 1

            total_characters += char_count
            page_details.append(
                PageExtractionDetail(
                    page_number=page_number,
                    extracted_text=cleaned_text,
                    character_count=char_count,
                    has_text=has_text,
                    has_very_little_text=has_very_little_text,
                )
            )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Failed to extract text from the PDF file.",
        )
    finally:
        doc.close()

    usable_text_percentage = round((usable_text_pages / total_pages) * 100.0, 2)
    extraction_status = _determine_extraction_status(
        total_pages=total_pages,
        usable_text_pages=usable_text_pages,
        usable_text_percentage=usable_text_percentage,
        low_text_ratio_threshold=cfg.low_text_ratio_threshold,
    )

    return ReportExtractionResponse(
        success=True,
        report_id=report_id,
        filename=filename,
        extraction_status=extraction_status,
        total_pages=total_pages,
        pages_with_text=pages_with_text,
        pages_without_text=pages_without_text,
        usable_text_pages=usable_text_pages,
        low_text_pages=low_text_pages,
        usable_text_percentage=usable_text_percentage,
        is_potentially_scanned=(extraction_status == "scanned_or_image_based"),
        total_characters=total_characters,
        pdf_metadata=pdf_metadata,
        extracted_at=datetime.now(timezone.utc).isoformat(),
        cached=False,
        page_details=page_details,
    )


def extract_and_save_report(
    report_id: str,
    reextract: bool = False,
    config: Settings | None = None,
) -> ReportExtractionResponse:
    """Locate an uploaded report, return cached JSON if valid, or extract and save."""
    cfg = config or settings
    pdf_path = get_report_pdf_path(report_id, config=cfg)
    json_path = _get_extracted_json_path(report_id, config=cfg)

    if not reextract:
        cached_result = _load_cached_extraction(json_path)
        if cached_result is not None:
            return cached_result

    original_filename = get_report_filename(report_id, config=cfg)
    result = extract_text_from_pdf(
        pdf_path=pdf_path,
        report_id=report_id,
        filename=original_filename,
        config=cfg,
    )

    if result.extraction_status != "extraction_failed":
        _save_extraction_json(json_path, result)

    return result
