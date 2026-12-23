import React, { useEffect, useState } from "react";
import { GitCompareArrows } from "lucide-react";
import Header from "../components/Header";
import ComparisonTable from "../components/ComparisonTable";
import FinancialChart from "../components/FinancialChart";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { compareReports, extractApiError, listReports } from "../services/api";

const CHART_METRIC_KEYS = [
  "revenue",
  "net_income",
  "total_assets",
  "total_liabilities",
  "total_borrowings",
  "operating_cash_flow",
];

export default function CompanyComparison() {
  const [reports, setReports] = useState([]);
  const [selectedIds, setSelectedIds] = useState([]);
  const [scope, setScope] = useState("");
  const [periodType, setPeriodType] = useState("");
  const [comparison, setComparison] = useState(null);
  const [loadingList, setLoadingList] = useState(true);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    (async () => {
      try {
        const list = await listReports();
        setReports(list);
      } catch (err) {
        setError(extractApiError(err));
      } finally {
        setLoadingList(false);
      }
    })();
  }, []);

  const analyzedReports = reports.filter((r) => r.is_analyzed);

  function toggleReport(id) {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  }

  async function handleCompare() {
    if (selectedIds.length < 2) {
      setError("Select at least two analyzed reports to compare.");
      return;
    }
    setComparing(true);
    setError("");
    setComparison(null);
    try {
      const data = await compareReports({
        reportIds: selectedIds,
        statementScope: scope || undefined,
        periodType: periodType || undefined,
      });
      setComparison(data);
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setComparing(false);
    }
  }

  const chartSeries = comparison
    ? comparison.compared_metrics.filter((m) => CHART_METRIC_KEYS.includes(m.metric_name))
    : [];

  return (
    <>
      <Header
        eyebrow="Multi-Year Comparison"
        title="Company Comparison"
        subtitle="Compare compatible analyzed reports side by side. Backend validates company, period, and statement scope."
      />

      <div className="page-content">
        <div className="panel" style={{ marginBottom: 20 }}>
          <div className="panel-header">
            <h3 className="panel-title">Select Compatible Reports</h3>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
              <select
                aria-label="Statement scope"
                className="select"
                style={{ width: 150 }}
                value={scope}
                onChange={(e) => setScope(e.target.value)}
              >
                <option value="">Auto Scope</option>
                <option value="consolidated">Consolidated</option>
                <option value="standalone">Standalone</option>
              </select>
              <select
                aria-label="Period type"
                className="select"
                style={{ width: 140 }}
                value={periodType}
                onChange={(e) => setPeriodType(e.target.value)}
              >
                <option value="">Auto Period</option>
                <option value="annual">Annual</option>
                <option value="quarterly">Quarterly</option>
              </select>
              <button
                type="button"
                className="btn btn-primary"
                disabled={comparing || selectedIds.length < 2}
                onClick={handleCompare}
              >
                <GitCompareArrows size={14} />
                {comparing ? "Comparing…" : `Compare (${selectedIds.length})`}
              </button>
            </div>
          </div>
          <div className="panel-body">
            {loadingList ? (
              <LoadingState message="Loading analyzed reports…" />
            ) : analyzedReports.length === 0 ? (
              <EmptyState
                title="No analyzed reports available"
                description="Run financial analysis on at least two reports for the same company to compare financial years."
              />
            ) : (
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))",
                  gap: 10,
                }}
              >
                {analyzedReports.map((r) => {
                  const selected = selectedIds.includes(r.report_id);
                  return (
                    <label
                      key={r.report_id}
                      className={`checkbox-row ${selected ? "selected" : ""}`}
                    >
                      <input
                        type="checkbox"
                        checked={selected}
                        onChange={() => toggleReport(r.report_id)}
                      />
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontWeight: 600, fontSize: 13.5 }}>{r.filename}</div>
                        <div className="mono text-muted" style={{ fontSize: 11 }}>
                          {r.company_name || "Unknown Co."} ·{" "}
                          {r.financial_years?.join(", ") || "No FY"} · {r.statement_scope}
                        </div>
                      </div>
                    </label>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {error && (
          <div style={{ marginBottom: 16 }}>
            <ErrorState message={error} />
          </div>
        )}

        {comparison && (
          <>
            {comparison.warnings?.length > 0 && (
              <div className="state-box warning" style={{ marginBottom: 16 }}>
                <strong style={{ display: "block", marginBottom: 4 }}>Compatibility Notes</strong>
                <ul style={{ margin: 0, paddingLeft: 18 }}>
                  {comparison.warnings.map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="metrics-strip" style={{ marginBottom: 20 }}>
              <div className="metric-cell">
                <p className="metric-label">Company</p>
                <p className="metric-value" style={{ fontSize: 16 }}>
                  {comparison.company_name || "Unverified"}
                </p>
              </div>
              <div className="metric-cell">
                <p className="metric-label">Statement Scope</p>
                <p className="metric-value" style={{ fontSize: 16 }}>
                  {comparison.statement_scope}
                </p>
              </div>
              <div className="metric-cell">
                <p className="metric-label">Period Type</p>
                <p className="metric-value" style={{ fontSize: 16 }}>
                  {comparison.period_type}
                </p>
              </div>
              <div className="metric-cell">
                <p className="metric-label">Financial Years</p>
                <p className="metric-value" style={{ fontSize: 16 }}>
                  {comparison.financial_years.join(" → ")}
                </p>
              </div>
            </div>

            {chartSeries.length > 0 && (
              <div style={{ marginBottom: 20 }}>
                <FinancialChart
                  title="Key Metric Comparison"
                  subtitle="Year-wise comparison of revenue, profit, assets, liabilities, debt, and operating cash flow"
                  height={330}
                  data={chartSeries.map((s, idx) => {
                    const palette = [
                      "#202722",
                      "#526C59",
                      "#D7A75A",
                      "#7A8B7E",
                      "#9E3E37",
                      "#3D5443",
                    ];
                    const byYear = {};
                    s.entries.forEach((e) => {
                      byYear[e.financial_year] = e.value;
                    });
                    return {
                      type: "bar",
                      name: s.label,
                      x: comparison.financial_years,
                      y: comparison.financial_years.map((fy) => byYear[fy] ?? null),
                      marker: { color: palette[idx % palette.length] },
                    };
                  })}
                  layout={{ barmode: "group" }}
                />
              </div>
            )}

            <section className="panel" style={{ marginBottom: 20 }}>
              <div className="panel-header">
                <h3 className="panel-title">Metric Comparison Table</h3>
              </div>
              <ComparisonTable
                series={comparison.compared_metrics}
                financialYears={comparison.financial_years}
              />
            </section>

            <section className="panel">
              <div className="panel-header">
                <h3 className="panel-title">Ratio Comparison Table</h3>
              </div>
              <ComparisonTable
                series={comparison.compared_ratios}
                financialYears={comparison.financial_years}
                isRatio
              />
            </section>
          </>
        )}
      </div>
    </>
  );
}
