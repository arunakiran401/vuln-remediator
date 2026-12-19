"""Repair backend that drives the developer's local Claude Code CLI headlessly.

`claude -p` cannot stop to ask a person: tools outside the allow-list are refused, not prompted.
The pipeline re-runs the build itself afterwards, so the result is always verified."""
from __future__ import annotations

import re
import shlex
import subprocess
from pathlib import Path

from ..models import FixTarget
from ..shell import run

DEFAULT_TOOLS = ["Read", "Edit", "Write", "Glob", "Grep",
                 "Bash(npm *)", "Bash(yarn *)", "Bash(pnpm *)", "Bash(mvn *)", "Bash(./mvnw *)",
                 "Bash(python3 *)", "Bash(pip *)", "Bash(.venv-remediator/bin/*)"]

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

RULES = """Rules: make the smallest change that keeps the dependency at or above the required version and
makes the build/tests pass. Never downgrade it, delete or skip tests, or disable checks. Do not run git."""


class ClaudeCodeRepairBackend:
    name = "claude-code"

    def __init__(self, model: str = "", allowed_tools: list[str] | None = None, timeout_s: int = 1500, on_log=None):
        self.model = model
        self.tools = allowed_tools or DEFAULT_TOOLS
        self.timeout_s = timeout_s
        self.on_log = on_log or (lambda m: None)

    def fix(self, repo_root: Path, target: FixTarget, build_cmd: str, build_dir: Path,
            context: str) -> tuple[bool, str]:
        rel = build_dir.relative_to(repo_root) if build_dir != repo_root else Path(".")
        prompt = (f"Security remediation: {target.ecosystem} package {target.package} must be >= "
                  f"{target.target_version} (manifest {target.manifest_path}).\n{context[-6000:]}\n\n"
                  f"Verify with: cd {rel} && {build_cmd}\n{RULES}\nEnd with a 2-line summary of what you changed.")
        cmd = ["claude", "-p", prompt, "--permission-mode", "acceptEdits",
               "--allowedTools", *self.tools, "--output-format", "text"]
        if self.model:
            cmd += ["--model", self.model]
        self.on_log("Handing off to local Claude Code (headless)…")
        try:
            p = subprocess.run(cmd, cwd=repo_root, capture_output=True, text=True, timeout=self.timeout_s,
                               stdin=subprocess.DEVNULL)
            # stdout is Claude's answer (it goes into the PR body); stderr is CLI noise — log it only
            if p.stderr.strip():
                self.on_log(f"claude stderr: {ANSI.sub('', p.stderr.strip())[-400:]}")
            out = ANSI.sub("", p.stdout or "")
        except FileNotFoundError:
            return False, "`claude` CLI not found on PATH"
        except subprocess.TimeoutExpired:
            return False, f"Claude Code timed out after {self.timeout_s}s"
        self.on_log(out.strip()[-800:])
        r = run(build_cmd, cwd=build_dir)
        return (True, out.strip()[-600:]) if r.ok else (False, f"Build still failing after Claude Code:\n{r.output[-1500:]}")


def make_backend(ai_cfg: dict, on_log=None):
    b = ai_cfg.get("backend", "none")
    if b == "api":
        from .api_backend import ApiRepairBackend
        return ApiRepairBackend(ai_cfg["model"], ai_cfg.get("max_steps", 25), on_log=on_log)
    if b == "claude-code":
        return ClaudeCodeRepairBackend(ai_cfg.get("model", ""), ai_cfg.get("allowed_tools"), on_log=on_log)
    return None


__all__ = ["make_backend", "shlex"]
