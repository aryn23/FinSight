from typing import Literal

from pydantic import BaseModel, Field

ExtractionStatus = Literal[
    "completed",
    "partially_extracted",
    "scanned_or_image_based",
    "extraction_failed",
]


class HealthResponse(BaseModel):
    """Response model for the health check endpoint."""

    status: str = "healthy"
    app: str = "FinSight"


class ReportUploadResponse(BaseModel):
    """Response model returned after a successful PDF upload."""

    success: bool = True
    message: str
    report_id: str
    filename: str
    status: str = "uploaded"


class PageExtractionDetail(BaseModel):
    """Extracted text and stats for a single PDF page (1-indexed)."""

    page_number: int
    extracted_text: str
    character_count: int
    has_text: bool
    has_very_little_text: bool = False


class ReportExtractionResponse(BaseModel):
    """Response model returned after extracting text from an uploaded PDF."""

    success: bool = True
    report_id: str
    filename: str
    extraction_status: ExtractionStatus
    total_pages: int
    pages_with_text: int
    pages_without_text: int
    usable_text_pages: int
    low_text_pages: int
    usable_text_percentage: float
    is_potentially_scanned: bool
    total_characters: int
    pdf_metadata: dict[str, str] = Field(default_factory=dict)
    extracted_at: str
    cached: bool = False
    page_details: list[PageExtractionDetail]


class TextChunk(BaseModel):
    """A single preprocessed text chunk ready for future embedding/indexing."""

    chunk_id: str
    report_id: str
    filename: str
    chunk_index: int
    text: str
    page_numbers: list[int]
    character_count: int


class ChunkingStatistics(BaseModel):
    """Summary statistics describing generated chunks for a report."""

    total_chunks: int
    total_characters: int
    average_chunk_size: float
    min_chunk_characters: int
    max_chunk_characters: int


class ReportChunkingResponse(BaseModel):
    """Response model returned after chunking an extracted annual report."""

    success: bool = True
    report_id: str
    filename: str
    extraction_status: ExtractionStatus
    total_chunks: int
    total_characters: int
    average_chunk_size: float
    chunk_size: int
    chunk_overlap: int
    min_chunk_size: int
    statistics: ChunkingStatistics
    chunked_at: str
    cached: bool = False
    chunks: list[TextChunk]


class ReportIndexResponse(BaseModel):
    """Response model returned after embedding and indexing a report's chunks."""

    success: bool = True
    report_id: str
    total_chunks: int
    indexed_chunks: int
    collection: str
    embedding_model: str
    embedding_dimension: int
    status: str = "indexed"


class SearchRequest(BaseModel):
    """Request payload for semantic similarity search over indexed reports."""

    query: str = Field(..., min_length=1, description="Natural-language search query.")
    report_id: str | None = Field(
        default=None,
        description="Optional report ID to restrict search to a single report.",
    )
    top_k: int = Field(
        default=5,
        ge=1,
        le=50,
        description="Maximum number of matching chunks to return.",
    )


class SearchResultItem(BaseModel):
    """A single retrieved chunk returned from semantic similarity search."""

    chunk_id: str
    report_id: str
    filename: str
    chunk_index: int
    text: str
    page_numbers: list[int]
    similarity_score: float
    distance: float


class SearchResponse(BaseModel):
    """Response payload containing ranked semantic search matches."""

    success: bool = True
    query: str
    report_id: str | None = None
    top_k: int
    total_results: int
    collection: str
    results: list[SearchResultItem]


ChatStatus = Literal["answered", "insufficient_context"]


class SourceCitation(BaseModel):
    """Supporting source citation referencing an actual retrieved chunk."""

    report_id: str
    filename: str
    chunk_id: str
    page_numbers: list[int]
    supporting_excerpt: str
    similarity_score: float


class ChatRequest(BaseModel):
    """Request payload for asking a question against uploaded annual reports."""

    question: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Natural-language question about the annual report(s).",
    )
    report_id: str | None = Field(
        default=None,
        description="Optional report ID to restrict retrieval to a single report.",
    )
    top_k: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Maximum number of candidate chunks to retrieve.",
    )


class ChatResponse(BaseModel):
    """Grounded AI answer paired with supporting annual report citations."""

    success: bool = True
    question: str
    answer: str
    sources: list[SourceCitation] = Field(default_factory=list)
    status: ChatStatus
    report_id: str | None = None
    model: str | None = None


StatementScope = Literal["consolidated", "standalone", "unspecified"]
PeriodType = Literal["annual", "quarterly", "unspecified"]


class MetricProvenance(BaseModel):
    """Exact source provenance attached to extracted metrics and ratio inputs."""

    metric_name: str
    value: float
    currency: str | None = None
    unit: str | None = None
    financial_year: str | None = None
    page_number: int
    extraction_confidence: float = Field(..., ge=0.0, le=1.0)
    source_evidence: str
    statement_scope: StatementScope = "unspecified"
    period_type: PeriodType = "unspecified"


class FinancialMetric(BaseModel):
    """A single deterministically extracted financial metric with provenance."""

    metric_name: str
    label: str
    value: float
    raw_value: str
    currency: str | None = None
    unit: str | None = None
    financial_year: str | None = None
    page_number: int
    statement_scope: StatementScope = "unspecified"
    period_type: PeriodType = "unspecified"
    extraction_confidence: float = Field(..., ge=0.0, le=1.0)
    source_evidence: str
    method: Literal["deterministic", "llm_assisted"] = "deterministic"


class FinancialRatio(BaseModel):
    """Calculated financial ratio with formula, unrounded value, and inputs."""

    ratio_name: str
    label: str
    value: float | None = None
    raw_value: float | None = None
    unit: Literal["percent", "ratio", "times"]
    formula: str
    financial_year: str | None = None
    statement_scope: StatementScope = "unspecified"
    period_type: PeriodType = "unspecified"
    status: Literal["calculated", "unavailable"]
    reason: str | None = None
    requires_average_balance: bool = False
    average_balance_note: str | None = None
    inputs: list[MetricProvenance] = Field(default_factory=list)


class TrendPoint(BaseModel):
    """A single period point in a financial metric or ratio trend series."""

    financial_year: str
    value: float
    change_from_previous: float | None = None
    percent_change_from_previous: float | None = None
    direction: Literal["increase", "decrease", "unchanged", "baseline"]
    page_number: int | None = None
    source_evidence: str | None = None


class FinancialTrend(BaseModel):
    """Multi-year factual trend summary without predictions or advice."""

    trend_key: str
    label: str
    category: Literal[
        "revenue",
        "profit",
        "margin",
        "assets_liabilities",
        "debt",
        "cash_flow",
    ]
    statement_scope: StatementScope = "unspecified"
    period_type: PeriodType = "unspecified"
    currency: str | None = None
    unit: str | None = None
    overall_direction: Literal[
        "increasing",
        "decreasing",
        "mixed",
        "flat",
        "insufficient_data",
    ]
    data_points: list[TrendPoint] = Field(default_factory=list)
    summary: str


class FinancialAnalysisResponse(BaseModel):
    """Structured financial metrics, ratios, trends, and caveats for a report."""

    success: bool = True
    report_id: str
    filename: str
    company_name: str | None = None
    statement_scope: StatementScope = "unspecified"
    period_type: PeriodType = "unspecified"
    financial_years: list[str] = Field(default_factory=list)
    analyzed_at: str
    cached: bool = False
    metrics: list[FinancialMetric] = Field(default_factory=list)
    missing_metrics: list[str] = Field(default_factory=list)
    ambiguous_findings: list[str] = Field(default_factory=list)
    ratios: list[FinancialRatio] = Field(default_factory=list)
    trends: list[FinancialTrend] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class MetricComparisonEntry(BaseModel):
    """One report's value inside a cross-report comparison series."""

    report_id: str
    filename: str
    financial_year: str
    value: float
    currency: str | None = None
    unit: str | None = None
    page_number: int | None = None
    extraction_confidence: float | None = None
    source_evidence: str | None = None


class MetricComparisonSeries(BaseModel):
    """Cross-report comparison for a single compatible metric or ratio."""

    metric_name: str
    label: str
    currency: str | None = None
    unit: str | None = None
    entries: list[MetricComparisonEntry] = Field(default_factory=list)
    absolute_change: float | None = None
    percent_change: float | None = None
    direction: Literal["increase", "decrease", "unchanged", "insufficient_data"]


class FinancialComparisonResponse(BaseModel):
    """Comparison of compatible metrics and ratios across multiple reports."""

    success: bool = True
    company_name: str | None = None
    statement_scope: StatementScope
    period_type: PeriodType
    report_ids: list[str]
    financial_years: list[str]
    compared_metrics: list[MetricComparisonSeries] = Field(default_factory=list)
    compared_ratios: list[MetricComparisonSeries] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ReportSummary(BaseModel):
    """Real on-disk processing status and metadata summary for an uploaded report."""

    report_id: str
    filename: str
    file_size_bytes: int
    uploaded_at: str
    company_name: str | None = None
    statement_scope: StatementScope = "unspecified"
    period_type: PeriodType = "unspecified"
    financial_years: list[str] = Field(default_factory=list)
    is_extracted: bool = False
    extraction_status: ExtractionStatus | None = None
    total_pages: int | None = None
    is_potentially_scanned: bool = False
    is_chunked: bool = False
    total_chunks: int = 0
    is_indexed: bool = False
    indexed_chunks: int = 0
    is_analyzed: bool = False
    analyzed_at: str | None = None
    metrics_count: int = 0
