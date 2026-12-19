import { KeyRound, Loader2, RefreshCw, ShieldCheck, ShieldX } from "lucide-react";
import { usePortalStatus } from "../api";

export default function PortalSession({ name, compact }: { name: string; compact?: boolean }) {
  const { status, login, recheck } = usePortalStatus(true);
  const icon = status.busy ? <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
    : status.logged_in ? <ShieldCheck className="h-4 w-4 text-emerald-600" />
    : status.logged_in === false ? <ShieldX className="h-4 w-4 text-amber-600" /> : <Loader2 className="h-4 w-4 animate-spin text-slate-400" />;
  const text = status.busy ? (status.message || "Checking session…") : status.logged_in ? "Signed in — session saved"
    : status.logged_in === false ? "Not signed in" : "Checking session…";
  return <div className={`flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 ${compact ? "px-3 py-2" : "px-4 py-3"}`}>
    {icon}
    <div className="text-sm">
      <div className="font-medium text-slate-800">{name}</div>
      <div className="text-xs text-slate-500">{text}{status.message && !status.busy && status.logged_in === false && status.message !== "Not signed in" ? ` · ${status.message}` : ""}</div>
    </div>
    <div className="ml-auto flex gap-2">
      <button className="btn-ghost px-2 py-1" onClick={recheck} disabled={status.busy} title="Re-check session"><RefreshCw className="h-4 w-4" /></button>
      {!status.logged_in && <button className="btn-secondary px-3 py-1.5" onClick={login} disabled={status.busy}>
        <KeyRound className="h-4 w-4" />Sign in to portal</button>}
    </div>
    {!compact && <div className="w-full text-xs text-slate-500">Opens a browser window on this machine. Sign in with SSO/MFA; only the browser session is kept — no passwords are stored.</div>}
  </div>;
}
