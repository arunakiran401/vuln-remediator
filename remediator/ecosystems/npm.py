"""npm / yarn / pnpm fixer.

Direct dependency  -> bump the range in package.json (keeps ^ / ~ prefix).
Transitive         -> add an override (npm `overrides`, yarn `resolutions`, pnpm `pnpm.overrides`).
Then regenerate the lockfile without running install scripts.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..models import FixTarget
from ..shell import run
from .base import Fixer, UnsupportedManifest

DEP_SECTIONS = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")


def detect_pm(d: Path) -> str:
    if (d / "pnpm-lock.yaml").exists():
        return "pnpm"
    if (d / "yarn.lock").exists():
        return "yarn"
    return "npm"


class NpmFixer(Fixer):
    ecosystem = "npm"

    def apply(self, repo_root: Path, target: FixTarget) -> str:
        d = self.project_dir(repo_root, target)
        pkg_json = d / "package.json"
        if not pkg_json.exists():
            raise UnsupportedManifest(f"no package.json next to {target.manifest_path}")

        raw = pkg_json.read_text()
        indent = _detect_indent(raw)
        data = json.loads(raw)
        name, ver = target.package, target.target_version
        pm = detect_pm(d)
        changes = []

        direct = [s for s in DEP_SECTIONS if name in data.get(s, {})]
        for section in direct:
            if section == "peerDependencies":
                continue
            old = data[section][name]
            m = re.match(r"^\s*([~^]|>=)?", old)
            prefix = m.group(1) if m and m.group(1) in ("^", "~") else ""
            data[section][name] = f"{prefix}{ver}"
            changes.append(f"{section}: {name} {old} -> {prefix}{ver}")

        if not changes:  # transitive
            if pm == "yarn":
                data.setdefault("resolutions", {})[name] = ver
                changes.append(f"resolutions: {name} -> {ver}")
            elif pm == "pnpm":
                data.setdefault("pnpm", {}).setdefault("overrides", {})[name] = ver
                changes.append(f"pnpm.overrides: {name} -> {ver}")
            else:
                data.setdefault("overrides", {})[name] = ver
                changes.append(f"overrides: {name} -> {ver} (transitive)")

        if direct:
            # surgical text edit keeps the file's formatting -> minimal PR diff
            new_raw = raw
            for section in direct:
                if section == "peerDependencies":
                    continue
                old = json.loads(raw)[section][name]
                pat = re.compile(rf'("{re.escape(name)}"\s*:\s*"){re.escape(old)}(")')
                new_raw = pat.sub(lambda m: f"{m.group(1)}{data[section][name]}{m.group(2)}", new_raw, count=1)
            if json.loads(new_raw) != data:  # fallback if text edit missed something
                new_raw = json.dumps(data, indent=indent) + ("\n" if raw.endswith("\n") else "")
            pkg_json.write_text(new_raw)
        else:
            pkg_json.write_text(json.dumps(data, indent=indent) + ("\n" if raw.endswith("\n") else ""))

        lock_cmd = {
            "npm": "npm install --package-lock-only --ignore-scripts --no-audit --no-fund",
            "yarn": "yarn install --mode update-lockfile",
            "pnpm": "pnpm install --lockfile-only --ignore-scripts",
        }[pm]
        r = run(lock_cmd, cwd=d)
        if not r.ok:
            raise RuntimeError(f"lockfile refresh failed:\n{r.output[-3000:]}")
        return f"[{pm}] " + "; ".join(changes)

    def build_command(self, project_dir: Path) -> str:
        pm = detect_pm(project_dir)
        install = {"npm": "npm ci --no-audit --no-fund",
                   "yarn": "yarn install --frozen-lockfile",
                   "pnpm": "pnpm install --frozen-lockfile"}[pm]
        runner = "npm run" if pm == "npm" else pm
        scripts = {}
        try:
            scripts = json.loads((project_dir / "package.json").read_text()).get("scripts", {})
        except Exception:
            pass
        steps = [install]
        if "build" in scripts:
            steps.append(f"{runner} build")
        if "test" in scripts and "no test specified" not in scripts["test"]:
            steps.append(f"{runner} test")
        return "CI=true " + " && CI=true ".join(steps)


def _detect_indent(raw: str) -> int:
    m = re.search(r"\n( +)\"", raw)
    return len(m.group(1)) if m else 2
