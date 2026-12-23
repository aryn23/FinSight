import React, { useRef, useState } from "react";
import { UploadCloud, FileText } from "lucide-react";
import { formatFileSize } from "../utils/formatters";
import { ErrorState } from "./StateViews";

const MAX_FILE_BYTES = 50 * 1024 * 1024;

export default function ReportUpload({ onUpload, uploading, progress, error }) {
  const inputRef = useRef(null);
  const [dragging, setDragging] = useState(false);
  const [selectedFile, setSelectedFile] = useState(null);
  const [validationError, setValidationError] = useState("");

  function validateAndSelect(file) {
    setValidationError("");
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setSelectedFile(null);
      setValidationError("Only PDF files (.pdf) are accepted for annual reports.");
      return;
    }
    if (file.size === 0) {
      setSelectedFile(null);
      setValidationError("The selected file is empty.");
      return;
    }
    if (file.size > MAX_FILE_BYTES) {
      setSelectedFile(null);
      setValidationError("File exceeds the 50 MB maximum upload limit.");
      return;
    }
    setSelectedFile(file);
  }

  function handleDrop(event) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files?.[0];
    validateAndSelect(file);
  }

  function handleSubmit(event) {
    event.preventDefault();
    if (!selectedFile || uploading) return;
    onUpload(selectedFile);
  }

  return (
    <form onSubmit={handleSubmit}>
      <div
        role="button"
        tabIndex={0}
        aria-label="Upload PDF annual report"
        className={`dropzone ${dragging ? "dragging" : ""}`}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,application/pdf"
          hidden
          onChange={(e) => validateAndSelect(e.target.files?.[0])}
        />
        <UploadCloud size={28} style={{ color: "var(--forest)", marginBottom: 10 }} />
        <p style={{ margin: 0, fontWeight: 600, fontSize: 15 }}>
          Drag and drop an annual report PDF here
        </p>
        <p className="text-muted" style={{ margin: "6px 0 0", fontSize: 13 }}>
          or click to browse · PDF only · Maximum 50 MB · Validated via file signature
        </p>
      </div>

      {selectedFile && (
        <div
          className="panel section-gap"
          style={{
            padding: "14px 16px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
            flexWrap: "wrap",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <FileText size={18} style={{ color: "var(--forest)" }} />
            <div>
              <div style={{ fontWeight: 600 }}>{selectedFile.name}</div>
              <div className="mono text-muted" style={{ fontSize: 11.5 }}>
                {formatFileSize(selectedFile.size)}
              </div>
            </div>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className="btn btn-sm"
              disabled={uploading}
              onClick={() => {
                setSelectedFile(null);
                setValidationError("");
                if (inputRef.current) inputRef.current.value = "";
              }}
            >
              Clear
            </button>
            <button type="submit" className="btn btn-primary btn-sm" disabled={uploading}>
              {uploading ? `Uploading (${progress}%)…` : "Upload Report"}
            </button>
          </div>
        </div>
      )}

      {uploading && (
        <div className="section-gap">
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              fontSize: 12,
              marginBottom: 6,
            }}
            className="mono text-muted"
          >
            <span>Uploading to FinSight API…</span>
            <span>{progress}%</span>
          </div>
          <div className="progress-track">
            <div className="progress-fill" style={{ width: `${progress}%` }} />
          </div>
        </div>
      )}

      {(validationError || error) && (
        <div className="section-gap">
          <ErrorState message={validationError || error} />
        </div>
      )}
    </form>
  );
}
