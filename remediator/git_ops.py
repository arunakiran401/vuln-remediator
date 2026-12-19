"""Git operations: clone, branch, commit, push."""
from __future__ import annotations

import shlex
from pathlib import Path

from .shell import run


class GitRepo:
    def __init__(self, path: Path, token: str = ""):
        self.path = path
        self.token = token

    @classmethod
    def clone(cls, url: str, dest: Path, token: str = "", branch: str | None = None) -> "GitRepo":
        dest.parent.mkdir(parents=True, exist_ok=True)
        b = f"--branch {shlex.quote(branch)} " if branch else ""
        r = run(f"git clone --depth 50 {b}{shlex.quote(url)} {shlex.quote(str(dest))}",
                cwd=dest.parent, redact=(token,))
        if not r.ok:
            raise RuntimeError(f"clone failed: {r.output}")
        repo = cls(dest, token)
        repo._git('config user.name "vuln-remediation-agent"')
        repo._git('config user.email "vuln-remediation-agent@users.noreply.github.com"')
        # never commit build artefacts, even if the target repo lacks a .gitignore
        with open(dest / ".git" / "info" / "exclude", "a") as f:
            f.write("\nnode_modules/\n.venv-remediator/\ntarget/\nbuild/\ndist/\n__pycache__/\n.pytest_cache/\nREPAIR.md\n")
        return repo

    def _git(self, args: str, check: bool = True):
        r = run(f"git {args}", cwd=self.path, redact=(self.token,))
        if check and not r.ok:
            raise RuntimeError(f"git {args} failed: {r.output}")
        return r

    def worktree(self, branch: str, path: Path, base: str) -> "GitRepo":
        """Isolated checkout per fix so items can wait on humans independently."""
        if (path / ".git").exists():
            return GitRepo(path, self.token)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._git(f"worktree add -f -B {shlex.quote(branch)} {shlex.quote(str(path))} {shlex.quote(base)}")
        return GitRepo(path, self.token)

    def current_branch(self) -> str:
        return self._git("rev-parse --abbrev-ref HEAD").output.strip()

    def reset_to(self, ref: str):
        self._git(f"checkout -f {shlex.quote(ref)}")
        self._git("clean -fdx -e node_modules -e .venv-remediator")

    def new_branch(self, name: str, base: str):
        self.reset_to(base)
        self._git(f"checkout -B {shlex.quote(name)}")

    def remote_branch_exists(self, name: str) -> bool:
        r = self._git(f"ls-remote --heads origin {shlex.quote(name)}", check=False)
        return bool(r.output.strip())

    def diff(self) -> str:
        return self._git("diff").output

    def has_changes(self) -> bool:
        return bool(self._git("status --porcelain").output.strip())

    def commit_all(self, message: str):
        self._git("add -A")
        self._git(f"commit -m {shlex.quote(message)}")

    def push(self, branch: str):
        self._git(f"push -f origin {shlex.quote(branch)}")
