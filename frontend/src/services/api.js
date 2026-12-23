import axios from "axios";

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 60000,
});

export function extractApiError(error) {
  if (error?.response?.data?.detail) {
    const detail = error.response.data.detail;
    return typeof detail === "string" ? detail : JSON.stringify(detail);
  }
  if (error?.code === "ECONNABORTED") {
    return "The request timed out while waiting for the backend server.";
  }
  if (error?.message === "Network Error") {
    return `Unable to reach the FinSight API at ${API_BASE_URL}. Confirm the FastAPI server is running.`;
  }
  return error?.message || "An unexpected error occurred.";
}

export async function checkHealth() {
  const { data } = await apiClient.get("/health");
  return data;
}

export async function listReports() {
  const { data } = await apiClient.get("/api/v1/reports");
  return Array.isArray(data) ? data : [];
}

export async function getReportSummary(reportId) {
  const { data } = await apiClient.get(`/api/v1/reports/${encodeURIComponent(reportId)}`);
  return data;
}

export async function uploadReport(file, onUploadProgress) {
  const formData = new FormData();
  formData.append("file", file);
  const { data } = await apiClient.post("/api/v1/reports/upload", formData, {
    headers: { "Content-Type": "multipart/form-data" },
    onUploadProgress: (evt) => {
      if (onUploadProgress && evt.total) {
        onUploadProgress(Math.round((evt.loaded * 100) / evt.total));
      }
    },
  });
  return data;
}

export async function extractReport(reportId, reextract = false) {
  const { data } = await apiClient.post(
    `/api/v1/reports/${encodeURIComponent(reportId)}/extract`,
    null,
    { params: { reextract } }
  );
  return data;
}

export async function getExtractedText(reportId) {
  const { data } = await apiClient.get(
    `/api/v1/reports/${encodeURIComponent(reportId)}/extracted-text`
  );
  return data;
}

export async function chunkReport(reportId, options = {}) {
  const { data } = await apiClient.post(
    `/api/v1/reports/${encodeURIComponent(reportId)}/chunk`,
    null,
    { params: options }
  );
  return data;
}

export async function indexReport(reportId) {
  const { data } = await apiClient.post(
    `/api/v1/reports/${encodeURIComponent(reportId)}/index`
  );
  return data;
}

export async function searchReports({ query, reportId = null, topK = 5 }) {
  const { data } = await apiClient.post("/api/v1/search", {
    query,
    report_id: reportId || null,
    top_k: topK,
  });
  return data;
}

export async function askQuestion({ question, reportId = null, topK = 5 }) {
  const { data } = await apiClient.post("/api/v1/chat/ask", {
    question,
    report_id: reportId || null,
    top_k: topK,
  });
  return data;
}

export async function runFinancialAnalysis(reportId, params = {}) {
  const { data } = await apiClient.post(
    `/api/v1/reports/${encodeURIComponent(reportId)}/financial-analysis`,
    null,
    { params }
  );
  return data;
}

export async function getFinancialAnalysis(reportId) {
  const { data } = await apiClient.get(
    `/api/v1/reports/${encodeURIComponent(reportId)}/financial-analysis`
  );
  return data;
}

export async function compareReports({ reportIds, statementScope, periodType }) {
  const params = new URLSearchParams();
  reportIds.forEach((id) => params.append("report_ids", id));
  if (statementScope) params.append("statement_scope", statementScope);
  if (periodType) params.append("period_type", periodType);

  const { data } = await apiClient.get(`/api/v1/reports/compare?${params.toString()}`);
  return data;
}

export { API_BASE_URL };
