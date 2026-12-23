import React from "react";

export default function FinancialMetric({ label, value, unavailable, tone, meta }) {
  const valueClass = unavailable
    ? "metric-value unavailable"
    : tone === "positive"
    ? "metric-value positive"
    : tone === "negative"
    ? "metric-value negative"
    : "metric-value";

  return (
    <div className="metric-cell">
      <p className="metric-label">{label}</p>
      <p className={valueClass}>{unavailable ? "Unavailable" : value}</p>
      {meta && <p className="metric-meta">{meta}</p>}
    </div>
  );
}
