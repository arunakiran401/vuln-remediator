"""Claude tool-use loop: applies a bump the deterministic fixers can't, or repairs a
build that the bump broke. Sandboxed to the repo directory; bounded iterations."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from ..models import FixTarget
from ..shell import run

log = logging.getLogger(__name__)

SYSTEM = """You are a senior engineer remediating a security vulnerability in a cloned repository.
Rules:
- Make the smallest change that upgrades the vulnerable dependency to AT LEAST the patched version and keeps the build/tests green.
- NEVER downgrade below the patched version, delete tests, skip tests, or disable security tooling to get a green build.
- Prefer adapting code to the new API over pinning other packages, unless a companion bump is required.
- Use run_build to verify. Call finish when the build passes, or give_up with a clear reason if it can't be fixed safely.
"""

TOOLS = [
    {"name": "list_dir", "description": "List files under a repo-relative directory (non-recursive).",
     "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "read_file", "description": "Read a repo-relative text file (first 40k chars).",
     "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "write_file", "description": "Overwrite a repo-relative text file with full new content.",
     "input_schema": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                      "required": ["path", "content"]}},
    {"name": "search", "description": "grep -rn for a fixed string in the repo (excluding node_modules/.git).",
     "input_schema": {"type": "object", "properties": {"pattern": {"type": "string"}}, "required": ["pattern"]}},
    {"name": "run_build", "description": "Run the project's build+test command. Returns exit code and log tail.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "finish", "description": "Done; build passes.",
     "input_schema": {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}},
    {"name": "give_up", "description": "Cannot fix safely.",
     "input_schema": {"type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]}},
]


class ApiRepairBackend:
    name = "api"

    def __init__(self, model: str, max_steps: int = 25, on_log=None):
        import anthropic  # optional dependency
        self.client = anthropic.Anthropic()
        self.model = model
        self.max_steps = max_steps
        self.on_log = on_log or (lambda m: log.info(m))

    def _safe(self, root: Path, rel: str) -> Path:
        p = (root / rel).resolve()
        if root.resolve() not in p.parents and p != root.resolve():
            raise ValueError("path escapes repository")
        if ".git" in p.relative_to(root.resolve()).parts:
            raise ValueError(".git is off-limits")
        return p

    def _exec(self, root: Path, build_cmd: str, build_dir: Path, name: str, args: dict) -> str:
        try:
            if name == "list_dir":
                p = self._safe(root, args["path"])
                return "\n".join(sorted(f"{c.name}/" if c.is_dir() else c.name for c in p.iterdir()
                                        if c.name not in (".git", "node_modules")))
            if name == "read_file":
                return self._safe(root, args["path"]).read_text(errors="replace")[:40000]
            if name == "write_file":
                p = self._safe(root, args["path"])
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(args["content"])
                return "ok"
            if name == "search":
                pat = args["pattern"].replace("'", "'\\''")
                return run(f"grep -rnF --exclude-dir=node_modules --exclude-dir=.git "
                           f"--exclude-dir=.venv-remediator -- '{pat}' . | head -80", cwd=root).output or "(no matches)"
            if name == "run_build":
                r = run(build_cmd, cwd=build_dir)
                return f"exit={r.code}\n{r.output[-6000:]}"
        except Exception as e:  # surface tool errors to the model
            return f"ERROR: {e}"
        return "unknown tool"

    def fix(self, repo_root: Path, target: FixTarget, build_cmd: str, build_dir: Path,
            context: str) -> tuple[bool, str]:
        advisories = "\n".join(f"- {a.ghsa_id} ({a.severity}): {a.summary}" for a in target.alerts)
        msgs = [{"role": "user", "content": (
            f"Ecosystem: {target.ecosystem}\nPackage: {target.package}\n"
            f"Manifest: {target.manifest_path}\nRequired version: >= {target.target_version}\n"
            f"Advisories:\n{advisories}\n\nBuild command (run from {build_dir.relative_to(repo_root) or '.'}): "
            f"{build_cmd}\n\nSituation:\n{context}")}]
        for step in range(self.max_steps):
            resp = self.client.messages.create(model=self.model, max_tokens=8000, system=SYSTEM,
                                               tools=TOOLS, messages=msgs)
            msgs.append({"role": "assistant", "content": resp.content})
            uses = [b for b in resp.content if b.type == "tool_use"]
            if not uses:
                return False, "model stopped without calling finish"
            results = []
            for u in uses:
                self.on_log(f"AI step {step + 1}: {u.name} {json.dumps(u.input)[:100]}")
                if u.name == "finish":
                    r = run(build_cmd, cwd=build_dir)  # trust but verify
                    if r.ok:
                        return True, u.input.get("summary", "")
                    results.append({"type": "tool_result", "tool_use_id": u.id,
                                    "content": f"Build still failing:\n{r.output[-4000:]}"})
                    continue
                if u.name == "give_up":
                    return False, u.input.get("reason", "")
                results.append({"type": "tool_result", "tool_use_id": u.id,
                                "content": self._exec(repo_root, build_cmd, build_dir, u.name, u.input)})
            msgs.append({"role": "user", "content": results})
        return False, f"step budget ({self.max_steps}) exhausted"
