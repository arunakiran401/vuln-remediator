"""Per-team configuration (remediator.yaml). Secrets come from env vars, never from the file."""
from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

import yaml

DEFAULTS: dict[str, Any] = {
    "demo": False,
    "workdir": "~/.remediator/work",
    "github": {
        "api_url": "https://api.github.com",
        "clone_url": "https://x-access-token:{token}@github.com/{repo}.git",
        "web_url": "https://github.com",
        "token_env": "GITHUB_TOKEN",
        "labels": ["security", "dependencies"],
    },
    "portal": {
        "name": "Vulnerability reporting portal",
        "base_url": "",
        "login_url": "/",
        "logged_in_selector": "",
        "browser_channel": "chromium",       # chromium | chrome | msedge
        "session_dir": "~/.remediator/portal-profile",
        "download_timeout_ms": 60000,
        "export_steps": [],
    },
    "columns": {},                          # field -> header or [aliases]; merged over built-ins
    "resolver": {
        "use_dependabot": True,
        "use_advisory_db": True,
        "fallback_to_portal_version": True,
    },
    "remediation": {
        "base_branch": None,
        "min_severity": "low",
        "build_overrides": {},              # "path/to/project": "build cmd"
        "build_timeout_s": 1800,
    },
    "ai": {
        "backend": "api",                   # api | claude-code | none
        "model": "claude-sonnet-5-5",
        "escalation_model": "claude-opus-5-5",
        "max_steps": 25,
        "auto_repair": False,               # False -> ask human before AI touches code
    },
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


class Config(dict):
    path: Path | None = None

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Config":
        candidates = [path, os.getenv("REMEDIATOR_CONFIG"), "remediator.yaml"]
        data, used = {}, None
        for c in candidates:
            if c and Path(c).expanduser().exists():
                used = Path(c).expanduser().resolve()
                data = yaml.safe_load(used.read_text()) or {}
                break
        cfg = cls(_merge(DEFAULTS, data))
        cfg.path = used
        return cfg

    # convenience
    @property
    def demo(self) -> bool:
        return bool(self["demo"])

    @property
    def workdir(self) -> Path:
        p = Path(self["workdir"]).expanduser()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def github_token(self) -> str:
        return os.getenv(self["github"]["token_env"], "")

    @property
    def ai_available(self) -> bool:
        b = self["ai"]["backend"]
        if b == "api":
            return bool(os.getenv("ANTHROPIC_API_KEY"))
        if b == "claude-code":
            from shutil import which
            return which("claude") is not None
        return False

    def public(self) -> dict:
        """Safe view for the UI (no secrets)."""
        return {
            "config_file": str(self.path) if self.path else None,
            "demo": self.demo,
            "portal": {k: self["portal"][k] for k in ("name", "base_url", "browser_channel")},
            "portal_steps": len(self["portal"]["export_steps"]),
            "github": {"api_url": self["github"]["api_url"], "token_present": bool(self.github_token) or self.demo},
            "ai": {**{k: self["ai"][k] for k in ("backend", "model", "escalation_model", "auto_repair", "max_steps")},
                   "available": self.ai_available},
            "remediation": self["remediation"],
        }
