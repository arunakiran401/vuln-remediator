import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, FileSpreadsheet, FlaskConical, GitBranch, KeyRound, Upload } from "lucide-react";
import { api, AppConfig } from "../api";
import PortalSession from "../components/PortalSession";

export default function NewRun({ cfg }: { cfg: AppConfig }) {
  const nav = useNavigate();
  const [repo, setRepo] = useState("");
  const [key, setKey] = useState("");
  const [minSev, setMinSev] = useState(cfg.remediation.min_severity || "low");
  const [autoRepair, setAutoRepair] = useState(cfg.ai.auto_repair);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const go = async (mode: "portal" | "upload") => {
    setErr("");
    if (!/^[\w.-]+\/[\w.-]+$/.test(repo.trim())) return setErr("Enter the repo as owner/name, e.g. acme/payments-api");
    if (mode === "upload" && !file) return setErr("Choose an exported .xlsx / .xls / .csv file");
    setBusy(true);
    try {
      const run = await api.createRun(repo.trim(), key.trim(), { min_severity: minSev, auto_repair: autoRepair });
      if (mode === "portal") await api.fetchPortal(run.id); else await api.upload(run.id, file!);
      nav(`/runs/${run.id}`);
    } catch (e) { setErr((e as Error).message); setBusy(false); }
  };

  return <div className="mx-auto max-w-3xl space-y-6">
    <div>
      <h1 className="text-2xl font-semibold text-slate-900">New remediation</h1>
      <p className="mt-1 text-sm text-slate-500">Pull the repo's vulnerabilities from the reporting portal, confirm fix versions with Dependabot, and let the agent prepare tested fixes for your approval.</p>
    </div>

    {cfg.demo_hint && <div className="flex items-center justify-between rounded-xl border border-violet-200 bg-violet-50 px-4 py-3 text-sm">
      <span className="flex items-center gap-2 text-violet-900"><FlaskConical className="h-4 w-4" />Demo mode — mock portal, sample repo, fake GitHub. No credentials needed.</span>
      <button className="btn-secondary py-1" onClick={() => { setRepo(cfg.demo_hint!.repo); setKey(cfg.demo_hint!.portal_key); }}>Use demo values</button>
    </div>}

    <div className="card space-y-5 p-6">
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label className="label" htmlFor="repo"><GitBranch className="mr-1 inline h-3.5 w-3.5" />Repository</label>
          <input id="repo" className="input font-mono" placeholder="owner/name" value={repo} onChange={(e) => setRepo(e.target.value)} />
        </div>
        <div>
          <label className="label" htmlFor="key"><KeyRound className="mr-1 inline h-3.5 w-3.5" />Portal application key</label>
          <input id="key" className="input font-mono" placeholder="e.g. APP-1042 (defaults to repo name)" value={key} onChange={(e) => setKey(e.target.value)} />
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label className="label" htmlFor="sev">Pre-select severity ≥</label>
          <select id="sev" className="input" value={minSev} onChange={(e) => setMinSev(e.target.value)}>
            {["critical", "high", "medium", "low"].map((s) => <option key={s}>{s}</option>)}
          </select>
        </div>
        <div>
          <span className="label">When a build breaks</span>
          <label className="flex items-center gap-2 rounded-lg border border-slate-300 px-3 py-2 text-sm">
            <input type="checkbox" checked={autoRepair} disabled={!cfg.ai.available} onChange={(e) => setAutoRepair(e.target.checked)} />
            Let Claude try a repair automatically {!cfg.ai.available && <span className="text-xs text-slate-400">(AI not configured)</span>}
          </label>
        </div>
      </div>

      <div>
        <span className="label">Reporting portal</span>
        <PortalSession name={cfg.portal.name} />
      </div>
      <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 pt-5">
        <button className="btn-primary" disabled={busy} onClick={() => go("portal")}>Connect & fetch vulnerabilities<ArrowRight className="h-4 w-4" /></button>
        <span className="text-sm text-slate-400">or</span>
        <label className="btn-secondary cursor-pointer">
          <FileSpreadsheet className="h-4 w-4" />{file ? file.name : "Choose exported XLS"}
          <input type="file" accept=".xlsx,.xls,.csv" className="hidden" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>
        {file && <button className="btn-secondary" disabled={busy} onClick={() => go("upload")}><Upload className="h-4 w-4" />Use this file</button>}
      </div>
      {err && <div className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{err}</div>}
    </div>
  </div>;
}
