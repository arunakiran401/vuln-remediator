import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Plus } from "lucide-react";
import { api, RunSummary, timeAgo } from "../api";
import { StatusBadge } from "../components/ui";

export default function Runs() {
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  useEffect(() => {
    const load = () => api.runs().then(setRuns).catch(() => setRuns([]));
    load();
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, []);
  return <div className="space-y-4">
    <div className="flex items-center justify-between">
      <h1 className="text-2xl font-semibold text-slate-900">Runs</h1>
      <Link to="/" className="btn-primary"><Plus className="h-4 w-4" />New remediation</Link>
    </div>
    <div className="card overflow-hidden">
      <table className="w-full text-sm">
        <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
          <tr><th className="px-4 py-2.5">Repository</th><th className="px-4 py-2.5">Portal key</th><th className="px-4 py-2.5">Status</th>
            <th className="px-4 py-2.5">Vulns</th><th className="px-4 py-2.5">Packages</th><th className="px-4 py-2.5">PRs</th><th className="px-4 py-2.5">Needs you</th><th className="px-4 py-2.5">Started</th></tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {runs?.map((r) => <tr key={r.id} className="hover:bg-slate-50">
            <td className="px-4 py-2.5"><Link className="font-mono font-medium text-indigo-700 hover:underline" to={`/runs/${r.id}`}>{r.repo}</Link></td>
            <td className="px-4 py-2.5 font-mono text-xs">{r.portal_key || "—"}</td>
            <td className="px-4 py-2.5"><StatusBadge s={r.status} /></td>
            <td className="px-4 py-2.5">{r.findings}</td><td className="px-4 py-2.5">{r.items}</td>
            <td className="px-4 py-2.5">{r.counts.pr_created ?? 0}</td>
            <td className="px-4 py-2.5">{((r.counts.needs_decision ?? 0) + (r.counts.ready_for_pr ?? 0)) || "—"}</td>
            <td className="px-4 py-2.5 text-slate-500">{timeAgo(r.created)}</td>
          </tr>)}
          {runs && !runs.length && <tr><td colSpan={8} className="px-4 py-10 text-center text-slate-500">No runs yet.</td></tr>}
        </tbody>
      </table>
    </div>
  </div>;
}
