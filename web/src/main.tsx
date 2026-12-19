import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import { FlaskConical, History, Loader2, Plus, Settings as Cog, ShieldCheck } from "lucide-react";
import "./index.css";
import { api, AppConfig } from "./api";
import NewRun from "./pages/NewRun";
import RunView from "./pages/RunView";
import Runs from "./pages/Runs";
import Settings from "./pages/Settings";

function App() {
  const [cfg, setCfg] = useState<AppConfig | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.config().then(setCfg).catch((e) => setErr(String(e.message ?? e))); }, []);
  const link = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium ${isActive ? "bg-white/10 text-white" : "text-slate-300 hover:bg-white/5 hover:text-white"}`;

  return <BrowserRouter>
    <div className="flex min-h-screen">
      <nav className="sticky top-0 flex h-screen w-60 shrink-0 flex-col bg-slate-900 px-3 py-5">
        <div className="mb-8 flex items-center gap-2.5 px-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-500"><ShieldCheck className="h-5 w-5 text-white" /></div>
          <div className="leading-tight"><div className="text-sm font-semibold text-white">Vuln Remediator</div><div className="text-[11px] text-slate-400">portal → Dependabot → PR</div></div>
        </div>
        <div className="space-y-1">
          <NavLink to="/" end className={link}><Plus className="h-4 w-4" />New remediation</NavLink>
          <NavLink to="/runs" className={link}><History className="h-4 w-4" />Runs</NavLink>
          <NavLink to="/settings" className={link}><Cog className="h-4 w-4" />Settings</NavLink>
        </div>
        {cfg && <div className="mt-auto space-y-2 px-2 text-xs text-slate-400">
          {cfg.demo && <div className="flex items-center gap-1.5 text-violet-300"><FlaskConical className="h-3.5 w-3.5" />Demo mode</div>}
          <div className="flex items-center gap-1.5"><span className={`h-2 w-2 rounded-full ${cfg.github.token_present ? "bg-emerald-400" : "bg-rose-400"}`} />GitHub</div>
          <div className="flex items-center gap-1.5"><span className={`h-2 w-2 rounded-full ${cfg.ai.available ? "bg-emerald-400" : "bg-slate-500"}`} />Claude · {cfg.ai.available ? cfg.ai.model : "off"}</div>
        </div>}
      </nav>
      <main className="min-w-0 flex-1 px-8 py-7">
        {err && <div className="card p-6 text-rose-700">Backend unreachable: {err}</div>}
        {!cfg && !err && <div className="flex items-center gap-2 text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />Loading…</div>}
        {cfg && <Routes>
          <Route path="/" element={<NewRun cfg={cfg} />} />
          <Route path="/runs" element={<Runs />} />
          <Route path="/runs/:id" element={<RunView cfg={cfg} />} />
          <Route path="/settings" element={<Settings cfg={cfg} />} />
        </Routes>}
      </main>
    </div>
  </BrowserRouter>;
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
