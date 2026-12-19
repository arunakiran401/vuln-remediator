import { Bot, CheckCircle2, FileCog, Github, Globe, XCircle } from "lucide-react";
import { ReactNode } from "react";
import { AppConfig } from "../api";
import PortalSession from "../components/PortalSession";

const Ok = ({ ok }: { ok: boolean }) => ok ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <XCircle className="h-4 w-4 text-rose-500" />;

function Section({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return <div className="card p-5"><div className="mb-3 flex items-center gap-2 font-semibold text-slate-900">{icon}{title}</div>{children}</div>;
}
const Row = ({ k, v }: { k: string; v: ReactNode }) => <div className="flex justify-between gap-4 py-1.5 text-sm"><span className="text-slate-500">{k}</span><span className="text-right font-mono text-slate-800">{v}</span></div>;

export default function Settings({ cfg }: { cfg: AppConfig }) {
  return <div className="mx-auto max-w-3xl space-y-5">
    <div>
      <h1 className="text-2xl font-semibold text-slate-900">Settings</h1>
      <p className="mt-1 text-sm text-slate-500">Edit <span className="font-mono">remediator.yaml</span> to change these; secrets come from environment variables.</p>
    </div>
    <Section icon={<FileCog className="h-4 w-4" />} title="Configuration">
      <Row k="Config file" v={cfg.config_file ?? "defaults (no remediator.yaml found)"} />
      <Row k="Mode" v={cfg.demo ? "demo" : "live"} />
      <Row k="Min severity pre-selected" v={cfg.remediation.min_severity} />
      <Row k="Base branch" v={cfg.remediation.base_branch ?? "repo default"} />
    </Section>
    <Section icon={<Globe className="h-4 w-4" />} title="Reporting portal">
      <Row k="URL" v={cfg.portal.base_url || "not set"} />
      <Row k="Browser" v={cfg.portal.browser_channel} />
      <Row k="Export steps" v={`${cfg.portal_steps} configured`} />
      <div className="mt-3"><PortalSession name={cfg.portal.name} /></div>
    </Section>
    <Section icon={<Github className="h-4 w-4" />} title="GitHub">
      <Row k="API" v={cfg.github.api_url} />
      <Row k="Token (GITHUB_TOKEN)" v={<span className="inline-flex items-center gap-1"><Ok ok={cfg.github.token_present} />{cfg.github.token_present ? "present" : "missing"}</span>} />
    </Section>
    <Section icon={<Bot className="h-4 w-4" />} title="Claude (repair agent)">
      <Row k="Backend" v={cfg.ai.backend} />
      <Row k="Model" v={cfg.ai.model} />
      <Row k="Escalation model" v={cfg.ai.escalation_model} />
      <Row k="Max tool steps" v={cfg.ai.max_steps} />
      <Row k="Auto-repair default" v={cfg.ai.auto_repair ? "on" : "off — ask first"} />
      <Row k="Available" v={<span className="inline-flex items-center gap-1"><Ok ok={cfg.ai.available} />{cfg.ai.available ? "yes" : cfg.ai.backend === "api" ? "set ANTHROPIC_API_KEY" : cfg.ai.backend === "claude-code" ? "install Claude Code CLI" : "disabled"}</span>} />
    </Section>
  </div>;
}
