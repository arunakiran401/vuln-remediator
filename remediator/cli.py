"""CLI: `remediator ui | init | login | plan`."""
from __future__ import annotations

import argparse
import logging
import shutil
import sys
import webbrowser
from pathlib import Path

from .config import Config

EXAMPLE = Path(__file__).resolve().parent.parent / "remediator.example.yaml"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="remediator", description="Vulnerability remediation agent")
    p.add_argument("--config", help="path to remediator.yaml")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    ui = sub.add_parser("ui", help="start the web UI")
    ui.add_argument("--port", type=int, default=8765)
    ui.add_argument("--host", default="127.0.0.1")
    ui.add_argument("--demo", action="store_true", help="mock portal + sample repo, no credentials needed")
    ui.add_argument("--no-browser", action="store_true")

    sub.add_parser("init", help="write a starter remediator.yaml")
    sub.add_parser("login", help="open a browser to sign in to the reporting portal")

    plan = sub.add_parser("plan", help="parse an export + resolve fix versions (no changes)")
    plan.add_argument("repo")
    plan.add_argument("--xls", required=True, type=Path)

    a = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")

    if a.cmd == "init":
        if Path("remediator.yaml").exists():
            print("remediator.yaml already exists")
            return 1
        shutil.copy(EXAMPLE, "remediator.yaml")
        print("Wrote remediator.yaml — edit the portal and columns sections for your team.")
        return 0

    cfg = Config.load(a.config)

    if a.cmd == "ui":
        import uvicorn

        from .server.app import create_app
        if a.demo:
            cfg["demo"] = True
        app = create_app(cfg, a.port)
        url = f"http://{a.host}:{a.port}"
        print(f"\n  vuln-remediator UI → {url}{'   (demo mode)' if cfg.demo else ''}\n")
        if not a.no_browser:
            webbrowser.open(url)
        uvicorn.run(app, host=a.host, port=a.port, log_level="warning")
        return 0

    if a.cmd == "login":
        from .intake.portal import PortalClient
        ok = PortalClient(cfg["portal"], print).login()
        return 0 if ok else 1

    if a.cmd == "plan":
        from .github_client import GitHubClient
        from .intake.xls_parser import parse
        from .resolver import resolve
        findings, info = parse(a.xls, cfg["columns"], a.repo)
        gh = GitHubClient(cfg.github_token, cfg["github"]["api_url"]) if cfg.github_token else None
        alerts = gh.dependabot_alerts(a.repo) if gh else []
        resolve(findings, alerts, gh.advisories if gh else None, cfg["resolver"]["fallback_to_portal_version"])
        print(f"Columns: {info['mapped']}\n")
        print(f"{'package':24} {'current':10} {'patched':10} {'sev':9} {'source':11} status")
        for f in findings:
            print(f"{f.package[:24]:24} {f.current_version[:10]:10} {f.patched_version[:10]:10} {f.severity:9} "
                  f"{f.source:11} {f.status}  {f.note}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
