"""Demo mode: mock reporting portal, sample vulnerable repo, Dependabot fixture, fake GitHub.
Lets a team try the whole flow locally with zero credentials."""
from __future__ import annotations

import html
import json
import subprocess
from pathlib import Path

from .models import Alert

DEMO_REPO = "acme/payments-api"
DEMO_KEY = "APP-1042"

# What the central portal knows (portal-style headers on purpose)
PORTAL_ROWS = [
    ["Application Key", "Repository", "Component Name", "Installed Version", "Language", "CVE ID",
     "Severity", "Vulnerability", "Fixed Version"],
    [DEMO_KEY, DEMO_REPO, "minimist", "0.0.8", "JavaScript", "CVE-2021-44906", "Critical", "Prototype pollution", ""],
    [DEMO_KEY, DEMO_REPO, "lodash", "4.17.15", "JavaScript", "CVE-2021-23337", "High", "Command injection", ""],
    [DEMO_KEY, DEMO_REPO, "lodash", "4.17.15", "JavaScript", "CVE-2020-8203", "High", "Prototype pollution", ""],
    [DEMO_KEY, DEMO_REPO, "werkzeug", "2.0.3", "Python", "CVE-2024-34069", "High", "Debugger RCE", ""],
    [DEMO_KEY, DEMO_REPO, "requests", "2.25.0", "Python", "CVE-2023-32681", "Medium", "Proxy-Authorization leak", ""],
    [DEMO_KEY, DEMO_REPO, "urllib3", "1.26.5", "Python", "CVE-2023-43804", "Medium", "Cookie header leak on redirect", "1.26.17"],
    [DEMO_KEY, DEMO_REPO, "left-pad", "1.3.0", "JavaScript", "CVE-2099-0001", "Low", "Example with no fix", ""],
]


def _alert(n, eco, pkg, manifest, ghsa, cve, sev, summary, rng, patched):
    return {"number": n, "state": "open", "html_url": "",
            "dependency": {"package": {"ecosystem": eco, "name": pkg}, "manifest_path": manifest},
            "security_advisory": {"ghsa_id": ghsa, "cve_id": cve, "summary": summary, "severity": sev},
            "security_vulnerability": {"severity": sev, "vulnerable_version_range": rng,
                                       "first_patched_version": {"identifier": patched} if patched else None}}


DEPENDABOT = [
    _alert(1, "npm", "lodash", "web/package-lock.json", "GHSA-35jh-r3h4-6jhm", "CVE-2021-23337", "high", "Command Injection in lodash", "< 4.17.21", "4.17.21"),
    _alert(2, "npm", "lodash", "web/package-lock.json", "GHSA-p6mc-m468-83gw", "CVE-2020-8203", "high", "Prototype Pollution in lodash", "< 4.17.19", "4.17.19"),
    _alert(3, "npm", "minimist", "web/package-lock.json", "GHSA-xvch-5gv4-984h", "CVE-2021-44906", "critical", "Prototype Pollution in minimist", "< 0.2.4", "0.2.4"),
    _alert(4, "pip", "requests", "api/requirements.txt", "GHSA-j8r2-6x86-q33q", "CVE-2023-32681", "medium", "Proxy-Authorization header leak", "< 2.31.0", "2.31.0"),
    _alert(5, "pip", "werkzeug", "api/requirements.txt", "GHSA-2g68-c3qc-8985", "CVE-2024-34069", "high", "Werkzeug debugger RCE", "< 3.0.3", "3.0.3"),
    _alert(6, "npm", "left-pad", "web/package-lock.json", "GHSA-demo-none-0001", "CVE-2099-0001", "low", "No fix yet", "<= 1.3.0", None),
]


def write_portal_xlsx(path: Path, key: str):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Vulnerabilities"
    ws.append([f"Vulnerability report — {key}"])
    ws.append([])
    for row in PORTAL_ROWS:
        if row[0] in ("Application Key", key):
            ws.append(row)
    for c in ws[3]:
        c.font = Font(bold=True)
    wb.save(path)


def ensure_demo_repo(root: Path) -> Path:
    """Create sample repo + bare remote once. Returns bare remote path."""
    bare = root / "remote.git"
    if bare.exists():
        return bare
    src = root / "src"
    (src / "web").mkdir(parents=True, exist_ok=True)
    (src / "api").mkdir(parents=True, exist_ok=True)
    (src / "web" / "package.json").write_text(json.dumps({
        "name": "payments-web", "version": "1.0.0",
        "scripts": {"test": "node -e \"require('lodash'); require('mkdirp'); console.log('tests ok')\""},
        "dependencies": {"lodash": "^4.17.15", "mkdirp": "0.5.1"}}, indent=2) + "\n")
    (src / "api" / "requirements.txt").write_text(
        "# payments api\nrequests==2.25.0\nflask>=2.0,<2.1\nwerkzeug==2.0.3\n")
    (src / "api" / "test_smoke.py").write_text("def test_imports():\n    import requests, flask\n")
    (src / ".gitignore").write_text("node_modules/\n__pycache__/\n")
    (src / "README.md").write_text("# payments-api (demo)\n")
    run = lambda c, cwd: subprocess.run(c, cwd=cwd, shell=True, check=True, capture_output=True)  # noqa: E731
    run("npm install --package-lock-only --ignore-scripts --no-audit --no-fund", src / "web")
    run("git init -q -b main && git add -A && git -c user.name=demo -c user.email=demo@x commit -qm init", src)
    run(f"git clone -q --bare {src} {bare}", root)
    return bare


class DemoGitHub:
    def __init__(self, base_url: str):
        self.base_url = base_url
        self.prs: list[dict] = []

    def dependabot_alerts(self, repo, severities=None, ecosystems=None):
        return [Alert.from_api(a) for a in DEPENDABOT]

    def advisories(self, cve_id: str = "", ghsa_id: str = ""):
        return []   # forces the portal-version fallback path for urllib3

    def default_branch(self, repo):
        return "main"

    def open_pr_for_branch(self, repo, branch):
        return None

    def create_pr(self, repo, head, base, title, body, labels=None, draft=False):
        self.prs.append({"repo": repo, "head": head, "base": base, "title": title, "body": body,
                         "labels": labels or [], "draft": draft})
        return f"{self.base_url}/demo-github/pull/{len(self.prs)}"


# ---------- mock portal HTML ----------
CSS = """body{font-family:system-ui;margin:0;background:#f4f6f8;color:#1d2733}header{background:#00175a;color:#fff;
padding:14px 24px;display:flex;justify-content:space-between}main{max-width:900px;margin:30px auto;background:#fff;
padding:24px;border-radius:8px}table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #e5e8eb;
padding:8px;text-align:left;font-size:14px}button,input{padding:8px 12px;font-size:14px}a{color:#006fcf}"""


def page(body: str, signed_in: bool) -> str:
    right = '<a href="/demo-portal/logout" style="color:#fff">Sign out</a>' if signed_in else ""
    return (f"<html><head><title>Central Vulnerability Reporting (demo)</title><style>{CSS}</style></head><body>"
            f"<header><b>Central Vulnerability Reporting · DEMO</b>{right}</header><main>{body}</main></body></html>")


def login_page() -> str:
    return page('<h2>Sign in</h2><form method="post" action="/demo-portal/login">'
                '<p><input name="user" placeholder="Username" id="user"></p>'
                '<p><input name="password" type="password" placeholder="Password (anything)" id="password"></p>'
                '<p><button id="signin">Sign in</button></p><p style="color:#666">Demo portal — any values work.</p>'
                '</form>', False)


def dashboard(q: str = "") -> str:
    apps = sorted({(r[0], r[1]) for r in PORTAL_ROWS[1:]})
    rows = "".join(f'<tr><td><a href="/demo-portal/app/{k}">{k}</a></td><td>{html.escape(repo)}</td></tr>'
                   for k, repo in apps if not q or q.lower() in k.lower() or q.lower() in repo.lower())
    return page(f'<h2>Applications</h2><form action="/demo-portal/"><input id="search" name="q" value="{html.escape(q)}" '
                f'placeholder="Search application key or repo"></form><br><table><tr><th>Key</th><th>Repository</th></tr>'
                f'{rows or "<tr><td colspan=2>No match</td></tr>"}</table>', True)


def app_page(key: str) -> str:
    rows = "".join(f"<tr><td>{r[2]}</td><td>{r[3]}</td><td>{r[5]}</td><td>{r[6]}</td></tr>"
                   for r in PORTAL_ROWS[1:] if r[0] == key)
    return page(f'<h2>{html.escape(key)} — open vulnerabilities</h2><p><a id="export" '
                f'href="/demo-portal/app/{key}/export.xlsx" download>Export to Excel</a></p>'
                f'<table><tr><th>Component</th><th>Version</th><th>CVE</th><th>Severity</th></tr>{rows}</table>', True)


DEMO_PORTAL_STEPS = [
    {"goto": "/demo-portal/"},
    {"fill": {"selector": "#search", "value": "{portal_key}"}},
    {"press": {"selector": "#search", "key": "Enter"}},
    {"click": "text={portal_key}"},
    {"download": {"click": "#export"}},
]
