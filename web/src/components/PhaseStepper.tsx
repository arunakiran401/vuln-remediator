import { Check, Hand, Loader2 } from "lucide-react";
import { Run } from "../api";

const PHASES = [
  { key: "portal", label: "Connect portal" },
  { key: "vulns", label: "Vulnerabilities" },
  { key: "resolve", label: "Fix versions" },
  { key: "review", label: "Review & select", human: true },
  { key: "remediate", label: "Remediate" },
  { key: "pr", label: "Pull requests", human: true },
];

export function phaseState(run: Run, key: string): "done" | "active" | "waiting" | "todo" {
  const idx = PHASES.findIndex((p) => p.key === run.phase);
  const me = PHASES.findIndex((p) => p.key === key);
  if (run.status === "done") return "done";
  if (me < idx) return "done";
  if (me > idx) return "todo";
  if (run.status === "awaiting_selection" || (key === "pr" && run.items.some((i) => i.status === "ready_for_pr"))) return "waiting";
  if (run.status === "created") return "todo";
  return "active";
}

export default function PhaseStepper({ run }: { run: Run }) {
  return <ol className="card flex items-center gap-0 overflow-x-auto px-4 py-3">
    {PHASES.map((p, i) => {
      const st = phaseState(run, p.key);
      const ring = { done: "bg-emerald-600 text-white border-emerald-600", active: "bg-indigo-600 text-white border-indigo-600",
        waiting: "bg-amber-500 text-white border-amber-500", todo: "bg-white text-slate-400 border-slate-300" }[st];
      return <li key={p.key} className="flex items-center flex-1 min-w-[140px]">
        <div className="flex items-center gap-2.5">
          <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full border-2 text-sm font-semibold ${ring}`}>
            {st === "done" ? <Check className="h-4 w-4" /> : st === "active" ? <Loader2 className="h-4 w-4 animate-spin" /> :
              st === "waiting" ? <Hand className="h-4 w-4" /> : i + 1}
          </span>
          <div className="leading-tight">
            <div className={`text-sm font-medium ${st === "todo" ? "text-slate-400" : "text-slate-800"}`}>{p.label}</div>
            {p.human && <div className="text-[11px] text-amber-700">human checkpoint</div>}
          </div>
        </div>
        {i < PHASES.length - 1 && <div className={`mx-3 h-0.5 flex-1 rounded ${st === "done" ? "bg-emerald-500" : "bg-slate-200"}`} />}
      </li>;
    })}
  </ol>;
}
