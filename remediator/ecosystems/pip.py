"""pip fixer for requirements*.txt style manifests.

Pinned (==)  -> repin to the patched version.
Ranged       -> raise the floor (>=patched), keep other clauses that still allow it.
Absent       -> append a constraint for the transitive package.
pyproject/Pipfile/poetry are left to the AI fallback.
"""
from __future__ import annotations

import re
from pathlib import Path

from ..models import FixTarget
from .base import Fixer, UnsupportedManifest

REQ_LINE = re.compile(
    r"^(?P<lead>\s*)(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)(?P<extras>\[[^\]]*\])?"
    r"(?P<spec>[^;#]*?)(?P<tail>\s*(;[^#]*)?(#.*)?)$"
)


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


class PipFixer(Fixer):
    ecosystem = "pip"

    def apply(self, repo_root: Path, target: FixTarget) -> str:
        path = repo_root / target.manifest_path
        if not path.name.endswith(".txt") or not path.exists():
            raise UnsupportedManifest(f"{target.manifest_path} is not a requirements file")

        lines = path.read_text().splitlines(keepends=True)
        want, ver = norm(target.package), target.target_version
        changes = []
        for i, line in enumerate(lines):
            body = line.rstrip("\n")
            if not body.strip() or body.lstrip().startswith(("#", "-")):
                continue
            m = REQ_LINE.match(body)
            if not m or norm(m.group("name")) != want:
                continue
            spec = m.group("spec").strip()
            new_spec = _bump_spec(spec, ver)
            new = f"{m.group('lead')}{m.group('name')}{m.group('extras') or ''}{new_spec}{m.group('tail')}"
            nl = "\n" if line.endswith("\n") else ""
            lines[i] = new + nl
            changes.append(f"{m.group('name')}{spec or ' (unpinned)'} -> {new_spec}")

        if not changes:
            if lines and not lines[-1].endswith("\n"):
                lines[-1] += "\n"
            ids = ", ".join(a.ghsa_id for a in target.alerts)
            lines.append(f"{target.package}>={ver}  # vuln-remediation: transitive pin ({ids})\n")
            changes.append(f"added transitive constraint {target.package}>={ver}")

        path.write_text("".join(lines))
        return "; ".join(changes)

    def build_command(self, project_dir: Path) -> str:
        reqs = sorted(p.name for p in project_dir.glob("requirements*.txt"))
        installs = " && ".join(f".venv-remediator/bin/pip install -q -r {r}" for r in reqs) or "true"
        has_tests = any(project_dir.glob("test*")) or any(project_dir.glob("**/test_*.py"))
        test = (".venv-remediator/bin/pip install -q pytest && .venv-remediator/bin/python -m pytest -q"
                if has_tests else ".venv-remediator/bin/pip check")
        return f"python3 -m venv .venv-remediator && {installs} && {test}"


def _bump_spec(spec: str, ver: str) -> str:
    if not spec:
        return f">={ver}"
    clauses = [c.strip() for c in spec.split(",") if c.strip()]
    if any(c.startswith("==") or c.startswith("===") for c in clauses):
        return f"=={ver}"
    kept = [c for c in clauses if not c.startswith((">=", ">", "~=", "<", "<="))]
    # drop upper bounds that would exclude the patched version — conservative: drop all upper bounds
    return ",".join([f">={ver}"] + kept)
