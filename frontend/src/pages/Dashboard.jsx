import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { FileUp, RefreshCw } from "lucide-react";
import Header from "../components/Header";
import FinancialMetric from "../components/FinancialMetric";
import ReportList from "../components/ReportList";
import { ErrorState, LoadingState } from "../components/StateViews";
import { extractApiError, listReports } from "../services/api";
import { formatDate } from "../utils/formatters";

export default function Dashboard() {
  const [reports, setReports] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await listReports();
      setReports(data);
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const extractedCount = reports.filter((r) => r.is_extracted).length;
  const indexedCount = reports.filter((r) => r.is_indexed).length;
  const analyzedCount = reports.filter((r) => r.is_analyzed).length;
  const recentActivity = reports
    .filter((r) => r.is_analyzed || r.is_indexed || r.is_extracted)
    .slice(0, 5);

  return (
    <>
      <Header
        eyebrow="Overview"
        title="Annual Report Intelligence"
        subtitle="Manage uploaded filings, run document pipelines, and inspect grounded financial analysis."
        actions={
          <>
            <button type="button" className="btn" onClick={load} disabled={loading}>
              <RefreshCw size={14} /> Refresh
            </button>
            <Link to="/upload" className="btn btn-primary">
              <FileUp size={14} /> Upload Report
            </Link>
          </>
        }
      />

      <div className="page-content">
        <div className="metrics-strip">
          <FinancialMetric label="Uploaded Reports" value={reports.length} meta="Stored PDFs" />
          <FinancialMetric
            label="Text Extracted"
            value={extractedCount}
            meta="PyMuPDF page JSON"
          />
          <FinancialMetric
            label="Indexed in ChromaDB"
            value={indexedCount}
            meta="Ready for RAG"
          />
          <FinancialMetric
            label="Financially Analyzed"
            value={analyzedCount}
            meta="Metrics & ratios"
          />
        </div>

        <div className="two-col-asymmetric section-gap">
          <section className="panel">
            <div className="panel-header">
              <h3 className="panel-title">Uploaded Reports</h3>
              <span className="mono text-muted" style={{ fontSize: 11 }}>
                {reports.length} total
              </span>
            </div>
            {loading ? (
              <div className="panel-body">
                <LoadingState message="Loading uploaded reports…" />
              </div>
            ) : error ? (
              <div className="panel-body">
                <ErrorState message={error} onRetry={load} />
              </div>
            ) : (
              <ReportList reports={reports} />
            )}
          </section>

          <aside className="panel">
            <div className="panel-header">
              <h3 className="panel-title">Recent Analysis Activity</h3>
            </div>
            <div className="panel-body">
              {recentActivity.length === 0 ? (
                <p className="text-muted" style={{ margin: 0, fontSize: 13 }}>
                  No processed reports yet. Upload a PDF and run extraction or financial
                  analysis to see activity here.
                </p>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
                  {recentActivity.map((item) => (
                    <Link
                      key={item.report_id}
                      to={`/reports/${encodeURIComponent(item.report_id)}`}
                      style={{
                        display: "block",
                        paddingBottom: 12,
                        borderBottom: "1px solid var(--border)",
                      }}
                    >
                      <div style={{ fontWeight: 600, fontSize: 13.5 }}>{item.filename}</div>
                      <div className="mono text-muted" style={{ fontSize: 11, marginTop: 3 }}>
                        {item.is_analyzed
                          ? `Analyzed · ${item.metrics_count} metrics`
                          : item.is_indexed
                          ? `Indexed · ${item.indexed_chunks} vectors`
                          : `Extracted · ${item.total_pages ?? 0} pages`}
                      </div>
                      <div className="mono text-muted" style={{ fontSize: 10.5, marginTop: 2 }}>
                        {formatDate(item.analyzed_at || item.uploaded_at)}
                      </div>
                    </Link>
                  ))}
                </div>
              )}
            </div>
          </aside>
        </div>
      </div>
    </>
  );
}
