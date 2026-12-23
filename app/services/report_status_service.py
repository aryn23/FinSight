import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status

from app.core.config import Settings, settings
from app.schemas.report import PageExtractionDetail, ReportExtractionResponse, ReportSummary
from app.services.file_service import get_report_filename, validate_report_id
from app.services.vector_database_service import count_indexed_chunks


def _read_json_if_exists(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _build_report_summary(pdf_path: Path, config: Settings) -> ReportSummary:
    report_id = pdf_path.stem
    stat = pdf_path.stat()
    uploaded_at = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
    filename = get_report_filename(report_id, config=config)

    extracted = _read_json_if_exists(config.resolved_extracted_text_dir / f"{report_id}.json")
    chunks = _read_json_if_exists(config.resolved_chunks_dir / f"{report_id}.json")
    analysis = _read_json_if_exists(config.resolved_financial_analysis_dir / f"{report_id}.json")

    indexed_count = 0
    try:
        indexed_count = count_indexed_chunks(report_id=report_id, config=config)
    except Exception:
        indexed_count = 0

    ext_stats = (extracted or {}).get("statistics") or {}
    chunk_stats = (chunks or {}).get("statistics") or {}

    return ReportSummary(
        report_id=report_id,
        filename=filename,
        file_size_bytes=stat.st_size,
        uploaded_at=uploaded_at,
        company_name=(analysis or {}).get("company_name"),
        statement_scope=(analysis or {}).get("statement_scope", "unspecified"),
        period_type=(analysis or {}).get("period_type", "unspecified"),
        financial_years=(analysis or {}).get("financial_years", []),
        is_extracted=extracted is not None,
        extraction_status=(extracted or {}).get("extraction_status"),
        total_pages=ext_stats.get("total_pages"),
        is_potentially_scanned=bool((extracted or {}).get("is_potentially_scanned", False)),
        is_chunked=chunks is not None,
        total_chunks=int(chunk_stats.get("total_chunks", 0)),
        is_indexed=indexed_count > 0,
        indexed_chunks=indexed_count,
        is_analyzed=analysis is not None,
        analyzed_at=(analysis or {}).get("analyzed_at"),
        metrics_count=len((analysis or {}).get("metrics", [])),
    )


def list_reports(config: Settings | None = None) -> list[ReportSummary]:
    """Return summaries for all uploaded PDF reports, newest first."""
    cfg = config or settings
    upload_dir = cfg.resolved_upload_dir.resolve()
    if not upload_dir.is_dir():
        return []

    pdf_files = sorted(
        (p for p in upload_dir.glob(f"*{cfg.allowed_extension.lower()}") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return [_build_report_summary(p, cfg) for p in pdf_files]


def get_report_summary(report_id: str, config: Settings | None = None) -> ReportSummary:
    """Return processing status and metadata summary for a single report ID."""
    cfg = config or settings
    safe_id = validate_report_id(report_id)
    upload_dir = cfg.resolved_upload_dir.resolve()
    pdf_path = (upload_dir / f"{safe_id}{cfg.allowed_extension.lower()}").resolve()

    if pdf_path.parent != upload_dir or not pdf_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Report not found.",
        )
    return _build_report_summary(pdf_path, cfg)


def get_saved_extraction(
    report_id: str,
    config: Settings | None = None,
) -> ReportExtractionResponse:
    """Return saved Phase 4 extraction JSON for a report without re-extracting."""
    cfg = config or settings
    safe_id = validate_report_id(report_id)
    extracted_dir = cfg.resolved_extracted_text_dir.resolve()
    json_path = (extracted_dir / f"{safe_id}.json").resolve()

    if json_path.parent != extracted_dir or not json_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Extracted text not found for this report. Run extraction first.",
        )

    payload = _read_json_if_exists(json_path)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Saved extraction data is invalid or corrupted.",
        )

    stats = payload["statistics"]
    return ReportExtractionResponse(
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
        page_details=[PageExtractionDetail(**p) for p in payload.get("pages", [])],
    )
