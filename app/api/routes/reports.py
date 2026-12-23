from fastapi import APIRouter, File, Query, UploadFile, status

from app.schemas.report import (
    FinancialAnalysisResponse,
    FinancialComparisonResponse,
    PeriodType,
    ReportChunkingResponse,
    ReportExtractionResponse,
    ReportIndexResponse,
    ReportSummary,
    ReportUploadResponse,
    StatementScope,
)
from app.services.file_service import save_annual_report
from app.services.financial_analysis_service import (
    analyze_report,
    compare_reports,
    get_saved_analysis,
)
from app.services.pdf_extraction_service import extract_and_save_report
from app.services.report_status_service import (
    get_report_summary,
    get_saved_extraction,
    list_reports,
)
from app.services.text_chunking_service import chunk_and_save_report
from app.services.vector_database_service import index_report

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get(
    "",
    response_model=list[ReportSummary],
    status_code=status.HTTP_200_OK,
    summary="List all uploaded annual reports and their processing status",
)
def get_all_reports() -> list[ReportSummary]:
    """Return real on-disk summaries for all uploaded annual reports."""
    return list_reports()


@router.post(
    "/upload",
    response_model=ReportUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload an annual report PDF",
)
async def upload_report(file: UploadFile = File(...)) -> ReportUploadResponse:
    """Accept, validate, and store an uploaded annual report PDF."""
    report_id, sanitized_filename = await save_annual_report(file)

    return ReportUploadResponse(
        success=True,
        message="Annual report uploaded successfully",
        report_id=report_id,
        filename=sanitized_filename,
        status="uploaded",
    )


@router.post(
    "/{report_id}/extract",
    response_model=ReportExtractionResponse,
    status_code=status.HTTP_200_OK,
    summary="Extract text from an uploaded annual report PDF",
)
def extract_report(
    report_id: str,
    reextract: bool = Query(
        default=False,
        description="Set to true to re-run extraction even if saved JSON exists.",
    ),
) -> ReportExtractionResponse:
    """Extract page-wise text from an uploaded PDF and save results as JSON."""
    return extract_and_save_report(report_id=report_id, reextract=reextract)


@router.post(
    "/{report_id}/chunk",
    response_model=ReportChunkingResponse,
    status_code=status.HTTP_200_OK,
    summary="Preprocess and chunk previously extracted report text",
)
def chunk_report(
    report_id: str,
    rechunk: bool = Query(
        default=False,
        description="Set to true to re-run chunking even if saved JSON exists.",
    ),
    chunk_size: int | None = Query(
        default=None,
        gt=0,
        description="Optional override for target chunk size in characters.",
    ),
    chunk_overlap: int | None = Query(
        default=None,
        ge=0,
        description="Optional override for chunk overlap in characters.",
    ),
    min_chunk_size: int | None = Query(
        default=None,
        ge=0,
        description="Optional override for minimum chunk size in characters.",
    ),
) -> ReportChunkingResponse:
    """Preprocess extracted text into overlapping chunks and save as JSON."""
    return chunk_and_save_report(
        report_id=report_id,
        rechunk=rechunk,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        min_chunk_size=min_chunk_size,
    )


@router.post(
    "/{report_id}/index",
    response_model=ReportIndexResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate embeddings and index report chunks in ChromaDB",
)
def index_report_chunks(report_id: str) -> ReportIndexResponse:
    """Embed previously chunked text locally and store vectors in ChromaDB."""
    return index_report(report_id=report_id)


@router.get(
    "/compare",
    response_model=FinancialComparisonResponse,
    status_code=status.HTTP_200_OK,
    summary="Compare compatible financial metrics and ratios across reports",
)
def compare_financial_reports(
    report_ids: list[str] = Query(
        ...,
        description="Two or more report IDs (repeat param or comma-separated).",
    ),
    statement_scope: StatementScope | None = Query(
        default=None,
        description="Optional scope filter: consolidated or standalone.",
    ),
    period_type: PeriodType | None = Query(
        default=None,
        description="Optional period filter: annual or quarterly.",
    ),
) -> FinancialComparisonResponse:
    """Compare compatible metrics and ratios across multiple analyzed reports."""
    expanded_ids: list[str] = []
    for raw in report_ids:
        expanded_ids.extend(part.strip() for part in raw.split(",") if part.strip())
    return compare_reports(
        report_ids=expanded_ids,
        statement_scope=statement_scope,
        period_type=period_type,
    )


@router.post(
    "/{report_id}/financial-analysis",
    response_model=FinancialAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Extract financial metrics, compute ratios, and analyze trends",
)
def run_financial_analysis(
    report_id: str,
    company_name: str | None = Query(
        default=None,
        description="Optional explicit company name to store for cross-report comparison.",
    ),
    statement_scope: StatementScope | None = Query(
        default=None,
        description="Optional filter to analyze consolidated or standalone metrics only.",
    ),
    reanalyze: bool = Query(
        default=False,
        description="Set to true to re-run analysis even if saved JSON exists.",
    ),
) -> FinancialAnalysisResponse:
    """Run deterministic financial extraction, ratio calculations, and trend analysis."""
    return analyze_report(
        report_id=report_id,
        company_name=company_name,
        statement_scope_filter=statement_scope,
        reanalyze=reanalyze,
    )


@router.get(
    "/{report_id}/financial-analysis",
    response_model=FinancialAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve previously generated financial analysis for a report",
)
def fetch_financial_analysis(report_id: str) -> FinancialAnalysisResponse:
    """Return the saved financial analysis JSON for a report ID."""
    return get_saved_analysis(report_id=report_id)


@router.get(
    "/{report_id}/extracted-text",
    response_model=ReportExtractionResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve previously extracted page-wise text for a report",
)
def fetch_extracted_text(report_id: str) -> ReportExtractionResponse:
    """Return saved Phase 4 extraction JSON without re-running PyMuPDF."""
    return get_saved_extraction(report_id=report_id)


@router.get(
    "/{report_id}",
    response_model=ReportSummary,
    status_code=status.HTTP_200_OK,
    summary="Get processing status and metadata summary for a single report",
)
def fetch_report_summary(report_id: str) -> ReportSummary:
    """Return real on-disk processing status and metadata for one report ID."""
    return get_report_summary(report_id=report_id)
