import { useState } from "react";
import { Bot, Copy, ExternalLink, FileDiff, GitPullRequest, Hand, Laptop, RotateCcw, ScrollText, SkipForward, Trash2, Zap } from "lucide-react";
import { api, Check, Item } from "../api";
import { AiPill, MajorPill, Modal, SeverityBadge, StatusBadge, StepIcon } from "./ui";

const ICON: Record<string, JSX.Element> = {
  create_pr: <GitPullRequest className="h-4 w-4" />, ai_repair: <Bot className="h-4 w-4" />,
  ai_repair_escalate: <Zap className="h-4 w-4" />, retry_build: <RotateCcw className="h-4 w-4" />,
  handoff: <Laptop className="h-4 w-4" />, resume: <RotateCcw className="h-4 w-4" />,
  skip: <SkipForward className="h-4 w-4" />, discard: <Trash2 className="h-4 w-4" />,
};
const PRIMARY = new Set(["create_pr", "ai_repair", "resume"]);

export default function ItemCard({ runId, item, aiAvailable }: { runId: string; item: Item; aiAvailable: boolean }) {
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [showLog, setShowLog] = useState(false);
  const [diff, setDiff] = useState<{ diff: string; checks: Check[] } | null>(null);
  const [draft, setDraft] = useState(false);
  const [confirmPr, setConfirmPr] = useState(false);

  const act = async (a: string) => {
    if (a === "create_pr" && !confirmPr) { await openDiff(); setConfirmPr(true); return; }
    setBusy(a); setErr("");
    try { await api.decide(runId, item.id, a, a === "create_pr" ? { draft } : {}); setConfirmPr(false); setDiff(null); }
    catch (e) { setErr((e as Error).message); }
    finally { setBusy(""); }
  };
  const openDiff = async () => setDiff(await api.diff(runId, item.id));

  const tone = item.status === "needs_decision" ? "border-amber-300 ring-1 ring-amber-200"
    : item.status === "ready_for_pr" ? "border-emerald-300 ring-1 ring-emerald-100" : "";

  return <div className={`card ${tone}`}>
    <div className="flex flex-wrap items-start justify-between gap-3 px-5 pt-4">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-base font-semibold text-slate-900">{item.package}</span>
          <SeverityBadge s={item.severity} />
          {item.major && <MajorPill />}{item.ai_assisted && <AiPill />}
        </div>
        <div className="mt-1 font-mono text-xs text-slate-500">
          {item.ecosystem} · {item.manifest || "locating manifest…"} · <span>{item.from_version || "?"}</span> → <span className="font-semibold text-emerald-700">{item.to_version}</span>
        </div>
        {item.cves.length > 0 && <div className="mt-1 text-xs text-slate-500">{item.cves.join(" · ")}</div>}
      </div>
      <StatusBadge s={item.status} />
    </div>

    {/* step progress */}
    <div className="mt-4 grid grid-cols-7 gap-1 px-5">
      {item.steps.map((s, i) => <div key={s.key} className="flex flex-col items-center text-center" title={s.detail}>
        <div className="flex w-full items-center">
          <div className={`h-0.5 flex-1 ${i === 0 ? "invisible" : s.status === "pending" ? "bg-slate-200" : "bg-emerald-400"}`} />
          <StepIcon status={s.status} className="h-5 w-5 mx-1" />
          <div className={`h-0.5 flex-1 ${i === item.steps.length - 1 ? "invisible" : item.steps[i + 1].status === "pending" ? "bg-slate-200" : "bg-emerald-400"}`} />
        </div>
        <div className={`mt-1 text-[11px] leading-tight ${s.status === "pending" ? "text-slate-400" : "text-slate-700"}`}>{s.label}</div>
        {s.detail && s.status !== "pending" && <div className="mt-0.5 line-clamp-2 text-[10px] text-slate-400">{s.detail}</div>}
      </div>)}
    </div>

    {/* human in the loop */}
    {(item.status === "needs_decision" || item.status === "ready_for_pr") && <div className={`mx-5 mt-4 rounded-lg border px-4 py-3 ${item.status === "needs_decision" ? "border-amber-200 bg-amber-50" : "border-emerald-200 bg-emerald-50"}`}>
      <div className="flex items-start gap-2 text-sm">
        <Hand className={`mt-0.5 h-4 w-4 shrink-0 ${item.status === "needs_decision" ? "text-amber-700" : "text-emerald-700"}`} />
        <div className="flex-1">
          <div className="font-medium text-slate-900">{item.status === "ready_for_pr" ? "Your approval is needed" : "Your decision is needed"}</div>
          <div className="text-slate-700">{item.prompt}</div>
          {item.handoff_file && item.actions.includes("resume") && <button className="mt-2 inline-flex items-center gap-1 rounded bg-white px-2 py-1 font-mono text-xs text-slate-700 ring-1 ring-slate-200"
            onClick={() => navigator.clipboard?.writeText(item.worktree)}><Copy className="h-3 w-3" />{item.worktree}</button>}
          {!aiAvailable && item.status === "needs_decision" && <div className="mt-1 text-xs text-slate-500">Claude repair unavailable — set ANTHROPIC_API_KEY or ai.backend: claude-code.</div>}
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {item.actions.map((a) => <button key={a} disabled={!!busy} onClick={() => act(a)}
          className={a === "create_pr" ? "btn-success" : PRIMARY.has(a) ? "btn-primary" : a === "discard" || a === "skip" ? "btn-danger" : "btn-secondary"}>
          {ICON[a]}{busy === a ? "Working…" : item.action_labels[a] ?? a}</button>)}
        {item.diff_size > 0 && <button className="btn-ghost" onClick={openDiff}><FileDiff className="h-4 w-4" />View diff</button>}
      </div>
      {err && <div className="mt-2 text-sm text-rose-700">{err}</div>}
    </div>}

    {item.pr_url && <div className="mx-5 mt-4 flex items-center justify-between rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm">
      <span className="flex items-center gap-2 font-medium text-emerald-800"><GitPullRequest className="h-4 w-4" />Pull request opened</span>
      <a className="flex items-center gap-1 text-indigo-700 hover:underline" href={item.pr_url} target="_blank" rel="noreferrer">View PR <ExternalLink className="h-3.5 w-3.5" /></a>
    </div>}

    <div className="mt-3 flex items-center gap-2 border-t border-slate-100 px-5 py-2.5 text-sm">
      <button className="btn-ghost px-2 py-1" onClick={() => setShowLog((v) => !v)}><ScrollText className="h-4 w-4" />{showLog ? "Hide" : "Show"} log ({item.log.length})</button>
      {item.diff_size > 0 && item.status !== "needs_decision" && item.status !== "ready_for_pr" && <button className="btn-ghost px-2 py-1" onClick={openDiff}><FileDiff className="h-4 w-4" />Diff</button>}
      {item.branch && <span className="ml-auto font-mono text-xs text-slate-400">{item.branch}</span>}
    </div>
    {showLog && <pre className="max-h-72 overflow-auto rounded-b-xl bg-slate-950 px-5 py-3 font-mono text-[11.5px] leading-relaxed text-slate-200 whitespace-pre-wrap">{item.log.join("\n")}</pre>}

    <Modal wide open={!!diff} onClose={() => { setDiff(null); setConfirmPr(false); }}
      title={<span className="flex items-center gap-2"><FileDiff className="h-4 w-4" />{item.package} → {item.to_version}</span>}>
      {diff && <>
        <div className="mb-4 grid gap-2 sm:grid-cols-2">
          {diff.checks.map((c) => <div key={c.name} className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-sm ${!c.ok ? "border-rose-200 bg-rose-50" : c.warn ? "border-amber-200 bg-amber-50" : "border-emerald-200 bg-emerald-50"}`}>
            <StepIcon status={!c.ok ? "failed" : c.warn ? "waiting" : "done"} />
            <div><div className="font-medium">{c.name}</div>{c.detail && <div className="text-xs text-slate-600">{c.detail}</div>}</div>
          </div>)}
        </div>
        {item.ai_note && <div className="mb-4 rounded-lg border border-violet-200 bg-violet-50 p-3 text-sm"><div className="mb-1 flex items-center gap-1 font-medium text-violet-900"><Bot className="h-4 w-4" />What Claude changed</div><div className="whitespace-pre-wrap text-violet-900/80">{item.ai_note}</div></div>}
        <DiffView text={diff.diff} />
        {confirmPr && <div className="mt-4 flex flex-wrap items-center justify-end gap-3 border-t border-slate-200 pt-4">
          <label className="flex items-center gap-2 text-sm text-slate-600"><input type="checkbox" checked={draft} onChange={(e) => setDraft(e.target.checked)} />Open as draft</label>
          <button className="btn-secondary" onClick={() => { setDiff(null); setConfirmPr(false); }}>Cancel</button>
          <button className="btn-success" disabled={!!busy} onClick={() => act("create_pr")}><GitPullRequest className="h-4 w-4" />{busy ? "Creating…" : "Approve & create PR"}</button>
        </div>}
      </>}
    </Modal>
  </div>;
}

function DiffView({ text }: { text: string }) {
  const files = text.split(/^(?=diff --git )/m).filter(Boolean);
  const [open, setOpen] = useState<Record<number, boolean>>({});
  if (!files.length) return <div className="text-sm text-slate-500">No changes.</div>;
  return <div className="space-y-3">
    {files.map((f, idx) => {
      const name = f.match(/^diff --git a\/(\S+)/)?.[1] ?? `file ${idx}`;
      const lock = /lock|\.lock$/.test(name);
      const lines = f.split("\n");
      const add = lines.filter((l) => l.startsWith("+") && !l.startsWith("+++")).length;
      const del = lines.filter((l) => l.startsWith("-") && !l.startsWith("---")).length;
      const show = open[idx] ?? !lock;
      return <div key={idx} className="overflow-hidden rounded-lg border border-slate-200">
        <button className="flex w-full items-center justify-between bg-slate-50 px-3 py-2 text-left font-mono text-xs" onClick={() => setOpen({ ...open, [idx]: !show })}>
          <span>{name}{lock && <span className="ml-2 font-sans text-slate-400">(lockfile)</span>}</span>
          <span><span className="text-emerald-700">+{add}</span> <span className="text-rose-700">−{del}</span> <span className="ml-2 text-slate-400">{show ? "hide" : "show"}</span></span>
        </button>
        {show && <pre className="max-h-96 overflow-auto font-mono text-[11.5px] leading-5">
          {lines.slice(4).map((l, i) => <div key={i} className={l.startsWith("+") ? "bg-emerald-50 text-emerald-900" : l.startsWith("-") ? "bg-rose-50 text-rose-900" : l.startsWith("@@") ? "bg-sky-50 text-sky-800" : "text-slate-600"}>
            <span className="px-3">{l || " "}</span></div>)}
        </pre>}
      </div>;
    })}
  </div>;
}
