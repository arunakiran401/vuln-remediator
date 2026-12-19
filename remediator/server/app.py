"""FastAPI backend for the remediation UI."""
from __future__ import annotations

import asyncio
import csv
import html
import io
import json
import logging
import threading
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import demo
from ..config import Config
from ..github_client import GitHubClient
from ..intake.portal import PortalClient
from ..pipeline import ACTION_LABELS, ITEM_STEPS, RUN_PHASES, Engine

log = logging.getLogger(__name__)
WEB_DIST = Path(__file__).resolve().parent.parent.parent / "web" / "dist"


class NewRun(BaseModel):
    repo: str
    portal_key: str = ""
    options: dict = {}


class StartBody(BaseModel):
    selected: list[str]
    options: dict = {}


class Decision(BaseModel):
    action: str
    payload: dict = {}


def create_app(cfg: Config, port: int = 8765) -> FastAPI:
    base_url = f"http://127.0.0.1:{port}"
    if cfg.demo:
        root = cfg.workdir / "demo"
        root.mkdir(parents=True, exist_ok=True)
        bare = demo.ensure_demo_repo(root)
        cfg["github"]["clone_url"] = str(bare)
        cfg["portal"].update({"name": "Central Vulnerability Reporting (demo)", "base_url": base_url,
                              "login_url": "/demo-portal/", "logged_in_selector": "text=Sign out",
                              "session_dir": str(root / "portal-profile"),
                              "export_steps": demo.DEMO_PORTAL_STEPS})
        github = demo.DemoGitHub(base_url)
    else:
        github = GitHubClient(cfg.github_token, cfg["github"]["api_url"])

    portal_factory = lambda on_log=None: PortalClient(cfg["portal"], on_log)  # noqa: E731
    engine = Engine(cfg, github, portal_factory)
    app = FastAPI(title="vuln-remediator")
    app.state.engine, app.state.github = engine, github
    portal_state = {"logged_in": None, "busy": False, "message": ""}

    def run_or_404(run_id):
        try:
            return engine.get(run_id)
        except KeyError:
            raise HTTPException(404, "run not found")

    def serialize(r) -> dict:
        d = asdict(r)
        for it in d["items"]:
            it["diff_size"] = len(it.pop("diff") or "")
            it["action_labels"] = {a: ACTION_LABELS.get(a, a) for a in it["actions"]}
        return d

    # ---------------- meta ----------------
    @app.get("/api/config")
    def get_config():
        return {**cfg.public(), "phases": RUN_PHASES, "item_steps": [k for k, _ in ITEM_STEPS],
                "demo_hint": {"repo": demo.DEMO_REPO, "portal_key": demo.DEMO_KEY} if cfg.demo else None}

    # ---------------- portal session ----------------
    @app.get("/api/portal/status")
    def portal_status(check: bool = False):
        if check and not portal_state["busy"]:
            def work():
                portal_state["busy"] = True
                try:
                    portal_state["logged_in"] = portal_factory().status()
                    portal_state["message"] = "Session active" if portal_state["logged_in"] else "Not signed in"
                except Exception as e:
                    portal_state["logged_in"], portal_state["message"] = False, str(e)[:300]
                portal_state["busy"] = False
            threading.Thread(target=work, daemon=True).start()
        return portal_state

    @app.post("/api/portal/login")
    def portal_login():
        if portal_state["busy"]:
            return portal_state

        def work():
            portal_state.update(busy=True, message="Browser opened — sign in there (SSO/MFA)")
            try:
                portal_state["logged_in"] = portal_factory().login()
                portal_state["message"] = "Signed in — session saved" if portal_state["logged_in"] else "Sign-in timed out"
            except Exception as e:
                portal_state["logged_in"], portal_state["message"] = False, f"Could not open browser: {str(e)[:300]}"
            portal_state["busy"] = False
        threading.Thread(target=work, daemon=True).start()
        return {**portal_state, "busy": True}

    # ---------------- runs ----------------
    @app.get("/api/runs")
    def list_runs():
        return sorted((r.summary() for r in engine.runs.values()), key=lambda s: -s["created"])

    @app.post("/api/runs")
    def new_run(body: NewRun):
        if "/" not in body.repo:
            raise HTTPException(400, "repo must look like owner/name")
        return serialize(engine.create_run(body.repo, body.portal_key, body.options))

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str):
        return serialize(run_or_404(run_id))

    @app.delete("/api/runs/{run_id}")
    def delete_run(run_id: str):
        run_or_404(run_id)
        try:
            engine.delete(run_id)
        except RuntimeError as e:
            raise HTTPException(409, str(e))
        return {"ok": True}

    @app.get("/api/runs/{run_id}/stream")
    async def stream(run_id: str, request: Request):
        r = run_or_404(run_id)

        async def gen():
            last = -1
            while not await request.is_disconnected():
                if r.version != last:
                    last = r.version
                    yield f"data: {json.dumps(serialize(r), default=str)}\n\n"
                await asyncio.sleep(0.5)
        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/runs/{run_id}/fetch")
    def fetch(run_id: str):
        engine.fetch_from_portal(run_or_404(run_id))
        return {"ok": True}

    @app.post("/api/runs/{run_id}/upload")
    async def upload(run_id: str, file: UploadFile = File(...)):
        engine.upload_xls(run_or_404(run_id), file.filename or "upload.xlsx", await file.read())
        return {"ok": True}

    @app.post("/api/runs/{run_id}/start")
    def start(run_id: str, body: StartBody):
        try:
            engine.start(run_or_404(run_id), body.selected, body.options)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @app.post("/api/runs/{run_id}/items/{item_id}/decision")
    def decide(run_id: str, item_id: str, body: Decision):
        r = run_or_404(run_id)
        try:
            engine.decide(r, item_id, body.action, body.payload)
        except (ValueError, StopIteration) as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @app.get("/api/runs/{run_id}/items/{item_id}/diff")
    def diff(run_id: str, item_id: str):
        r = run_or_404(run_id)
        try:
            it = engine.item(r, item_id)
        except StopIteration:
            raise HTTPException(404, "item not found")
        return {"diff": it.diff, "checks": it.checks}

    @app.get("/api/runs/{run_id}/report.csv")
    def report_csv(run_id: str):
        r = run_or_404(run_id)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["package", "ecosystem", "manifest", "from", "to", "severity", "advisories", "status",
                    "ai_assisted", "pr_url"])
        for it in r.items:
            w.writerow([it.package, it.ecosystem, it.manifest, it.from_version, it.to_version, it.severity,
                        " ".join(it.cves), it.status, it.ai_assisted, it.pr_url])
        w.writerow([])
        w.writerow(["finding", "package", "cve", "severity", "patched", "source", "status", "note"])
        for f in r.findings:
            w.writerow([f["id"], f["package"], f["cve"], f["severity"], f["patched_version"], f["source"],
                        f["status"], f["note"]])
        return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="remediation-{r.id}.csv"'})

    # ---------------- demo portal + fake GitHub ----------------
    if cfg.demo:
        @app.get("/demo-portal/", response_class=HTMLResponse)
        def demo_home(request: Request, q: str = ""):
            return demo.dashboard(q) if request.cookies.get("demo_session") else demo.login_page()

        @app.post("/demo-portal/login")
        def demo_login(user: str = Form(""), password: str = Form("")):
            resp = RedirectResponse("/demo-portal/", status_code=303)
            resp.set_cookie("demo_session", "ok", max_age=8 * 3600)
            return resp

        @app.get("/demo-portal/logout")
        def demo_logout():
            resp = RedirectResponse("/demo-portal/", status_code=303)
            resp.delete_cookie("demo_session")
            return resp

        @app.get("/demo-portal/app/{key}", response_class=HTMLResponse)
        def demo_app(key: str, request: Request):
            if not request.cookies.get("demo_session"):
                return RedirectResponse("/demo-portal/", status_code=303)
            return demo.app_page(key)

        @app.get("/demo-portal/app/{key}/export.xlsx")
        def demo_export(key: str, request: Request):
            if not request.cookies.get("demo_session"):
                raise HTTPException(401)
            p = cfg.workdir / "demo" / f"{key}-vulnerabilities.xlsx"
            demo.write_portal_xlsx(p, key)
            return FileResponse(p, filename=p.name)

        @app.get("/demo-github/pull/{n}", response_class=HTMLResponse)
        def demo_pr(n: int):
            if n < 1 or n > len(github.prs):
                raise HTTPException(404)
            pr = github.prs[n - 1]
            return (f"<html><body style='font-family:system-ui;max-width:860px;margin:30px auto'>"
                    f"<p style='color:#666'>DEMO pull request · {html.escape(pr['head'])} → {pr['base']}"
                    f"{' · draft' if pr['draft'] else ''} · labels: {', '.join(pr['labels'])}</p>"
                    f"<h2>{html.escape(pr['title'])}</h2><pre style='white-space:pre-wrap;background:#f6f8fa;"
                    f"padding:16px;border-radius:8px'>{html.escape(pr['body'])}</pre></body></html>")

    # ---------------- SPA ----------------
    if WEB_DIST.exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith(("api/", "demo-")):
                raise HTTPException(404)
            # index.html must be re-checked so a rebuilt UI shows up; the hashed /assets files can be cached
            return FileResponse(WEB_DIST / "index.html", headers={"Cache-Control": "no-cache"})
    else:
        @app.get("/", include_in_schema=False)
        def no_ui():
            return JSONResponse({"message": "UI not built. Run: cd web && npm install && npm run build"})

    return app
