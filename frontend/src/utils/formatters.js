export function formatFileSize(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let idx = 0;
  while (value >= 1024 && idx < units.length - 1) {
    value /= 1024;
    idx += 1;
  }
  return `${value.toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}

export function formatDate(isoString) {
  if (!isoString) return "—";
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  return date.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatFinancialValue(value, currency = null, unit = null) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) {
    return "Unavailable";
  }
  const num = Number(value);
  const absFormatted = Math.abs(num).toLocaleString(
    currency === "INR" ? "en-IN" : "en-US",
    { minimumFractionDigits: 2, maximumFractionDigits: 2 }
  );
  const sign = num < 0 ? "-" : "";
  const currPrefix =
    currency === "INR"
      ? "₹"
      : currency === "USD"
      ? "$"
      : currency === "EUR"
      ? "€"
      : currency === "GBP"
      ? "£"
      : currency
      ? `${currency} `
      : "";
  const unitSuffix = unit ? ` ${unit}` : "";
  return `${sign}${currPrefix}${absFormatted}${unitSuffix}`;
}

export function formatRatioValue(ratio) {
  if (!ratio || ratio.status !== "calculated" || ratio.value === null || ratio.value === undefined) {
    return "Unavailable";
  }
  const val = Number(ratio.value);
  if (ratio.unit === "percent") return `${val.toFixed(2)}%`;
  if (ratio.unit === "times") return `${val.toFixed(2)}×`;
  return val.toFixed(2);
}

export function formatMetricLabel(key) {
  if (!key) return "—";
  return key
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}
