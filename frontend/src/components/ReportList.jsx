import React from "react";
import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { formatDate, formatFileSize } from "../utils/formatters";
import { EmptyState } from "./StateViews";

export default function ReportList({ reports }) {
  if (!reports || reports.length === 0) {
    return (
      <EmptyState
        title="No annual reports uploaded yet"
        description="Upload a PDF annual report to extract text, index it for AI research, and run deterministic financial analysis."
        action={
          <Link to="/upload" className="btn btn-primary">
            Upload Annual Report
          </Link>
        }
      />
    );
  }

  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th>Report</th>
            <th>Company / Period</th>
            <th>Pipeline Status</th>
            <th className="num">Size</th>
            <th>Uploaded</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {reports.map((report) => (
            <tr key={report.report_id}>
              <td>
                <Link
                  to={`/reports/${encodeURIComponent(report.report_id)}`}
                  style={{ fontWeight: 600, color: "var(--charcoal)" }}
                >
                  {report.filename}
                </Link>
                <div className="mono text-muted" style={{ fontSize: 11, marginTop: 2 }}>
                  {report.report_id.slice(0, 12)}…
                </div>
              </td>
              <td>
                <div>{report.company_name || <span className="text-muted">Unidentified</span>}</div>
                <div className="mono text-muted" style={{ fontSize: 11, marginTop: 2 }}>
                  {report.financial_years?.length
                    ? report.financial_years.join(", ")
                    : "No FY detected"}
                </div>
              </td>
              <td>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  <span className={`badge ${report.is_extracted ? "done" : ""}`}>
                    {report.is_extracted ? "Extracted" : "Raw PDF"}
                  </span>
                  <span className={`badge ${report.is_indexed ? "done" : ""}`}>
                    {report.is_indexed ? `Indexed (${report.indexed_chunks})` : "Unindexed"}
                  </span>
                  <span className={`badge ${report.is_analyzed ? "done" : ""}`}>
                    {report.is_analyzed ? "Analyzed" : "Pending"}
                  </span>
                  {report.is_potentially_scanned && (
                    <span className="badge warn">Low Text</span>
                  )}
                </div>
              </td>
              <td className="num">{formatFileSize(report.file_size_bytes)}</td>
              <td className="mono text-muted" style={{ fontSize: 11.5, whiteSpace: "nowrap" }}>
                {formatDate(report.uploaded_at)}
              </td>
              <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                <Link
                  to={`/reports/${encodeURIComponent(report.report_id)}`}
                  className="btn btn-sm"
                >
                  Open <ArrowRight size={12} />
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
