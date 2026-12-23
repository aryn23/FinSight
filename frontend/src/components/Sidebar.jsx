import React from "react";
import { NavLink } from "react-router-dom";
import {
  LayoutDashboard,
  FileUp,
  MessageSquareText,
  TrendingUp,
  GitCompareArrows,
  X,
} from "lucide-react";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/upload", label: "Upload Report", icon: FileUp },
  { to: "/chat", label: "AI Research", icon: MessageSquareText },
  { to: "/analysis", label: "Financial Analysis", icon: TrendingUp },
  { to: "/compare", label: "Company Comparison", icon: GitCompareArrows },
];

export default function Sidebar({ apiOnline, open, onClose }) {
  return (
    <aside className={`sidebar ${open ? "open" : ""}`} aria-label="Primary navigation">
      <div className="sidebar-brand">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
          <div>
            <h1 className="brand-wordmark">FinSight</h1>
            <p className="brand-subtitle">Report Intelligence</p>
          </div>
          {open && (
            <button
              type="button"
              className="btn btn-sm"
              aria-label="Close navigation"
              onClick={onClose}
              style={{ background: "transparent", color: "#f3f0e9", borderColor: "rgba(243,240,233,0.2)" }}
            >
              <X size={14} />
            </button>
          )}
        </div>
      </div>

      <nav className="sidebar-nav">
        <div className="nav-section-label">Workspace</div>
        {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={onClose}
            className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
          >
            <Icon size={16} strokeWidth={1.75} />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="sidebar-footer">
        <div>
          <span className={`status-dot ${apiOnline ? "online" : "offline"}`} />
          API {apiOnline ? "Connected" : "Offline"}
        </div>
        <div style={{ marginTop: 4, opacity: 0.6 }}>FastAPI · v1</div>
      </div>
    </aside>
  );
}
