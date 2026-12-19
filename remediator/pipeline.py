"""Stateful remediation pipeline with human-in-the-loop decision points.

Run phases:   portal -> vulns -> resolve -> review (human) -> remediate -> pr (human)
Item steps:   prepare -> baseline -> bump -> build -> repair -> gate -> pr
Each package gets its own git worktree, so one item waiting on a human never blocks the rest.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from .ai import make_backend
from .config import Config
from .ecosystems import FIXERS, UnsupportedManifest
from .git_ops import GitRepo
from .intake.xls_parser import Finding, parse
from .models import Alert, FixTarget
from .resolver import SEV_ORDER, is_major_bump, resolve, to_targets
from .shell import run as sh

log = logging.getLogger(__name__)

ITEM_STEPS = [("prepare", "Prepare branch"), ("baseline", "Baseline build"), ("bump", "Bump dependency"),
              ("build", "Build & test"), ("repair", "AI repair"), ("gate", "Policy checks"),
              ("pr", "Pull request")]
RUN_PHASES = ["portal", "vulns", "resolve", "review", "remediate", "pr"]
ACTION_LABELS = {
    "ai_repair": "Let Claude repair", "ai_repair_escalate": "Retry with stronger model",
    "retry_build": "Retry build", "handoff": "Fix it myself (IDE)", "resume": "I'm done — re-verify",
    "skip": "Skip package", "create_pr": "Create pull request", "discard": "Discard changes",
}


def now() -> float:
    return round(time.time(), 2)


@dataclass
class Step:
    key: str
    label: str
    status: str = "pending"      # pending | running | done | failed | skipped | waiting
    detail: str = ""
    started: Optional[float] = None
    ended: Optional[float] = None


@dataclass
class Item:
    id: str
    package: str
    ecosystem: str
    manifest: str
    from_version: str
    to_version: str
    severity: str
    finding_ids: list[str]
    cves: list[str]
    major: bool
    status: str = "queued"       # queued|running|needs_decision|ready_for_pr|pr_created|skipped|failed
    steps: list[Step] = field(default_factory=lambda: [Step(k, l) for k, l in ITEM_STEPS])
    log: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    prompt: str = ""             # what the human is being asked
    change: str = ""
    build_cmd: str = ""
    branch: str = ""
    worktree: str = ""
    diff: str = ""
    checks: list[dict] = field(default_factory=list)
    ai_assisted: bool = False
    ai_note: str = ""
    ai_attempts: int = 0
    baseline_green: bool = True
    last_build_log: str = ""
    pr_url: str = ""
    handoff_file: str = ""

    def step(self, key: str) -> Step:
        return next(s for s in self.steps if s.key == key)


@dataclass
class Run:
    id: str
    repo: str
    portal_key: str
    created: float
    options: dict
    phase: str = "portal"
    status: str = "created"      # created|working|awaiting_selection|remediating|done|error
    message: str = ""
    xls_file: str = ""
    xls_info: dict = field(default_factory=dict)
    findings: list[dict] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    base_branch: str = ""
    clone_dir: str = ""
    version: int = 0

    def summary(self) -> dict:
        counts: dict[str, int] = {}
        for i in self.items:
            counts[i.status] = counts.get(i.status, 0) + 1
        return {"id": self.id, "repo": self.repo, "portal_key": self.portal_key, "created": self.created,
                "phase": self.phase, "status": self.status, "findings": len(self.findings),
                "items": len(self.items), "counts": counts}


class Engine:
    def __init__(self, cfg: Config, github, portal_factory):
        self.cfg = cfg
        self.gh = github
        self.portal_factory = portal_factory
        self.runs: dict[str, Run] = {}
        self.lock = threading.RLock()
        self.repos: dict[str, GitRepo] = {}
        self.baselines: dict[str, bool] = {}
        self.runs_dir = cfg.workdir / "runs"
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self._load()

    # ---------------- persistence / events ----------------
    def _load(self):
        for p in sorted(self.runs_dir.glob("*/run.json")):
            try:
                d = json.loads(p.read_text())
                items = []
                for it in d.pop("items", []):
                    it["steps"] = [Step(**s) for s in it["steps"]]
                    items.append(Item(**it))
                r = Run(**d, items=items)
                for it in r.items:  # anything mid-flight when the server stopped needs a human
                    if it.status == "running":
                        it.status, it.actions, it.prompt = "needs_decision", ["retry_build", "skip"], \
                            "Server restarted while this was running."
                if r.status in ("working", "remediating"):
                    r.status = "error" if not r.items else "remediating"
                self.runs[r.id] = r
            except Exception as e:
                log.warning("could not load %s: %s", p, e)

    def save(self, r: Run):
        with self.lock:
            if r.id not in self.runs:  # deleted: don't let a late event recreate its folder
                return
            r.version += 1
            d = asdict(r)
            (self.runs_dir / r.id).mkdir(exist_ok=True)
            (self.runs_dir / r.id / "run.json").write_text(json.dumps(d, default=str))

    def emit(self, r: Run, msg: str, level: str = "info", item: Optional[Item] = None):
        with self.lock:
            r.events.append({"ts": now(), "level": level, "msg": msg, "item": item.id if item else None})
            r.events = r.events[-500:]
            if item:
                item.log.append(msg)
                item.log = item.log[-400:]
            log.info("[%s%s] %s", r.id, f"/{item.package}" if item else "", msg)
        self.save(r)

    def _bg(self, fn, *a):
        t = threading.Thread(target=fn, args=a, daemon=True)
        t.start()
        return t

    def get(self, run_id: str) -> Run:
        if run_id not in self.runs:
            raise KeyError(run_id)
        return self.runs[run_id]

    def delete(self, run_id: str):
        """Forget a run and remove everything it put on disk: export, clone, worktrees, run.json.

        Refused while work is in flight, so a background build can't write into a folder being deleted.
        Branches already pushed and PRs already opened on GitHub are left alone."""
        with self.lock:
            r = self.get(run_id)
            if r.status == "working" or any(i.status == "running" for i in r.items):
                raise RuntimeError("This run is still working. Wait for it to finish or need a decision, then delete it.")
            self.runs.pop(run_id)
            self.repos.pop(run_id, None)
            for k in [k for k in self.baselines if k.startswith(f"{run_id}:")]:
                del self.baselines[k]
        folder = (self.runs_dir / run_id).resolve()
        if folder.parent == self.runs_dir.resolve():  # never delete outside the runs folder
            shutil.rmtree(folder, ignore_errors=True)

    def item(self, r: Run, item_id: str) -> Item:
        return next(i for i in r.items if i.id == item_id)

    # ---------------- phase 1-3: intake ----------------
    def create_run(self, repo: str, portal_key: str, options: dict) -> Run:
        r = Run(id=uuid.uuid4().hex[:8], repo=repo.strip(), portal_key=(portal_key or "").strip(),
                created=now(), options={"min_severity": self.cfg["remediation"]["min_severity"],
                                        "auto_repair": self.cfg["ai"]["auto_repair"], **(options or {})})
        self.runs[r.id] = r
        self.emit(r, f"Run created for {r.repo}" + (f" (portal key {r.portal_key})" if r.portal_key else ""))
        return r

    def fetch_from_portal(self, r: Run):
        def work():
            try:
                r.status, r.phase = "working", "portal"
                self.emit(r, f"Connecting to {self.cfg['portal']['name']}…")
                portal = self.portal_factory(lambda m: self.emit(r, m))
                path = portal.export(r.repo, r.portal_key, self.runs_dir / r.id)
                self._ingest(r, path)
            except Exception as e:
                r.status, r.message = "error", str(e)
                self.emit(r, f"Portal export failed: {e}", "error")
        self._bg(work)

    def upload_xls(self, r: Run, filename: str, data: bytes):
        dest = self.runs_dir / r.id / Path(filename).name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        self.emit(r, f"Uploaded {dest.name}")

        def work():
            try:
                r.status = "working"
                self._ingest(r, dest)
            except Exception as e:
                r.status, r.message = "error", str(e)
                self.emit(r, f"Could not process file: {e}", "error")
        self._bg(work)

    def _ingest(self, r: Run, path: Path):
        r.phase, r.xls_file = "vulns", str(path)
        findings, info = parse(path, self.cfg["columns"], r.repo)
        r.xls_info = info
        self.emit(r, f"Parsed {len(findings)} vulnerabilities (header row {info['header_row']}, "
                     f"columns: {', '.join(f'{k}←{v}' for k, v in info['mapped'].items())})")
        r.phase = "resolve"
        self.emit(r, "Looking up patched versions in Dependabot…")
        alerts: list[Alert] = []
        if self.cfg["resolver"]["use_dependabot"]:
            try:
                alerts = self.gh.dependabot_alerts(r.repo)
                self.emit(r, f"Dependabot returned {len(alerts)} open alerts for {r.repo}")
            except Exception as e:
                self.emit(r, f"Dependabot lookup failed ({e}); falling back to advisory DB", "warn")
        lookup = self.gh.advisories if self.cfg["resolver"]["use_advisory_db"] else None
        resolve(findings, alerts, lookup, self.cfg["resolver"]["fallback_to_portal_version"])
        floor = SEV_ORDER.index(r.options.get("min_severity", "low")) if r.options.get("min_severity") in SEV_ORDER else 99
        for f in findings:
            sev = SEV_ORDER.index(f.severity) if f.severity in SEV_ORDER else len(SEV_ORDER)
            f.selected = f.status == "resolved" and sev <= floor
        r.findings = [f.to_dict() for f in findings]
        ok = sum(f.status == "resolved" for f in findings)
        r.phase, r.status = "review", "awaiting_selection"
        self.emit(r, f"{ok}/{len(findings)} resolved to a patched version. Review and select what to fix.")

    # ---------------- phase 4-5: remediation ----------------
    def start(self, r: Run, selected_ids: list[str], options: dict):
        r.options.update(options or {})
        sel = set(selected_ids)
        findings = []
        for d in r.findings:
            d["selected"] = d["id"] in sel and d["status"] == "resolved"
            findings.append(Finding(**d))
        targets = to_targets(findings)
        if not targets:
            raise ValueError("Nothing selected that has a patched version")
        by_id = {f.id: f for f in findings}
        r.items = []
        for n, t in enumerate(targets, 1):
            fids = [f.id for f in findings if f.selected and f.status == "resolved"
                    and f.package.lower() == t.package.lower() and f.ecosystem == t.ecosystem
                    and f.manifest == t.manifest_path]
            cur = min((by_id[i].current_version for i in fids if by_id[i].current_version), default="")
            r.items.append(Item(id=f"i{n}", package=t.package, ecosystem=t.ecosystem, manifest=t.manifest_path,
                                from_version=cur, to_version=t.target_version, severity=t.max_severity,
                                finding_ids=fids, cves=sorted({a.ghsa_id for a in t.alerts if a.ghsa_id}),
                                major=is_major_bump(cur, t.target_version) if cur else False))
        r.phase, r.status = "remediate", "remediating"
        self.emit(r, f"Starting remediation of {len(r.items)} package(s)")
        self._bg(self._remediate_all, r)

    def _target(self, r: Run, it: Item) -> FixTarget:
        alerts = [Alert(0, it.ecosystem, it.package, it.manifest, f.get("severity", "unknown"),
                        f.get("ghsa") or f.get("cve") or "", f.get("cve") or None, f.get("title", ""),
                        f"= {f.get('current_version')}", f.get("patched_version"))
                  for f in r.findings if f["id"] in it.finding_ids]
        return FixTarget(it.ecosystem, it.package, it.manifest, it.to_version, alerts)

    def _repo(self, r: Run) -> GitRepo:
        if r.id in self.repos:
            return self.repos[r.id]
        dest = self.runs_dir / r.id / "repo"
        if (dest / ".git").exists():
            repo = GitRepo(dest, self.cfg.github_token)
        else:
            url = self.cfg["github"]["clone_url"].format(token=self.cfg.github_token, repo=r.repo)
            base = self.cfg["remediation"]["base_branch"]
            if not base:
                try:
                    base = self.gh.default_branch(r.repo)
                except Exception:
                    base = None
            self.emit(r, f"Cloning {r.repo}…")
            repo = GitRepo.clone(url, dest, self.cfg.github_token, base)
        r.base_branch = r.base_branch or repo.current_branch()
        r.clone_dir = str(dest)
        self.repos[r.id] = repo
        return repo

    def _remediate_all(self, r: Run):
        try:
            repo = self._repo(r)
        except Exception as e:
            r.status, r.message = "error", f"clone failed: {e}"
            self.emit(r, r.message, "error")
            return
        for it in r.items:
            if it.status == "queued":
                self._process(r, repo, it)
        self._maybe_finish(r)

    def _set(self, r: Run, it: Item, key: str, status: str, detail: str = ""):
        s = it.step(key)
        if status == "running":
            s.started, s.ended = now(), None
        elif status in ("done", "failed", "skipped", "waiting"):
            s.ended = now()
        s.status = status
        if detail:
            s.detail = detail
        self.save(r)

    def _ask(self, r: Run, it: Item, prompt: str, actions: list[str]):
        it.status, it.prompt, it.actions = "needs_decision", prompt, actions
        self.emit(r, f"Needs your decision: {prompt}", "warn", it)

    def _process(self, r: Run, repo: GitRepo, it: Item):
        it.status, it.actions, it.prompt = "running", [], ""
        t = self._target(r, it)
        try:
            # prepare
            self._set(r, it, "prepare", "running")
            it.branch = t.branch_name
            wt = self.runs_dir / r.id / "wt" / it.id
            wrepo = repo.worktree(it.branch, wt, r.base_branch)
            it.worktree = str(wt)
            if not it.manifest:
                it.manifest = locate_manifest(wt, it.ecosystem, it.package) or ""
                t.manifest_path = it.manifest
                self.emit(r, f"Located manifest: {it.manifest or 'not found'}", item=it)
            if not it.manifest:
                self._set(r, it, "prepare", "failed", "manifest not found")
                return self._ask(r, it, "Couldn't find which manifest declares this package.", ["handoff", "skip"])
            self._set(r, it, "prepare", "done", it.branch)

            fixer = FIXERS.get(it.ecosystem)
            project = wt / Path(it.manifest).parent
            rel_project = str(Path(it.manifest).parent)
            override = self.cfg["remediation"]["build_overrides"].get(rel_project) or \
                self.cfg["remediation"]["build_overrides"].get(".")
            it.build_cmd = override or (fixer.build_command(project) if fixer else "")

            # baseline (on the pristine base clone, once per project)
            self._set(r, it, "baseline", "running")
            if it.build_cmd:
                key = f"{r.id}:{rel_project}:{it.build_cmd}"
                if key not in self.baselines:
                    res = sh(it.build_cmd, cwd=repo.path / rel_project, timeout=self.cfg["remediation"]["build_timeout_s"])
                    sh("rm -rf .venv-remediator", cwd=repo.path / rel_project)
                    self.baselines[key] = res.ok
                it.baseline_green = self.baselines[key]
                self._set(r, it, "baseline", "done" if it.baseline_green else "failed",
                          "green" if it.baseline_green else "already failing before any change")
                if not it.baseline_green:
                    self.emit(r, "Baseline build already fails on the base branch", "warn", it)
            else:
                self._set(r, it, "baseline", "skipped", "no build command")

            # bump
            self._set(r, it, "bump", "running")
            try:
                if not fixer:
                    raise UnsupportedManifest(f"no automated bump for '{it.ecosystem}'")
                it.change = fixer.apply(wt, t)
                self.emit(r, it.change, item=it)
                self._set(r, it, "bump", "done", it.change)
            except UnsupportedManifest as e:
                self._set(r, it, "bump", "failed", str(e))
                acts = (["ai_repair"] if self.cfg.ai_available and it.build_cmd else []) + ["handoff", "skip"]
                return self._ask(r, it, f"{e}. Let Claude apply the upgrade, or do it yourself?", acts)

            if not wrepo.has_changes():
                self._set(r, it, "build", "skipped")
                it.status = "skipped"
                return self.emit(r, "No changes needed — already at a patched version", item=it)
            self._build_and_continue(r, it, t)
        except Exception as e:
            log.exception("item failed")
            it.status = "failed"
            self.emit(r, f"Unexpected error: {e}", "error", it)

    def _build_and_continue(self, r: Run, it: Item, t: FixTarget):
        wt = Path(it.worktree)
        project = wt / Path(it.manifest).parent
        if not it.build_cmd:
            self._set(r, it, "build", "skipped", "no build command configured")
            return self._gate(r, it)
        self._set(r, it, "build", "running", it.build_cmd)
        self.emit(r, f"$ {it.build_cmd}", item=it)
        res = sh(it.build_cmd, cwd=project, timeout=self.cfg["remediation"]["build_timeout_s"])
        sh("rm -rf .venv-remediator", cwd=project)
        it.last_build_log = res.output[-6000:]
        if res.ok:
            self._set(r, it, "build", "done", "passed")
            self.emit(r, "Build passed ✓", item=it)
            return self._gate(r, it)
        self._set(r, it, "build", "failed", "failed" + ("" if it.baseline_green else " (baseline also red)"))
        self.emit(r, "Build failed:\n" + res.output[-1200:], "warn", it)
        if self.cfg.ai_available and r.options.get("auto_repair") and it.ai_attempts == 0:
            return self._repair(r, it, t, escalate=False)
        acts = []
        if self.cfg.ai_available:
            acts.append("ai_repair" if it.ai_attempts == 0 else "ai_repair_escalate")
        acts += ["retry_build", "handoff", "skip"]
        why = "The upgrade broke the build." if it.baseline_green else "Build fails (it was already failing on the base branch)."
        self._ask(r, it, why + (" Major-version jump — review carefully." if it.major else ""), acts)

    def _repair(self, r: Run, it: Item, t: FixTarget, escalate: bool):
        ai_cfg = dict(self.cfg["ai"])
        if escalate and ai_cfg.get("escalation_model"):
            ai_cfg["model"] = ai_cfg["escalation_model"]
        backend = make_backend(ai_cfg, on_log=lambda m: self.emit(r, m, item=it))
        if not backend:
            return self._ask(r, it, "AI backend not available.", ["handoff", "skip"])
        it.status, it.actions, it.prompt = "running", [], ""
        it.ai_attempts += 1
        self._set(r, it, "repair", "running", f"{backend.name} · {ai_cfg.get('model', '')}")
        wt = Path(it.worktree)
        project = wt / Path(it.manifest).parent
        context = (f"Bump applied ({it.change or 'not yet applied — apply the upgrade yourself'}).\n"
                   f"Build output:\n{it.last_build_log[-5000:]}")
        ok, note = backend.fix(wt, t, it.build_cmd, project, context)
        sh("rm -rf .venv-remediator", cwd=project)
        if ok:
            it.ai_assisted, it.ai_note = True, note
            self._set(r, it, "repair", "done", "build green after AI changes")
            self._set(r, it, "build", "done", "passed after repair")
            self.emit(r, f"Claude repaired the build: {note[:300]}", item=it)
            return self._gate(r, it)
        self._set(r, it, "repair", "failed", note[:200])
        self.emit(r, f"AI repair unsuccessful: {note[:400]}", "warn", it)
        acts = (["ai_repair_escalate"] if not escalate and self.cfg["ai"].get("escalation_model") else []) + \
            ["handoff", "skip"]
        self._ask(r, it, "Claude couldn't get the build green.", acts)

    def _gate(self, r: Run, it: Item):
        if it.step("repair").status == "pending":
            it.step("repair").status = "skipped"
        self._set(r, it, "gate", "running")
        wt = GitRepo(Path(it.worktree))
        names = wt._git(f"diff --name-status {r.base_branch}", check=False).output.strip().splitlines()
        checks = []
        deleted_tests = [l.split("\t")[-1] for l in names if l.startswith("D") and re.search(r"(^|/)(tests?|__tests__|spec)/|test_|\.test\.|\.spec\.|Test\.java", l)]
        checks.append({"name": "No tests deleted", "ok": not deleted_tests, "detail": ", ".join(deleted_tests)})
        wf = [l.split("\t")[-1] for l in names if ".github/workflows" in l]
        checks.append({"name": "CI config untouched", "ok": not wf, "detail": ", ".join(wf)})
        manifest_text = (Path(it.worktree) / it.manifest).read_text(errors="ignore") if (Path(it.worktree) / it.manifest).exists() else ""
        lock_hit = it.to_version in manifest_text or any(
            it.to_version in (Path(it.worktree) / Path(it.manifest).parent / lf).read_text(errors="ignore")
            for lf in ("package-lock.json", "yarn.lock", "pnpm-lock.yaml") if (Path(it.worktree) / Path(it.manifest).parent / lf).exists())
        checks.append({"name": f"{it.package} ≥ {it.to_version} declared", "ok": lock_hit,
                       "detail": "" if lock_hit else "patched version not found in manifest/lockfile"})
        src_changes = [l.split("\t")[-1] for l in names if not re.search(r"(package(-lock)?\.json|yarn\.lock|pnpm-lock\.yaml|requirements.*\.txt|pom\.xml|\.gradle)$", l)]
        checks.append({"name": "Source changes", "ok": True, "warn": bool(src_changes),
                       "detail": f"{len(src_changes)} non-manifest file(s) changed — review" if src_changes else "manifest-only"})
        it.checks = checks
        it.diff = wt._git(f"diff {r.base_branch}", check=False).output[:200000]
        if all(c["ok"] for c in checks):
            self._set(r, it, "gate", "done", "all checks passed")
            self._set(r, it, "pr", "waiting", "awaiting approval")
            it.status, it.prompt = "ready_for_pr", "Build is green. Review the diff and create the PR."
            it.actions = ["create_pr", "discard"]
            self.emit(r, "Ready for PR — review the diff", item=it)
        else:
            self._set(r, it, "gate", "failed", "; ".join(c["name"] for c in checks if not c["ok"]))
            self._ask(r, it, "Policy checks failed — this can't go to a PR as-is.", ["handoff", "discard"])
        self._maybe_finish(r)

    # ---------------- human decisions ----------------
    def decide(self, r: Run, item_id: str, action: str, payload: Optional[dict] = None):
        it = self.item(r, item_id)
        if action not in it.actions:
            raise ValueError(f"'{action}' is not available for this item now (allowed: {it.actions})")
        self.emit(r, f"Decision: {ACTION_LABELS.get(action, action)}", item=it)
        it.actions = []
        t = self._target(r, it)

        def work():
            try:
                if action in ("ai_repair", "ai_repair_escalate"):
                    self._repair(r, it, t, escalate=action == "ai_repair_escalate")
                elif action in ("retry_build", "resume"):
                    it.status = "running"
                    if action == "resume":
                        self._set(r, it, "repair", "done", "fixed manually by developer")
                    if not it.worktree:  # server restarted before prepare
                        return self._process(r, self._repo(r), it)
                    self._build_and_continue(r, it, t)
                elif action == "handoff":
                    self._handoff(r, it, t)
                elif action == "skip":
                    it.status = "skipped"
                    for s in it.steps:
                        if s.status in ("pending", "waiting"):
                            s.status = "skipped"
                    self.emit(r, "Skipped", item=it)
                elif action == "discard":
                    it.status = "skipped"
                    self._set(r, it, "pr", "skipped", "discarded")
                    self.emit(r, "Changes discarded", item=it)
                elif action == "create_pr":
                    self._create_pr(r, it, t, (payload or {}).get("draft", False))
            except Exception as e:
                log.exception("decision failed")
                self._ask(r, it, f"Error: {e}", ["retry_build", "handoff", "skip"])
            self._maybe_finish(r)
        self._bg(work)

    def _handoff(self, r: Run, it: Item, t: FixTarget):
        p = Path(it.worktree) / "REPAIR.md"
        p.write_text(
            f"# Remediation hand-off: {it.package} → {it.to_version}\n\n"
            f"Advisories: {', '.join(it.cves)}\nManifest: `{it.manifest}`\nBuild: `{it.build_cmd}`\n\n"
            f"## What happened\n{it.change}\n\n## Last build output\n```\n{it.last_build_log[-4000:]}\n```\n\n"
            "## Rules\n- Keep the package at or above the required version.\n- Don't delete/skip tests or disable checks.\n"
            "- When the build passes, click **I'm done — re-verify** in the remediator UI. Don't commit — the tool does.\n")
        it.handoff_file = str(p)
        it.status, it.actions = "needs_decision", ["resume", "skip"]
        it.prompt = f"Open the worktree in Claude Code or Cursor, fix it, then click re-verify. Path: {it.worktree}"
        self._set(r, it, "repair", "waiting", "developer fixing in IDE")
        self.emit(r, f"Handed off to developer: {it.worktree}", item=it)

    def _create_pr(self, r: Run, it: Item, t: FixTarget, draft: bool):
        from .pr import pr_body, pr_title
        it.status = "running"
        self._set(r, it, "pr", "running")
        wt = GitRepo(Path(it.worktree), self.cfg.github_token)
        title = pr_title(it)
        wt.commit_all(f"{title}\n\n{it.change}\n\nAdvisories: {', '.join(it.cves)}")
        self.emit(r, f"Committed on {it.branch}; pushing…", item=it)
        wt.push(it.branch)
        url = self.gh.create_pr(r.repo, it.branch, r.base_branch, title, pr_body(it),
                                labels=self.cfg["github"]["labels"] + (["ai-assisted"] if it.ai_assisted else []),
                                draft=draft)
        it.pr_url, it.status = url, "pr_created"
        self._set(r, it, "pr", "done", url)
        self.emit(r, f"Pull request opened: {url}", item=it)

    def _maybe_finish(self, r: Run):
        if r.items and all(i.status in ("pr_created", "skipped", "failed") for i in r.items):
            if r.status != "done":
                r.phase, r.status = "pr", "done"
                n = sum(i.status == "pr_created" for i in r.items)
                self.emit(r, f"Run complete — {n} PR(s) created")
        elif any(i.status == "ready_for_pr" for i in r.items):
            r.phase = "pr"
            self.save(r)


def locate_manifest(root: Path, eco: str, pkg: str) -> Optional[str]:
    """Find the manifest that declares pkg when the portal/Dependabot didn't say."""
    patterns = {"npm": ["package.json"], "pip": ["requirements*.txt"], "maven": ["pom.xml"],
                "gradle": ["build.gradle", "build.gradle.kts"]}.get(eco, [])
    hits, fallback = [], []
    for pat in patterns:
        for p in root.rglob(pat):
            if any(part in ("node_modules", ".git", "target", ".venv-remediator") for part in p.parts):
                continue
            rel = str(p.relative_to(root))
            fallback.append(rel)
            text = p.read_text(errors="ignore")
            needle = pkg.split(":")[-1] if eco == "maven" else pkg
            lock = p.parent / "package-lock.json"
            if re.search(rf'["\s<>=]{re.escape(needle)}["\s<>=\[;]|^{re.escape(needle)}\b', text, re.M | re.I) or \
                    (lock.exists() and f'"node_modules/{pkg}"' in lock.read_text(errors="ignore")):
                hits.append(rel)
    pool = hits or fallback
    return min(pool, key=lambda s: (s.count("/"), len(s))) if pool else None
