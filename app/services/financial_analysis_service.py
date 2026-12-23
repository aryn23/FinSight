import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import HTTPException, status

from app.core.config import Settings, settings
from app.schemas.report import (
    FinancialAnalysisResponse,
    FinancialComparisonResponse,
    FinancialMetric,
    FinancialRatio,
    FinancialTrend,
    MetricComparisonEntry,
    MetricComparisonSeries,
    PeriodType,
    StatementScope,
    TrendPoint,
)
from app.services.file_service import validate_report_id
from app.services.financial_calculation_service import calculate_financial_ratios
from app.services.financial_extraction_service import (
    extract_financial_metrics_from_pages,
    financial_year_sort_key,
)

EXTRACTION_LIMITATIONS = [
    "Deterministic regex extraction targets standard line-item labels; heavily stylized or multi-column PDF tables may require manual review.",
    "No OCR is performed on scanned or image-based financial statement pages.",
    "Missing financial metrics are never assumed to be zero and are omitted from ratio calculations.",
    "Ratios that conventionally require average balances (ROE, ROA, Asset Turnover) fall back to ending balance with an explicit note when prior-year balances are unavailable.",
    "No predictive forecasts or investment recommendations are generated.",
]

TREND_SPECS: list[tuple[str, str, str, str]] = [
    # (source_type: 'metric'|'ratio', key, label, category)
    ("metric", "revenue", "Revenue Trend", "revenue"),
    ("metric", "operating_profit", "Operating Profit Trend", "profit"),
    ("metric", "net_income", "Net Profit / Income Trend", "profit"),
    ("ratio", "operating_profit_margin", "Operating Profit Margin Trend", "margin"),
    ("ratio", "net_profit_margin", "Net Profit Margin Trend", "margin"),
    ("metric", "total_assets", "Total Assets Trend", "assets_liabilities"),
    ("metric", "total_liabilities", "Total Liabilities Trend", "assets_liabilities"),
    ("metric", "total_borrowings", "Total Borrowings / Debt Trend", "debt"),
    ("metric", "operating_cash_flow", "Operating Cash Flow Trend", "cash_flow"),
    ("metric", "investing_cash_flow", "Investing Cash Flow Trend", "cash_flow"),
    ("metric", "financing_cash_flow", "Financing Cash Flow Trend", "cash_flow"),
]


def _normalize_company_name(name: str | None) -> str:
    """Normalize company names for conservative compatibility checks."""
    if not name:
        return ""
    cleaned = name.lower()
    cleaned = re.sub(r"\b(?:limited|ltd|incorporated|inc|corporation|corp|plc|llc)\b\.?", "", cleaned)
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    return " ".join(cleaned.split())


def _overall_direction(directions: list[str]) -> str:
    """Summarize directional movement across period-over-period changes."""
    changes = [d for d in directions if d != "baseline"]
    if not changes:
        return "insufficient_data"
    unique = set(changes)
    if unique == {"increase"}:
        return "increasing"
    if unique == {"decrease"}:
        return "decreasing"
    if unique == {"unchanged"}:
        return "flat"
    return "mixed"


def _build_trend_series(
    trend_key: str,
    label: str,
    category: str,
    scope: StatementScope,
    period_type: PeriodType,
    rows: list[dict[str, Any]],
    currency: str | None,
    unit: str | None,
) -> FinancialTrend:
    """Create a factual FinancialTrend from sorted year/value rows using Pandas."""
    df = pd.DataFrame(rows)
    df["_sort"] = df["financial_year"].apply(financial_year_sort_key)
    df = df.sort_values("_sort").drop(columns=["_sort"]).reset_index(drop=True)

    points: list[TrendPoint] = []
    directions: list[str] = []

    for idx, row in df.iterrows():
        val = float(row["value"])
        if idx == 0:
            points.append(
                TrendPoint(
                    financial_year=str(row["financial_year"]),
                    value=round(val, 2),
                    change_from_previous=None,
                    percent_change_from_previous=None,
                    direction="baseline",
                    page_number=row.get("page_number"),
                    source_evidence=row.get("source_evidence"),
                )
            )
            directions.append("baseline")
            continue

        prev_val = float(df.loc[idx - 1, "value"])
        diff = val - prev_val
        pct = (diff / abs(prev_val)) * 100.0 if prev_val != 0.0 else None
        if diff > 1e-9:
            direction = "increase"
        elif diff < -1e-9:
            direction = "decrease"
        else:
            direction = "unchanged"
        directions.append(direction)

        points.append(
            TrendPoint(
                financial_year=str(row["financial_year"]),
                value=round(val, 2),
                change_from_previous=round(diff, 2),
                percent_change_from_previous=round(pct, 2) if pct is not None else None,
                direction=direction,  # type: ignore[arg-type]
                page_number=row.get("page_number"),
                source_evidence=row.get("source_evidence"),
            )
        )

    overall = _overall_direction(directions)
    if len(points) < 2:
        summary = f"Only one period ({points[0].financial_year}) available for {label.lower()}; multi-year trend requires at least two periods."
    else:
        first_p, last_p = points[0], points[-1]
        summary = (
            f"{label} is {overall} from {first_p.value} ({first_p.financial_year}) "
            f"to {last_p.value} ({last_p.financial_year})."
        )

    return FinancialTrend(
        trend_key=trend_key,
        label=label,
        category=category,  # type: ignore[arg-type]
        statement_scope=scope,
        period_type=period_type,
        currency=currency,
        unit=unit,
        overall_direction=overall,  # type: ignore[arg-type]
        data_points=points,
        summary=summary,
    )


def build_financial_trends(
    metrics: list[FinancialMetric],
    ratios: list[FinancialRatio],
) -> list[FinancialTrend]:
    """Build factual multi-year trends across revenue, profit, margins, assets, debt, and cash flow."""
    trends: list[FinancialTrend] = []
    metric_groups: dict[tuple[str, StatementScope, PeriodType], list[FinancialMetric]] = {}
    for m in metrics:
        if m.financial_year:
            metric_groups.setdefault((m.metric_name, m.statement_scope, m.period_type), []).append(m)

    ratio_groups: dict[tuple[str, StatementScope, PeriodType], list[FinancialRatio]] = {}
    for r in ratios:
        if r.status == "calculated" and r.raw_value is not None and r.financial_year:
            ratio_groups.setdefault((r.ratio_name, r.statement_scope, r.period_type), []).append(r)

    for source_type, key, label, category in TREND_SPECS:
        if source_type == "metric":
            for (m_key, scope, period_type), group in sorted(metric_groups.items()):
                if m_key != key:
                    continue
                currencies = {m.currency for m in group if m.currency}
                units = {m.unit for m in group if m.unit}
                # Do not combine incompatible currencies or units in one trend line
                if len(currencies) > 1 or len(units) > 1:
                    continue
                rows = [
                    {
                        "financial_year": m.financial_year,
                        "value": m.value,
                        "page_number": m.page_number,
                        "source_evidence": m.source_evidence,
                    }
                    for m in group
                ]
                trends.append(
                    _build_trend_series(
                        key, label, category, scope, period_type, rows,
                        next(iter(currencies), None),
                        next(iter(units), None),
                    )
                )
        else:
            for (r_key, scope, period_type), group in sorted(ratio_groups.items()):
                if r_key != key:
                    continue
                rows = [
                    {
                        "financial_year": r.financial_year,
                        "value": r.raw_value,
                        "page_number": r.inputs[0].page_number if r.inputs else None,
                        "source_evidence": r.inputs[0].source_evidence if r.inputs else None,
                    }
                    for r in group
                ]
                trends.append(
                    _build_trend_series(
                        key, label, category, scope, period_type, rows,
                        currency=None,
                        unit=group[0].unit,
                    )
                )

    return trends


def _resolve_json_path(directory: Path, report_id: str) -> Path:
    safe_id = validate_report_id(report_id)
    resolved_dir = directory.resolve()
    resolved_dir.mkdir(parents=True, exist_ok=True)
    target = (resolved_dir / f"{safe_id}.json").resolve()
    if target.parent != resolved_dir:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid report ID.",
        )
    return target


def _load_extraction_payload(report_id: str, config: Settings) -> dict[str, Any]:
    path = _resolve_json_path(config.resolved_extracted_text_dir, report_id)
    if not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Extracted text not found for this report. Run extraction first.",
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("pages"), list):
            raise ValueError("Invalid extraction JSON")
        return payload
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Saved extraction data is invalid or corrupted.",
        )


def _save_analysis(analysis: FinancialAnalysisResponse, config: Settings) -> None:
    path = _resolve_json_path(config.resolved_financial_analysis_dir, analysis.report_id)
    path.write_text(
        json.dumps(analysis.model_dump(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def get_saved_analysis(
    report_id: str,
    config: Settings | None = None,
) -> FinancialAnalysisResponse:
    """Load a previously generated financial analysis result for a report."""
    cfg = config or settings
    path = _resolve_json_path(cfg.resolved_financial_analysis_dir, report_id)
    if not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Financial analysis not found for this report. Run POST /financial-analysis first.",
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        response = FinancialAnalysisResponse(**payload)
        response.cached = True
        return response
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Saved financial analysis data is invalid or corrupted.",
        )


def analyze_report(
    report_id: str,
    company_name: str | None = None,
    statement_scope_filter: StatementScope | None = None,
    reanalyze: bool = False,
    config: Settings | None = None,
) -> FinancialAnalysisResponse:
    """Run deterministic extraction, ratio calculation, and trend analysis for a report."""
    cfg = config or settings
    validate_report_id(report_id)

    analysis_path = _resolve_json_path(cfg.resolved_financial_analysis_dir, report_id)
    if not reanalyze and statement_scope_filter is None and company_name is None and analysis_path.is_file():
        return get_saved_analysis(report_id, config=cfg)

    extraction = _load_extraction_payload(report_id, config=cfg)
    pages = extraction["pages"]
    if not any(str(p.get("extracted_text") or "").strip() for p in pages):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="No extractable text is available for financial analysis.",
        )

    metrics, missing_metrics, ambiguous_findings, doc_company, doc_scope, doc_period = (
        extract_financial_metrics_from_pages(
            pages=pages,
            pdf_metadata=extraction.get("pdf_metadata"),
            company_name_override=company_name,
        )
    )

    if statement_scope_filter is not None:
        metrics = [m for m in metrics if m.statement_scope == statement_scope_filter]
        doc_scope = statement_scope_filter

    ratios = calculate_financial_ratios(metrics)
    trends = build_financial_trends(metrics, ratios)
    financial_years = sorted(
        {m.financial_year for m in metrics if m.financial_year},
        key=financial_year_sort_key,
    )

    response = FinancialAnalysisResponse(
        success=True,
        report_id=str(extraction.get("report_id", report_id)),
        filename=str(extraction.get("filename", f"{report_id}.pdf")),
        company_name=doc_company,
        statement_scope=doc_scope,
        period_type=doc_period,
        financial_years=financial_years,
        analyzed_at=datetime.now(timezone.utc).isoformat(),
        cached=False,
        metrics=metrics,
        missing_metrics=missing_metrics,
        ambiguous_findings=ambiguous_findings,
        ratios=ratios,
        trends=trends,
        limitations=list(EXTRACTION_LIMITATIONS),
    )

    if statement_scope_filter is None:
        _save_analysis(response, config=cfg)

    return response


def _build_comparison_series(
    key: str,
    label: str,
    entries: list[MetricComparisonEntry],
    warnings: list[str],
) -> MetricComparisonSeries:
    """Build a cross-report comparison series sorted chronologically by FY."""
    sorted_entries = sorted(entries, key=lambda e: financial_year_sort_key(e.financial_year))
    currencies = {e.currency for e in sorted_entries if e.currency}
    units = {e.unit for e in sorted_entries if e.unit}

    compatible_units = len(currencies) <= 1 and len(units) <= 1
    if not compatible_units:
        warnings.append(
            f"Skipped change calculation for '{label}' due to mismatched currency or units across reports."
        )

    abs_change: float | None = None
    pct_change: float | None = None
    direction: str = "insufficient_data"

    if compatible_units and len(sorted_entries) >= 2:
        first_val = sorted_entries[0].value
        last_val = sorted_entries[-1].value
        diff = last_val - first_val
        abs_change = round(diff, 4)
        pct_change = round((diff / abs(first_val)) * 100.0, 2) if first_val != 0.0 else None
        if diff > 1e-9:
            direction = "increase"
        elif diff < -1e-9:
            direction = "decrease"
        else:
            direction = "unchanged"

    return MetricComparisonSeries(
        metric_name=key,
        label=label,
        currency=next(iter(currencies), None) if len(currencies) == 1 else None,
        unit=next(iter(units), None) if len(units) == 1 else None,
        entries=sorted_entries,
        absolute_change=abs_change,
        percent_change=pct_change,
        direction=direction,  # type: ignore[arg-type]
    )


def compare_reports(
    report_ids: list[str],
    statement_scope: StatementScope | None = None,
    period_type: PeriodType | None = None,
    config: Settings | None = None,
) -> FinancialComparisonResponse:
    """Compare compatible metrics and ratios across multiple analyzed reports."""
    cfg = config or settings
    unique_ids = list(dict.fromkeys(rid.strip() for rid in report_ids if rid.strip()))
    if len(unique_ids) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide at least two unique report_ids to compare.",
        )

    analyses = [get_saved_analysis(rid, config=cfg) for rid in unique_ids]
    warnings: list[str] = []

    # 1. Validate company compatibility
    normalized_companies = {
        _normalize_company_name(a.company_name): a.company_name
        for a in analyses
        if a.company_name and _normalize_company_name(a.company_name)
    }
    if len(normalized_companies) > 1:
        names = ", ".join(str(v) for v in normalized_companies.values())
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot compare reports from different companies: {names}.",
        )
    company_name = next(iter(normalized_companies.values()), None)
    if company_name is None:
        warnings.append("Company name could not be verified automatically across all reports.")

    # 2. Validate period type compatibility (annual vs quarterly)
    if period_type is not None:
        chosen_period: PeriodType = period_type
    else:
        detected_periods = {a.period_type for a in analyses if a.period_type != "unspecified"}
        if len(detected_periods) > 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Incompatible financial periods: cannot compare annual and quarterly reports.",
            )
        chosen_period = next(iter(detected_periods), "unspecified")

    # 3. Validate statement scope compatibility (consolidated vs standalone)
    if statement_scope is not None:
        chosen_scope: StatementScope = statement_scope
    else:
        available_scopes_per_report = [
            {m.statement_scope for m in a.metrics if m.statement_scope != "unspecified"}
            for a in analyses
        ]
        if all(available_scopes_per_report):
            common_scopes = set.intersection(*available_scopes_per_report)
            if not common_scopes:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Incompatible statement scopes: cannot compare consolidated and standalone reports.",
                )
            chosen_scope = "consolidated" if "consolidated" in common_scopes else next(iter(common_scopes))
        else:
            non_empty = [s for s in available_scopes_per_report if s]
            chosen_scope = (
                "consolidated"
                if any("consolidated" in s for s in non_empty)
                else ("standalone" if any("standalone" in s for s in non_empty) else "unspecified")
            )

    # 4. Collect compatible metrics and ratios per report
    metric_buckets: dict[tuple[str, str], list[MetricComparisonEntry]] = {}
    ratio_buckets: dict[tuple[str, str], list[MetricComparisonEntry]] = {}
    all_years: set[str] = set()

    for analysis in analyses:
        for m in analysis.metrics:
            if m.statement_scope != chosen_scope or m.period_type != chosen_period:
                continue
            fy = m.financial_year or "unspecified"
            all_years.add(fy)
            metric_buckets.setdefault((m.metric_name, m.label), []).append(
                MetricComparisonEntry(
                    report_id=analysis.report_id,
                    filename=analysis.filename,
                    financial_year=fy,
                    value=m.value,
                    currency=m.currency,
                    unit=m.unit,
                    page_number=m.page_number,
                    extraction_confidence=m.extraction_confidence,
                    source_evidence=m.source_evidence,
                )
            )

        for r in analysis.ratios:
            if r.status != "calculated" or r.raw_value is None:
                continue
            if r.statement_scope != chosen_scope or r.period_type != chosen_period:
                continue
            fy = r.financial_year or "unspecified"
            all_years.add(fy)
            ratio_buckets.setdefault((r.ratio_name, r.label), []).append(
                MetricComparisonEntry(
                    report_id=analysis.report_id,
                    filename=analysis.filename,
                    financial_year=fy,
                    value=round(r.raw_value, 2 if r.unit == "percent" else 4),
                    currency=None,
                    unit=r.unit,
                    page_number=r.inputs[0].page_number if r.inputs else None,
                    extraction_confidence=r.inputs[0].extraction_confidence if r.inputs else None,
                    source_evidence=r.inputs[0].source_evidence if r.inputs else None,
                )
            )

    compared_metrics = [
        _build_comparison_series(key, label, entries, warnings)
        for (key, label), entries in sorted(metric_buckets.items())
    ]
    compared_ratios = [
        _build_comparison_series(key, label, entries, warnings)
        for (key, label), entries in sorted(ratio_buckets.items())
    ]

    return FinancialComparisonResponse(
        success=True,
        company_name=company_name,
        statement_scope=chosen_scope,
        period_type=chosen_period,
        report_ids=unique_ids,
        financial_years=sorted(all_years, key=financial_year_sort_key),
        compared_metrics=compared_metrics,
        compared_ratios=compared_ratios,
        warnings=warnings,
    )
