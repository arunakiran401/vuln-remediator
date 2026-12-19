import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { AlertTriangle, Download, FileSpreadsheet, GitPullRequest, Hand, Loader2, Play, RefreshCw, Upload } from "lucide-react";
import { api, AppConfig, Run, timeAgo } from "../api";
import FindingsTable from "../components/FindingsTable";
import ItemCard from "../components/ItemCard";
import PhaseStepper from "../components/PhaseStepper";
import PortalSession from "../components/PortalSession";
import { Modal, SeverityBadge, Stat, StatusBadge } from "../components/ui";
import { useRun } from "../api";

export default function RunView({ cfg }: { cfg: AppConfig }) {
  const { id } = useParams();
  const { run, error } = useRun(id);
  if (error) return <div className="card p-6 text-rose-700">{error}</div>;
  if (!run) return <div className="flex items-center gap-2 text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />Loading…</div>;
  return <RunBody run={run} cfg={cfg} />;
}

function RunBody({ run, cfg }: { run: Run; cfg: AppConfig }) {
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [autoRepair, setAutoRepair] = useState<boolean>(Boolean(run.options.auto_repair));
  const [starting, setStarting] = useState(false);
  const [err, setErr] = useState("");
  const [bulk, setBulk] = useState(false);
  const [file, setFile] = useState<File | null>(null);

  useEffect(() => {  // initialise selection once findings arrive
    if (run.status === "awaiting_selection" && selected.size === 0)
      setSelected(new Set(run.findings.filter((f) => f.selected).map((f) => f.id)));
  }, [run.status, run.findings.length]); // eslint-disable-line react-hooks/exhaustive-deps

  const reviewing = run.status === "awaiting_selection";
  const pkgCount = useMemo(() => new Set(run.findings.filter((f) => selected.has(f.id)).map((f) => `${f.ecosystem}:${f.manifest}:${f.package.toLowerCase()}`)).size, [selected, run.findings]);
  const counts = (s: string) => run.items.filter((i) => i.status === s).length;
  const needsYou = run.items.filter((i) => i.status === "needs_decision" || i.status === "ready_for_pr");
  const ready = run.items.filter((i) => i.status === "ready_for_pr");
  const rest = run.items.filter((i) => !needsYou.includes(i));
  const sevCount = (s: string) => run.findings.filter((f) => f.severity === s).length;

  const start = async () => {
    setStarting(true); setErr("");
    try { await api.start(run.id, [...selected], { auto_repair: autoRepair }); }
    catch (e) { setErr((e as Error).message); }
    setStarting(false);
  };
  const bulkPr = async () => {
    for (const it of ready) { try { await api.decide(run.id, it.id, "create_pr"); } catch { /* shown per item */ } }
    setBulk(false);
  };

  return <div className="space-y-6">
    {/* header */}
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div>
        <div className="flex items-center gap-3">
          <h1 className="font-mono text-xl font-semibold text-slate-900">{run.repo}</h1>
          <StatusBadge s={run.status} />
        </div>
        <div className="mt-1 text-sm text-slate-500">
          {run.portal_key && <>Portal key <span className="font-mono">{run.portal_key}</span> · </>}
          Run {run.id} · started {timeAgo(run.created)}{run.base_branch && <> · base <span className="font-mono">{run.base_branch}</span></>}
        </div>
      </div>
      <div className="flex gap-2">
        {ready.length > 1 && <button className="btn-success" onClick={() => setBulk(true)}><GitPullRequest className="h-4 w-4" />Create {ready.length} PRs</button>}
        {run.findings.length > 0 && <a className="btn-secondary" href={`/api/runs/${run.id}/report.csv`}><Download className="h-4 w-4" />Export report</a>}
      </div>
    </div>

    <PhaseStepper run={run} />

    <div className="grid gap-6 2xl:grid-cols-[1fr_320px]">
      <div className="min-w-0 space-y-6">
        {/* intake states */}
        {run.status === "error" && run.items.length === 0 && <div className="card border-rose-200 p-5">
          <div className="flex items-center gap-2 font-medium text-rose-800"><AlertTriangle className="h-4 w-4" />Couldn't get vulnerabilities</div>
          <p className="mt-1 text-sm text-slate-600">{run.message}</p>
          <div className="mt-4 space-y-3">
            <PortalSession name={cfg.portal.name} compact />
            <div className="flex flex-wrap items-center gap-3">
              <button className="btn-primary" onClick={() => api.fetchPortal(run.id)}><RefreshCw className="h-4 w-4" />Retry portal fetch</button>
              <label className="btn-secondary cursor-pointer"><FileSpreadsheet className="h-4 w-4" />{file ? file.name : "Upload export instead"}
                <input type="file" className="hidden" accept=".xlsx,.xls,.csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
              {file && <button className="btn-secondary" onClick={() => api.upload(run.id, file)}><Upload className="h-4 w-4" />Use file</button>}
            </div>
          </div>
        </div>}
        {(run.status === "working" || run.status === "created") && <div className="card flex items-center gap-3 p-6 text-slate-600">
          <Loader2 className="h-5 w-5 animate-spin text-indigo-600" />
          <div><div className="font-medium text-slate-800">{run.phase === "portal" ? `Connecting to ${cfg.portal.name}…` : run.phase === "vulns" ? "Reading the export…" : "Looking up fix versions in Dependabot…"}</div>
            <div className="text-sm">{run.events.at(-1)?.msg}</div></div>
        </div>}

        {/* summary */}
        {run.findings.length > 0 && <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          <Stat label="Vulnerabilities" value={run.findings.length} />
          <Stat label="Critical / High" value={<span>{sevCount("critical")} <span className="text-slate-300">/</span> {sevCount("high")}</span>} tone="text-rose-700" />
          <Stat label="Fix found" value={run.findings.filter((f) => f.status === "resolved").length} tone="text-emerald-700" />
          <Stat label="Needs triage" value={run.findings.filter((f) => f.status !== "resolved").length} tone="text-amber-700" />
          <Stat label="PRs created" value={counts("pr_created")} tone="text-indigo-700" />
        </div>}

        {/* review gate */}
        {reviewing && <div className="card border-amber-300 p-5 ring-1 ring-amber-100">
          <div className="flex flex-wrap items-center gap-4">
            <Hand className="h-5 w-5 text-amber-600" />
            <div className="flex-1">
              <div className="font-medium text-slate-900">Review what to fix</div>
              <div className="text-sm text-slate-600">Each package gets its own branch, build and PR. Rows without a confirmed fix stay in triage.</div>
            </div>
            <label className="flex items-center gap-2 text-sm text-slate-600">
              <input type="checkbox" checked={autoRepair} disabled={!cfg.ai.available} onChange={(e) => setAutoRepair(e.target.checked)} />
              Auto-repair with Claude
            </label>
            <button className="btn-primary" disabled={!selected.size || starting} onClick={start}>
              {starting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}Remediate {pkgCount} package{pkgCount === 1 ? "" : "s"}
            </button>
          </div>
          {err && <div className="mt-3 text-sm text-rose-700">{err}</div>}
        </div>}

        {/* remediation board */}
        {run.items.length > 0 && <>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-medium text-slate-900">Remediation</span>
            {(["running", "queued", "needs_decision", "ready_for_pr", "pr_created", "skipped", "failed"] as const).map((s) => counts(s) ? <span key={s} className="flex items-center gap-1"><StatusBadge s={s} /><span className="text-slate-500">{counts(s)}</span></span> : null)}
          </div>
          {needsYou.length > 0 && <div className="space-y-4">
            <div className="flex items-center gap-2 text-sm font-semibold text-amber-800"><Hand className="h-4 w-4" />Waiting on you ({needsYou.length})</div>
            {needsYou.map((it) => <ItemCard key={it.id} runId={run.id} item={it} aiAvailable={cfg.ai.available} />)}
          </div>}
          {rest.length > 0 && <div className="space-y-4">
            {needsYou.length > 0 && <div className="text-sm font-semibold text-slate-500">Other packages</div>}
            {rest.map((it) => <ItemCard key={it.id} runId={run.id} item={it} aiAvailable={cfg.ai.available} />)}
          </div>}
        </>}

        {run.findings.length > 0 && <div>
          <div className="mb-2 flex items-center justify-between">
            <div className="text-sm font-semibold text-slate-900">Vulnerabilities from portal</div>
            {run.xls_info.mapped && <div className="text-xs text-slate-400" title={JSON.stringify(run.xls_info.mapped)}>
              {run.xls_file.split("/").pop()} · header row {run.xls_info.header_row} · {Object.keys(run.xls_info.mapped).length} columns mapped</div>}
          </div>
          <FindingsTable findings={run.findings} selected={reviewing ? selected : new Set(run.findings.filter((f) => f.selected).map((f) => f.id))}
            onChange={setSelected} editable={reviewing} />
        </div>}
      </div>

      {/* activity */}
      <aside className="card h-fit 2xl:sticky 2xl:top-6">
        <div className="border-b border-slate-200 px-4 py-3 text-sm font-semibold">Activity</div>
        <ol className="max-h-[70vh] space-y-2.5 overflow-y-auto px-4 py-3">
          {[...run.events].reverse().slice(0, 150).map((e, i) => {
            const it = run.items.find((x) => x.id === e.item);
            return <li key={i} className="text-xs">
              <div className="flex items-center gap-1.5 text-slate-400">
                <span className={`h-1.5 w-1.5 rounded-full ${e.level === "error" ? "bg-rose-500" : e.level === "warn" ? "bg-amber-500" : "bg-slate-300"}`} />
                {new Date(e.ts * 1000).toLocaleTimeString()}{it && <span className="font-medium text-slate-600">· {it.package}</span>}
              </div>
              <div className={`mt-0.5 whitespace-pre-wrap break-words ${e.level === "error" ? "text-rose-700" : e.level === "warn" ? "text-amber-800" : "text-slate-700"}`}>{e.msg.length > 280 ? e.msg.slice(0, 280) + "…" : e.msg}</div>
            </li>;
          })}
        </ol>
      </aside>
    </div>

    <Modal open={bulk} onClose={() => setBulk(false)} title="Create pull requests">
      <p className="text-sm text-slate-600">These packages passed build and policy checks. One PR will be opened per package:</p>
      <ul className="mt-3 space-y-1.5 text-sm">{ready.map((i) => <li key={i.id} className="flex items-center gap-2"><SeverityBadge s={i.severity} /><span className="font-medium">{i.package}</span><span className="font-mono text-xs text-slate-500">{i.from_version} → {i.to_version}</span>{i.ai_assisted && <span className="text-xs text-violet-700">AI-assisted</span>}</li>)}</ul>
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn-secondary" onClick={() => setBulk(false)}>Cancel</button>
        <button className="btn-success" onClick={bulkPr}><GitPullRequest className="h-4 w-4" />Approve & create {ready.length} PRs</button>
      </div>
    </Modal>
  </div>;
}
