import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import app
from app.core.config import settings
from app.schemas.report import FinancialMetric
from app.services.financial_calculation_service import calculate_financial_ratios
from app.services.financial_extraction_service import (
    extract_financial_metrics_from_pages,
    parse_financial_number,
)

client = TestClient(app)


def _write_extraction_json(
    extracted_dir: Path,
    report_id: str,
    filename: str,
    pages: list[tuple[int, str]],
    pdf_metadata: dict[str, str] | None = None,
) -> Path:
    payload = {
        "report_id": report_id,
        "filename": filename,
        "extracted_at": "2026-12-23T12:00:00+00:00",
        "extraction_status": "completed",
        "is_potentially_scanned": False,
        "pdf_metadata": pdf_metadata or {},
        "statistics": {
            "total_pages": len(pages),
            "pages_with_text": len(pages),
            "pages_without_text": 0,
            "usable_text_pages": len(pages),
            "low_text_pages": 0,
            "usable_text_percentage": 100.0,
            "total_characters": sum(len(t) for _, t in pages),
        },
        "pages": [
            {
                "page_number": num,
                "extracted_text": text,
                "character_count": len(text),
                "has_text": bool(text.strip()),
                "has_very_little_text": False,
            }
            for num, text in pages
        ],
    }
    path = extracted_dir / f"{report_id}.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


@pytest.fixture()
def fin_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    extracted_dir = tmp_path / "extracted_text"
    analysis_dir = tmp_path / "financial_analysis"
    extracted_dir.mkdir(parents=True, exist_ok=True)
    analysis_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "extracted_text_dir", extracted_dir)
    monkeypatch.setattr(settings, "financial_analysis_dir", analysis_dir)
    return {"extracted_dir": extracted_dir, "analysis_dir": analysis_dir}


def test_parse_indian_and_international_number_formats() -> None:
    assert parse_financial_number("1,23,456.78") == pytest.approx(123456.78)
    assert parse_financial_number("12,34,567") == pytest.approx(1234567.0)
    assert parse_financial_number("1,234,567.89") == pytest.approx(1234567.89)
    assert parse_financial_number("450.25", is_negative=True) == pytest.approx(-450.25)
    assert parse_financial_number("invalid") is None


def test_extract_indian_formats_multiyear_and_provenance() -> None:
    pages = [
        {
            "page_number": 5,
            "extracted_text": (
                "Acme India Limited Annual Report\n"
                "Consolidated Statement of Profit and Loss (₹ in Crores)\n"
                "For the year ended March 31, 2026\n"
                "FY2025-26    FY2024-25\n"
                "Revenue from operations   1,23,456.78   1,05,000.50\n"
                "Operating profit   24,500.00   20,100.00\n"
                "Profit after tax   18,200.25   15,000.00\n"
                "Net cash from operating activities   21,000.00   17,500.00\n"
                "Net cash used in investing activities   (4,500.50)   (3,200.00)\n"
            ),
        },
        {
            "page_number": 8,
            "extracted_text": (
                "Consolidated Balance Sheet (₹ in Crores)\n"
                "FY2025-26    FY2024-25\n"
                "Total assets   2,50,000.00   2,20,000.00\n"
                "Total liabilities   1,10,000.00   1,00,000.00\n"
                "Total equity   1,40,000.00   1,20,000.00\n"
                "Current assets   80,000.00   70,000.00\n"
                "Current liabilities   40,000.00   35,000.00\n"
                "Total borrowings   28,000.00   30,000.00\n"
            ),
        },
    ]

    metrics, missing, ambiguous, company, scope, period = extract_financial_metrics_from_pages(pages)
    assert company == "Acme India Limited"
    assert scope == "consolidated"
    assert period == "annual"
    assert ambiguous == []
    assert "ebitda" in missing  # missing metrics are reported, never set to 0

    lookup = {(m.metric_name, m.financial_year): m for m in metrics}
    rev_26 = lookup[("revenue", "FY2025-26")]
    assert rev_26.value == pytest.approx(123456.78)
    assert rev_26.raw_value == "1,23,456.78"
    assert rev_26.currency == "INR"
    assert rev_26.unit == "crores"
    assert rev_26.page_number == 5
    assert rev_26.statement_scope == "consolidated"
    assert rev_26.extraction_confidence >= 0.85
    assert "Revenue from operations" in rev_26.source_evidence

    inv_26 = lookup[("investing_cash_flow", "FY2025-26")]
    assert inv_26.value == pytest.approx(-4500.50)


def test_ambiguous_lines_and_growth_percentages_are_not_fabricated() -> None:
    pages = [
        {
            "page_number": 3,
            "extracted_text": (
                "Annual Report FY2025-26 ($ in millions)\n"
                "Revenue was approximately between 500 and 600\n"
                "Revenue grew 18.5% compared to prior year.\n"
                "Total assets 1,000 900 800\n"  # 3 values, only 1 year column
            ),
        }
    ]

    metrics, missing, ambiguous, *_ = extract_financial_metrics_from_pages(pages)
    assert metrics == []
    assert "revenue" in missing
    assert len(ambiguous) == 2


def test_consolidated_and_standalone_statements_stay_separated() -> None:
    pages = [
        {
            "page_number": 10,
            "extracted_text": (
                "Consolidated Statement of Profit and Loss (₹ in Crores) FY2025-26\n"
                "Revenue from operations 1,200.00\n"
            ),
        },
        {
            "page_number": 11,
            "extracted_text": (
                "Standalone Statement of Profit and Loss (₹ in Crores) FY2025-26\n"
                "Revenue from operations 850.00\n"
            ),
        },
    ]

    metrics, *_ = extract_financial_metrics_from_pages(pages)
    assert len(metrics) == 2
    by_scope = {m.statement_scope: m.value for m in metrics}
    assert by_scope == {"consolidated": 1200.0, "standalone": 850.0}


def _metric(
    name: str,
    value: float,
    fy: str,
    scope: str = "consolidated",
    period: str = "annual",
    currency: str = "USD",
    unit: str = "millions",
) -> FinancialMetric:
    return FinancialMetric(
        metric_name=name,
        label=name.replace("_", " ").title(),
        value=value,
        raw_value=str(value),
        currency=currency,
        unit=unit,
        financial_year=fy,
        page_number=1,
        statement_scope=scope,  # type: ignore[arg-type]
        period_type=period,  # type: ignore[arg-type]
        extraction_confidence=0.95,
        source_evidence=f"{name} {value}",
    )


def test_all_ten_ratios_and_average_balances_calculated_accurately() -> None:
    metrics = [
        # FY2024-25
        _metric("revenue", 1000.0, "FY2024-25"),
        _metric("net_income", 100.0, "FY2024-25"),
        _metric("total_assets", 800.0, "FY2024-25"),
        _metric("total_equity", 400.0, "FY2024-25"),
        # FY2025-26
        _metric("revenue", 1200.0, "FY2025-26"),
        _metric("operating_profit", 240.0, "FY2025-26"),
        _metric("net_income", 150.0, "FY2025-26"),
        _metric("total_assets", 1200.0, "FY2025-26"),
        _metric("total_equity", 600.0, "FY2025-26"),
        _metric("current_assets", 300.0, "FY2025-26"),
        _metric("current_liabilities", 150.0, "FY2025-26"),
        _metric("total_borrowings", 180.0, "FY2025-26"),
        _metric("operating_cash_flow", 180.0, "FY2025-26"),
    ]

    ratios = calculate_financial_ratios(metrics)
    fy26 = {r.ratio_name: r for r in ratios if r.financial_year == "FY2025-26"}

    assert fy26["revenue_growth"].value == pytest.approx(20.0)
    assert fy26["net_profit_growth"].value == pytest.approx(50.0)
    assert fy26["operating_profit_margin"].value == pytest.approx(20.0)
    assert fy26["net_profit_margin"].value == pytest.approx(12.5)
    assert fy26["current_ratio"].value == pytest.approx(2.0)
    assert fy26["debt_to_equity_ratio"].value == pytest.approx(0.3)
    # Average equity = (400 + 600) / 2 = 500 -> ROE = 150/500 = 30%
    assert fy26["roe"].value == pytest.approx(30.0)
    assert fy26["roe"].requires_average_balance is True
    assert "average balance" in (fy26["roe"].average_balance_note or "").lower()
    # Average assets = (800 + 1200) / 2 = 1000 -> ROA = 150/1000 = 15%, Turnover = 1200/1000 = 1.2
    assert fy26["roa"].value == pytest.approx(15.0)
    assert fy26["asset_turnover"].value == pytest.approx(1.2)
    assert fy26["ocf_to_net_income"].value == pytest.approx(1.2)

    # Prior year (no t-1) marks growth unavailable & notes ending balance for ROE
    fy25 = {r.ratio_name: r for r in ratios if r.financial_year == "FY2024-25"}
    assert fy25["revenue_growth"].status == "unavailable"
    assert fy25["roe"].value == pytest.approx(25.0)  # 100 / 400 ending balance
    assert "ending balance" in (fy25["roe"].average_balance_note or "").lower()


def test_division_by_zero_and_missing_inputs_handled_safely() -> None:
    metrics = [
        _metric("revenue", 1000.0, "FY2025-26"),
        _metric("net_income", 0.0, "FY2025-26"),
        _metric("operating_cash_flow", 150.0, "FY2025-26"),
        _metric("current_assets", 200.0, "FY2025-26"),
        _metric("current_liabilities", 0.0, "FY2025-26"),
        _metric("total_borrowings", 100.0, "FY2025-26"),
        _metric("total_equity", 0.0, "FY2025-26"),
    ]

    by_name = {r.ratio_name: r for r in calculate_financial_ratios(metrics)}
    assert by_name["current_ratio"].status == "unavailable"
    assert "zero" in (by_name["current_ratio"].reason or "").lower()
    assert by_name["debt_to_equity_ratio"].status == "unavailable"
    assert by_name["ocf_to_net_income"].status == "unavailable"
    assert by_name["roe"].status == "unavailable"
    assert by_name["roa"].status == "unavailable"  # total_assets missing


def test_incompatible_units_prevent_ratio_calculation() -> None:
    metrics = [
        _metric("revenue", 1000.0, "FY2025-26", currency="USD", unit="millions"),
        _metric("net_income", 100.0, "FY2025-26", currency="INR", unit="crores"),
    ]
    by_name = {r.ratio_name: r for r in calculate_financial_ratios(metrics)}
    assert by_name["net_profit_margin"].status == "unavailable"
    assert "incompatible" in (by_name["net_profit_margin"].reason or "").lower()


def test_financial_analysis_endpoints_and_persistence(fin_dirs: dict[str, Path]) -> None:
    report_id = "rep-fin-001"
    _write_extraction_json(
        fin_dirs["extracted_dir"],
        report_id=report_id,
        filename="acme_2026.pdf",
        pages=[
            (
                2,
                "Acme Corp. Annual Report\n"
                "Consolidated Statement of Profit and Loss ($ in millions)\n"
                "FY2025-26   FY2024-25\n"
                "Total revenue   1,200.00   1,000.00\n"
                "Operating profit   240.00   180.00\n"
                "Net income   150.00   100.00\n"
                "Total assets   1,200.00   800.00\n"
                "Total liabilities   600.00   400.00\n"
                "Total equity   600.00   400.00\n"
                "Total borrowings   180.00   200.00\n"
                "Operating cash flow   180.00   120.00\n",
            )
        ],
    )

    # GET before POST returns 404
    missing_get = client.get(f"/api/v1/reports/{report_id}/financial-analysis")
    assert missing_get.status_code == 404

    post_resp = client.post(f"/api/v1/reports/{report_id}/financial-analysis")
    assert post_resp.status_code == 200
    data = post_resp.json()
    assert data["company_name"] == "Acme Corp."
    assert data["financial_years"] == ["FY2024-25", "FY2025-26"]
    assert data["cached"] is False
    assert (fin_dirs["analysis_dir"] / f"{report_id}.json").is_file()

    # Trends include revenue, profit, margin, assets/liabilities, debt, cash flow
    trend_categories = {t["category"] for t in data["trends"]}
    assert {"revenue", "profit", "margin", "assets_liabilities", "debt", "cash_flow"}.issubset(trend_categories)

    # GET retrieves cached saved result
    get_resp = client.get(f"/api/v1/reports/{report_id}/financial-analysis")
    assert get_resp.status_code == 200
    assert get_resp.json()["cached"] is True
    assert get_resp.json()["report_id"] == report_id


def test_compare_endpoint_validates_company_and_period_compatibility(
    fin_dirs: dict[str, Path],
) -> None:
    _write_extraction_json(
        fin_dirs["extracted_dir"],
        "acme-2025",
        "acme_2025.pdf",
        [(1, "Acme Corp. Annual Report\nConsolidated ($ in millions) FY2024-25\nTotal revenue 1,000.00\nNet income 100.00\n")],
    )
    _write_extraction_json(
        fin_dirs["extracted_dir"],
        "acme-2026",
        "acme_2026.pdf",
        [(1, "Acme Corp. Annual Report\nConsolidated ($ in millions) FY2025-26\nTotal revenue 1,250.00\nNet income 150.00\n")],
    )
    _write_extraction_json(
        fin_dirs["extracted_dir"],
        "other-co",
        "beta_2026.pdf",
        [(1, "Beta Ltd. Annual Report\nConsolidated ($ in millions) FY2025-26\nTotal revenue 500.00\n")],
    )
    _write_extraction_json(
        fin_dirs["extracted_dir"],
        "acme-q1",
        "acme_q1.pdf",
        [(1, "Acme Corp. Quarterly Report Q1 2026\nConsolidated ($ in millions) FY2025-26\nTotal revenue 300.00\n")],
    )

    for rid in ("acme-2025", "acme-2026", "other-co", "acme-q1"):
        assert client.post(f"/api/v1/reports/{rid}/financial-analysis").status_code == 200

    # Valid multi-year comparison
    ok = client.get("/api/v1/reports/compare?report_ids=acme-2025&report_ids=acme-2026")
    assert ok.status_code == 200
    comp = ok.json()
    assert comp["company_name"] == "Acme Corp."
    assert comp["statement_scope"] == "consolidated"
    assert comp["period_type"] == "annual"
    rev_series = next(s for s in comp["compared_metrics"] if s["metric_name"] == "revenue")
    assert rev_series["absolute_change"] == pytest.approx(250.0)
    assert rev_series["percent_change"] == pytest.approx(25.0)
    assert rev_series["direction"] == "increase"

    # Different companies rejected
    diff_co = client.get("/api/v1/reports/compare?report_ids=acme-2026&report_ids=other-co")
    assert diff_co.status_code == 400
    assert "different companies" in diff_co.json()["detail"].lower()

    # Annual vs quarterly rejected
    diff_period = client.get("/api/v1/reports/compare?report_ids=acme-2026&report_ids=acme-q1")
    assert diff_period.status_code == 400
    assert "incompatible financial periods" in diff_period.json()["detail"].lower()

    # Fewer than two IDs rejected
    too_few = client.get("/api/v1/reports/compare?report_ids=acme-2026")
    assert too_few.status_code == 400
