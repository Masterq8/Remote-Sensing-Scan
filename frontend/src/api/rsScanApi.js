import client from "./client";

export async function startScan(payload) {
  return client.post("/scan/start", payload);
}

export async function pauseScan() {
  return client.post("/scan/pause");
}

export async function stopScan() {
  return client.post("/scan/stop");
}

export async function fetchScanStatus() {
  return client.get("/scan/status");
}

export async function fetchLedger(params) {
  return client.get("/scan/ledger", { params });
}

export async function fetchStats() {
  return client.get("/scan/stats");
}

export async function fetchAlerts() {
  return client.get("/scan/alerts");
}

export async function fetchReasoning(filePath) {
  return client.get("/scan/reasoning", { params: { file_path: filePath } });
}

export function exportCsv() {
  const apiBase = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000/api";
  window.open(`${apiBase}/scan/export-csv`, "_blank");
}
