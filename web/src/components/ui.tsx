import { ReactNode } from "react";
import { AlertTriangle, Bot, CheckCircle2, Circle, CircleDashed, Hand, Loader2, MinusCircle, XCircle } from "lucide-react";

const SEV: Record<string, string> = {
  critical: "bg-rose-100 text-rose-800 ring-rose-200",
  high: "bg-orange-100 text-orange-800 ring-orange-200",
  medium: "bg-amber-100 text-amber-800 ring-amber-200",
  moderate: "bg-amber-100 text-amber-800 ring-amber-200",
  low: "bg-sky-100 text-sky-800 ring-sky-200",
};
export function SeverityBadge({ s }: { s: string }) {
  return <span className={`inline-flex rounded-md px-2 py-0.5 text-xs font-semibold capitalize ring-1 ring-inset ${SEV[s] ?? "bg-slate-100 text-slate-700 ring-slate-200"}`}>{s}</span>;
}

const STATUS: Record<string, [string, string]> = {
  queued: ["Queued", "bg-slate-100 text-slate-600"],
  running: ["Running", "bg-indigo-100 text-indigo-700"],
  needs_decision: ["Needs you", "bg-amber-100 text-amber-800"],
  ready_for_pr: ["Ready for PR", "bg-emerald-100 text-emerald-800"],
  pr_created: ["PR created", "bg-emerald-600 text-white"],
  skipped: ["Skipped", "bg-slate-100 text-slate-500"],
  failed: ["Failed", "bg-rose-100 text-rose-700"],
  created: ["New", "bg-slate-100 text-slate-600"],
  working: ["Working", "bg-indigo-100 text-indigo-700"],
  awaiting_selection: ["Review needed", "bg-amber-100 text-amber-800"],
  remediating: ["Remediating", "bg-indigo-100 text-indigo-700"],
  done: ["Done", "bg-emerald-100 text-emerald-800"],
  error: ["Error", "bg-rose-100 text-rose-700"],
  resolved: ["Fix found", "bg-emerald-50 text-emerald-700"],
  no_fix: ["No fix yet", "bg-slate-100 text-slate-600"],
  unmatched: ["Unmatched", "bg-amber-50 text-amber-700"],
};
export function StatusBadge({ s }: { s: string }) {
  const [label, cls] = STATUS[s] ?? [s, "bg-slate-100 text-slate-600"];
  return <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ${cls}`}>
    {s === "running" || s === "working" || s === "remediating" ? <Loader2 className="h-3 w-3 animate-spin" /> : null}
    {s === "needs_decision" || s === "awaiting_selection" ? <Hand className="h-3 w-3" /> : null}
    {label}</span>;
}

export function StepIcon({ status, className = "h-4 w-4" }: { status: string; className?: string }) {
  switch (status) {
    case "done": return <CheckCircle2 className={`${className} text-emerald-600`} />;
    case "running": return <Loader2 className={`${className} text-indigo-600 animate-spin`} />;
    case "failed": return <XCircle className={`${className} text-rose-600`} />;
    case "waiting": return <Hand className={`${className} text-amber-600`} />;
    case "skipped": return <MinusCircle className={`${className} text-slate-300`} />;
    case "pending": return <CircleDashed className={`${className} text-slate-300`} />;
    default: return <Circle className={`${className} text-slate-300`} />;
  }
}

export function Pill({ children, tone = "slate" }: { children: ReactNode; tone?: "slate" | "violet" | "amber" | "rose" }) {
  const t = { slate: "bg-slate-100 text-slate-700", violet: "bg-violet-100 text-violet-800",
    amber: "bg-amber-100 text-amber-800", rose: "bg-rose-100 text-rose-800" }[tone];
  return <span className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium ${t}`}>{children}</span>;
}
export const AiPill = () => <Pill tone="violet"><Bot className="h-3 w-3" />AI-assisted</Pill>;
export const MajorPill = () => <Pill tone="amber"><AlertTriangle className="h-3 w-3" />Major bump</Pill>;

export function Stat({ label, value, tone }: { label: string; value: ReactNode; tone?: string }) {
  return <div className="card px-4 py-3">
    <div className="text-xs font-medium text-slate-500">{label}</div>
    <div className={`mt-1 text-2xl font-semibold ${tone ?? "text-slate-900"}`}>{value}</div>
  </div>;
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; wide?: boolean }) {
  if (!open) return null;
  return <div className="fixed inset-0 z-50 flex items-start justify-center bg-slate-900/40 p-6 overflow-y-auto" onClick={onClose}>
    <div className={`card w-full ${wide ? "max-w-5xl" : "max-w-xl"} mt-10`} onClick={(e) => e.stopPropagation()}>
      <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3">
        <div className="font-semibold">{title}</div>
        <button className="btn-ghost" onClick={onClose}>Close</button>
      </div>
      <div className="p-5">{children}</div>
    </div>
  </div>;
}
