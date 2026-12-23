import React, { useEffect, useRef } from "react";
import Plotly from "plotly.js-dist-min";

const BASE_LAYOUT = {
  paper_bgcolor: "#FFFFFF",
  plot_bgcolor: "#FFFFFF",
  font: {
    family: "IBM Plex Mono, monospace",
    size: 11,
    color: "#202722",
  },
  margin: { t: 28, r: 20, b: 44, l: 64 },
  xaxis: {
    gridcolor: "#ECEAE3",
    linecolor: "#DAD8D0",
    tickfont: { size: 11 },
  },
  yaxis: {
    gridcolor: "#ECEAE3",
    linecolor: "#DAD8D0",
    zerolinecolor: "#C2BFB4",
    tickfont: { size: 11 },
  },
  legend: {
    orientation: "h",
    y: -0.25,
    font: { family: "DM Sans, sans-serif", size: 12 },
  },
  hoverlabel: {
    bgcolor: "#202722",
    font: { family: "IBM Plex Mono, monospace", color: "#F3F0E9", size: 11 },
  },
};

export default function FinancialChart({ title, subtitle, data, layout = {}, height = 290 }) {
  const containerRef = useRef(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return undefined;

    const mergedLayout = {
      ...BASE_LAYOUT,
      ...layout,
      xaxis: { ...BASE_LAYOUT.xaxis, ...(layout.xaxis || {}) },
      yaxis: { ...BASE_LAYOUT.yaxis, ...(layout.yaxis || {}) },
      height,
    };

    Plotly.react(el, data, mergedLayout, {
      displayModeBar: false,
      responsive: true,
    });

    const observer = new ResizeObserver(() => {
      if (el) Plotly.Plots.resize(el);
    });
    observer.observe(el);

    return () => {
      observer.disconnect();
      Plotly.purge(el);
    };
  }, [data, layout, height]);

  return (
    <div className="panel">
      {(title || subtitle) && (
        <div className="panel-header">
          <div>
            {title && <h3 className="panel-title">{title}</h3>}
            {subtitle && (
              <p className="text-muted" style={{ margin: "2px 0 0", fontSize: 12 }}>
                {subtitle}
              </p>
            )}
          </div>
        </div>
      )}
      <div className="panel-body" style={{ padding: "8px 10px 10px" }}>
        <div ref={containerRef} style={{ width: "100%", height }} />
      </div>
    </div>
  );
}
