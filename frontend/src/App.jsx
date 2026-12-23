import React, { useEffect, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { Menu } from "lucide-react";
import Sidebar from "./components/Sidebar";
import Dashboard from "./pages/Dashboard";
import UploadReport from "./pages/UploadReport";
import ReportWorkspace from "./pages/ReportWorkspace";
import AiResearch from "./pages/AiResearch";
import FinancialAnalysis from "./pages/FinancialAnalysis";
import CompanyComparison from "./pages/CompanyComparison";
import { checkHealth } from "./services/api";

export default function App() {
  const [apiOnline, setApiOnline] = useState(false);
  const [navOpen, setNavOpen] = useState(false);

  useEffect(() => {
    let active = true;
    const ping = async () => {
      try {
        await checkHealth();
        if (active) setApiOnline(true);
      } catch {
        if (active) setApiOnline(false);
      }
    };
    ping();
    const id = setInterval(ping, 30000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);

  return (
    <div className="app-shell">
      <Sidebar apiOnline={apiOnline} open={navOpen} onClose={() => setNavOpen(false)} />

      <div className="main-area">
        <div className="mobile-bar">
          <span className="brand-wordmark" style={{ fontSize: 20 }}>
            FinSight
          </span>
          <button
            type="button"
            className="btn btn-sm"
            aria-label="Open navigation"
            onClick={() => setNavOpen(true)}
            style={{ background: "transparent", color: "#f3f0e9", borderColor: "rgba(243,240,233,0.25)" }}
          >
            <Menu size={16} />
          </button>
        </div>

        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/upload" element={<UploadReport />} />
          <Route path="/reports/:reportId" element={<ReportWorkspace />} />
          <Route path="/chat" element={<AiResearch />} />
          <Route path="/analysis" element={<FinancialAnalysis />} />
          <Route path="/compare" element={<CompanyComparison />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </div>
    </div>
  );
}
