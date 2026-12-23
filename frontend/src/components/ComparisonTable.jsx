import React from "react";
import { formatFinancialValue } from "../utils/formatters";

export default function ComparisonTable({ series, financialYears, isRatio = false }) {
  if (!series || series.length === 0) {
    return (
      <p className="text-muted" style={{ margin: 0, padding: 16, fontSize: 13 }}>
        No compatible {isRatio ? "ratio" : "metric"} entries were available across the
        selected reports.
      </p>
    );
  }

  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th>{isRatio ? "Ratio" : "Metric"}</th>
            {financialYears.map((fy) => (
              <th key={fy} className="num">
                {fy}
              </th>
            ))}
            <th className="num">Change</th>
            <th className="num">% Change</th>
          </tr>
        </thead>
        <tbody>
          {series.map((row) => {
            const byYear = {};
            row.entries.forEach((e) => {
              byYear[e.financial_year] = e;
            });

            const pctClass =
              row.percent_change > 0
                ? "text-pos"
                : row.percent_change < 0
                ? "text-neg"
                : "text-muted";

            return (
              <tr key={row.metric_name}>
                <td>
                  <strong>{row.label}</strong>
                  {(row.currency || row.unit) && (
                    <div className="mono text-muted" style={{ fontSize: 10.5 }}>
                      {[row.currency, row.unit].filter(Boolean).join(" · ")}
                    </div>
                  )}
                </td>
                {financialYears.map((fy) => {
                  const entry = byYear[fy];
                  if (!entry) {
                    return (
                      <td key={fy} className="num text-muted">
                        Unavailable
                      </td>
                    );
                  }
                  const display = isRatio
                    ? row.unit === "percent"
                      ? `${Number(entry.value).toFixed(2)}%`
                      : row.unit === "times"
                      ? `${Number(entry.value).toFixed(2)}×`
                      : Number(entry.value).toFixed(2)
                    : formatFinancialValue(entry.value, entry.currency, entry.unit);
                  return (
                    <td key={fy} className="num">
                      {display}
                    </td>
                  );
                })}
                <td className={`num ${pctClass}`}>
                  {row.absolute_change === null || row.absolute_change === undefined
                    ? "—"
                    : `${row.absolute_change > 0 ? "+" : ""}${Number(
                        row.absolute_change
                      ).toFixed(2)}`}
                </td>
                <td className={`num ${pctClass}`}>
                  {row.percent_change === null || row.percent_change === undefined
                    ? "—"
                    : `${row.percent_change > 0 ? "+" : ""}${Number(
                        row.percent_change
                      ).toFixed(2)}%`}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
