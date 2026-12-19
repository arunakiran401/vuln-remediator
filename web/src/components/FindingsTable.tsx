import { useMemo, useState } from "react";
import { Search } from "lucide-react";
import { Finding } from "../api";
import { SeverityBadge, StatusBadge } from "./ui";

const SRC: Record<string, string> = { dependabot: "Dependabot", advisory: "Advisory DB", portal: "Portal" };

export default function FindingsTable({ findings, selected, onChange, editable }: {
  findings: Finding[]; selected: Set<string>; onChange?: (s: Set<string>) => void; editable: boolean;
}) {
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<"all" | "resolved" | "attention">("all");
  const rows = useMemo(() => findings.filter((f) => {
    if (filter === "resolved" && f.status !== "resolved") return false;
    if (filter === "attention" && f.status === "resolved") return false;
    const s = q.toLowerCase();
    return !s || [f.package, f.cve, f.ghsa, f.title, f.manifest].some((v) => v?.toLowerCase().includes(s));
  }), [findings, q, filter]);
  const selectable = rows.filter((f) => f.status === "resolved");
  const allOn = selectable.length > 0 && selectable.every((f) => selected.has(f.id));
  const toggle = (id: string) => {
    const n = new Set(selected); n.has(id) ? n.delete(id) : n.add(id); onChange?.(n);
  };
  const toggleAll = () => {
    const n = new Set(selected);
    selectable.forEach((f) => (allOn ? n.delete(f.id) : n.add(f.id)));
    onChange?.(n);
  };
  const attention = findings.filter((f) => f.status !== "resolved").length;

  return <div className="card overflow-hidden">
    <div className="flex flex-wrap items-center gap-3 border-b border-slate-200 px-4 py-3">
      <div className="relative w-72">
        <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
        <input className="input pl-9" placeholder="Search package, CVE, manifest…" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <div className="flex rounded-lg border border-slate-300 p-0.5 text-sm">
        {([["all", `All (${findings.length})`], ["resolved", "Fix found"], ["attention", `Needs triage (${attention})`]] as const).map(([k, l]) =>
          <button key={k} onClick={() => setFilter(k)} className={`rounded-md px-3 py-1 ${filter === k ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-100"}`}>{l}</button>)}
      </div>
      {editable && <div className="ml-auto text-sm text-slate-500">{selected.size} selected</div>}
    </div>
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
          <tr>
            {editable && <th className="w-10 px-4 py-2.5"><input type="checkbox" checked={allOn} onChange={toggleAll} aria-label="Select all" /></th>}
            <th className="px-4 py-2.5">Package</th><th className="px-4 py-2.5">Severity</th><th className="px-4 py-2.5">Advisory</th>
            <th className="px-4 py-2.5">Current → Fix</th><th className="px-4 py-2.5">Source</th><th className="px-4 py-2.5">Manifest</th>
            <th className="px-4 py-2.5">Status</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((f) => {
            const can = f.status === "resolved";
            return <tr key={f.id} className={`${selected.has(f.id) ? "bg-indigo-50/40" : ""} ${!can ? "text-slate-500" : ""} hover:bg-slate-50`}>
              {editable && <td className="px-4 py-2.5"><input type="checkbox" disabled={!can} checked={selected.has(f.id)} onChange={() => toggle(f.id)} aria-label={`Select ${f.package}`} /></td>}
              <td className="px-4 py-2.5">
                <div className="font-medium text-slate-900">{f.package}</div>
                <div className="max-w-[220px] truncate text-xs text-slate-500" title={f.title}>{f.ecosystem || "?"}{f.title ? ` · ${f.title}` : ""}</div>
              </td>
              <td className="px-4 py-2.5"><SeverityBadge s={f.severity} /></td>
              <td className="px-4 py-2.5 font-mono text-xs whitespace-nowrap" title={f.ghsa}>{f.cve || f.ghsa || "—"}</td>
              <td className="px-4 py-2.5 font-mono text-xs whitespace-nowrap">{f.current_version || "?"} <span className="text-slate-400">→</span>{" "}
                <span className={f.patched_version ? "font-semibold text-emerald-700" : "text-slate-400"}>{f.patched_version || "none"}</span></td>
              <td className="px-4 py-2.5 text-xs whitespace-nowrap">{SRC[f.source] ?? "—"}{f.source === "portal" && <div className="text-amber-700">unconfirmed</div>}</td>
              <td className="px-4 py-2.5 font-mono text-xs text-slate-500 whitespace-nowrap">{f.manifest || <span className="italic">auto-detect</span>}</td>
              <td className="px-4 py-2.5"><StatusBadge s={f.status} />{f.note && <div className="mt-0.5 w-44 line-clamp-2 text-xs text-slate-500" title={f.note}>{f.note}</div>}</td>
            </tr>;
          })}
          {!rows.length && <tr><td colSpan={8} className="px-4 py-8 text-center text-slate-500">No findings match.</td></tr>}
        </tbody>
      </table>
    </div>
  </div>;
}
