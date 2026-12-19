import { useEffect, useState } from "react";

export type Finding = {
  id: string; package: string; current_version: string; ecosystem: string; cve: string; ghsa: string;
  severity: string; title: string; manifest: string; portal_fixed_version: string; patched_version: string;
  source: string; status: string; note: string; selected: boolean;
};
export type Step = { key: string; label: string; status: string; detail: string; started?: number; ended?: number };
export type Check = { name: string; ok: boolean; warn?: boolean; detail: string };
export type Item = {
  id: string; package: string; ecosystem: string; manifest: string; from_version: string; to_version: string;
  severity: string; finding_ids: string[]; cves: string[]; major: boolean; status: string; steps: Step[];
  log: string[]; actions: string[]; action_labels: Record<string, string>; prompt: string; change: string;
  build_cmd: string; branch: string; worktree: string; diff_size: number; checks: Check[]; ai_assisted: boolean;
  ai_note: string; ai_attempts: number; baseline_green: boolean; last_build_log: string; pr_url: string;
  handoff_file: string;
};
export type RunEvent = { ts: number; level: string; msg: string; item: string | null };
export type Run = {
  id: string; repo: string; portal_key: string; created: number; options: Record<string, unknown>;
  phase: string; status: string; message: string; xls_file: string;
  xls_info: { header_row?: number; mapped?: Record<string, string>; rows?: number };
  findings: Finding[]; items: Item[]; events: RunEvent[]; base_branch: string; version: number;
};
export type RunSummary = {
  id: string; repo: string; portal_key: string; created: number; phase: string; status: string;
  findings: number; items: number; counts: Record<string, number>;
};
export type AppConfig = {
  config_file: string | null; demo: boolean;
  portal: { name: string; base_url: string; browser_channel: string }; portal_steps: number;
  github: { api_url: string; token_present: boolean };
  ai: { backend: string; model: string; escalation_model: string; auto_repair: boolean; max_steps: number; available: boolean };
  remediation: { min_severity: string; base_branch: string | null };
  demo_hint: { repo: string; portal_key: string } | null;
};
export type PortalStatus = { logged_in: boolean | null; busy: boolean; message: string };

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { headers: init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }, ...init });
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail ?? msg; } catch { /* ignore */ }
    throw new Error(msg);
  }
  return r.json();
}

export const api = {
  config: () => req<AppConfig>("/api/config"),
  runs: () => req<RunSummary[]>("/api/runs"),
  run: (id: string) => req<Run>(`/api/runs/${id}`),
  createRun: (repo: string, portal_key: string, options: Record<string, unknown>) =>
    req<Run>("/api/runs", { method: "POST", body: JSON.stringify({ repo, portal_key, options }) }),
  fetchPortal: (id: string) => req(`/api/runs/${id}/fetch`, { method: "POST" }),
  upload: (id: string, file: File) => {
    const fd = new FormData(); fd.append("file", file);
    return req(`/api/runs/${id}/upload`, { method: "POST", body: fd });
  },
  start: (id: string, selected: string[], options: Record<string, unknown>) =>
    req(`/api/runs/${id}/start`, { method: "POST", body: JSON.stringify({ selected, options }) }),
  decide: (id: string, item: string, action: string, payload: Record<string, unknown> = {}) =>
    req(`/api/runs/${id}/items/${item}/decision`, { method: "POST", body: JSON.stringify({ action, payload }) }),
  diff: (id: string, item: string) => req<{ diff: string; checks: Check[] }>(`/api/runs/${id}/items/${item}/diff`),
  portalStatus: (check = false) => req<PortalStatus>(`/api/portal/status${check ? "?check=true" : ""}`),
  portalLogin: () => req<PortalStatus>("/api/portal/login", { method: "POST" }),
  deleteRun: (id: string) => req(`/api/runs/${id}`, { method: "DELETE" }),
};

/** Live run state over Server-Sent Events, with polling fallback. */
export function useRun(id: string | undefined) {
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState<string>("");
  useEffect(() => {
    if (!id) return;
    let es: EventSource | null = null;
    let poll: ReturnType<typeof setInterval> | null = null;
    api.run(id).then(setRun).catch((e) => setError(String(e.message ?? e)));
    try {
      es = new EventSource(`/api/runs/${id}/stream`);
      es.onmessage = (m) => setRun(JSON.parse(m.data));
      es.onerror = () => {
        es?.close();
        if (!poll) poll = setInterval(() => api.run(id).then(setRun).catch(() => {}), 1500);
      };
    } catch {
      poll = setInterval(() => api.run(id).then(setRun).catch(() => {}), 1500);
    }
    return () => { es?.close(); if (poll) clearInterval(poll); };
  }, [id]);
  return { run, error };
}

export function usePortalStatus(autoCheck = true) {
  const [status, setStatus] = useState<PortalStatus>({ logged_in: null, busy: false, message: "" });
  useEffect(() => {
    let alive = true;
    api.portalStatus(autoCheck).then((s) => alive && setStatus(s)).catch(() => {});
    const t = setInterval(() => api.portalStatus().then((s) => alive && setStatus(s)).catch(() => {}), 2000);
    return () => { alive = false; clearInterval(t); };
  }, [autoCheck]);
  return {
    status,
    login: async () => setStatus(await api.portalLogin()),
    recheck: async () => setStatus(await api.portalStatus(true)),
  };
}

export const timeAgo = (ts: number) => {
  const s = Math.max(1, Math.round(Date.now() / 1000 - ts));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return new Date(ts * 1000).toLocaleDateString();
};
