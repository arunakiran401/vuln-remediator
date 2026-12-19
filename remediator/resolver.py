"""Resolve each portal finding to a patched version.

Order: repo Dependabot alert (CVE/GHSA match, then package+ecosystem) ->
GitHub Advisory DB by CVE/GHSA -> portal's own fixed version (if allowed)."""
from __future__ import annotations

import logging
import re
from typing import Callable, Optional

from packaging.version import InvalidVersion, Version

from .intake.xls_parser import ECOSYSTEM_MAP, Finding
from .models import Alert, FixTarget

log = logging.getLogger(__name__)
SEV_ORDER = ["critical", "high", "medium", "moderate", "low", "unknown"]


def _vkey(v: str):
    try:
        return (1, Version(v))
    except InvalidVersion:
        return (0, v)


def norm_pkg(name: str, eco: str) -> str:
    n = name.strip().lower()
    return re.sub(r"[-_.]+", "-", n) if eco == "pip" else n


def is_major_bump(cur: str, new: str) -> bool:
    try:
        a, b = Version(cur), Version(new)
        return b.major > a.major or (a.major == 0 and b.minor > a.minor)
    except InvalidVersion:
        return False


def resolve(findings: list[Finding], alerts: list[Alert], advisory_lookup: Optional[Callable] = None,
            fallback_to_portal: bool = True) -> list[Finding]:
    by_id: dict[str, list[Alert]] = {}
    by_pkg: dict[tuple, list[Alert]] = {}
    for a in alerts:
        for key in filter(None, [a.cve_id, a.ghsa_id]):
            by_id.setdefault(key.upper(), []).append(a)
        by_pkg.setdefault((a.ecosystem, norm_pkg(a.package, a.ecosystem)), []).append(a)

    for f in findings:
        cands: list[Alert] = []
        for key in filter(None, [f.cve, f.ghsa]):
            cands += by_id.get(key.upper(), [])
        if f.ecosystem:
            cands = [a for a in cands if a.ecosystem == f.ecosystem] or cands
        cands = [a for a in cands if norm_pkg(a.package, a.ecosystem) == norm_pkg(f.package, a.ecosystem)] or \
            ([] if f.cve or f.ghsa else cands)
        if not cands:
            if f.ecosystem:
                cands = by_pkg.get((f.ecosystem, norm_pkg(f.package, f.ecosystem)), [])
            else:
                cands = [a for (eco, p), lst in by_pkg.items() for a in lst if p == norm_pkg(f.package, eco)]

        patched = [a for a in cands if a.patched_version]
        if patched:
            best = max(patched, key=lambda a: _vkey(a.patched_version))
            f.patched_version, f.source, f.status = best.patched_version, "dependabot", "resolved"
            f.ecosystem = f.ecosystem or best.ecosystem
            f.manifest = f.manifest or best.manifest_path
            f.ghsa = f.ghsa or best.ghsa_id
            f.cve = f.cve or (best.cve_id or "")
            f.title = f.title or best.summary
            f.note = f"Dependabot alert #{best.number}"
            continue
        if cands:
            f.status, f.note = "no_fix", "Dependabot: no patched version published yet"

        if advisory_lookup and (f.cve or f.ghsa):
            try:
                for adv in advisory_lookup(cve_id=f.cve, ghsa_id=f.ghsa):
                    for v in adv.get("vulnerabilities", []):
                        pkg = v.get("package", {})
                        eco = ECOSYSTEM_MAP.get(str(pkg.get("ecosystem", "")).lower(), str(pkg.get("ecosystem", "")).lower())
                        if norm_pkg(pkg.get("name", ""), eco) != norm_pkg(f.package, eco):
                            continue
                        fpv = v.get("first_patched_version")
                        fpv = fpv.get("identifier") if isinstance(fpv, dict) else fpv
                        if fpv:
                            f.patched_version, f.source, f.status = fpv, "advisory", "resolved"
                            f.ecosystem = f.ecosystem or eco
                            f.ghsa = f.ghsa or adv.get("ghsa_id", "")
                            f.title = f.title or adv.get("summary", "")
                            f.note = "GitHub Advisory Database"
                if f.status == "resolved":
                    continue
            except Exception as e:  # network / rate limit — don't fail the whole plan
                f.note = f"advisory lookup failed: {e}"

        if fallback_to_portal and f.portal_fixed_version:
            f.patched_version, f.source, f.status = f.portal_fixed_version, "portal", "resolved"
            f.note = "Portal-provided fix version (not confirmed by Dependabot)"
            continue
        if f.status == "pending":
            f.status, f.note = "unmatched", f.note or "No Dependabot alert or advisory matched"

    for f in findings:
        if f.status == "resolved" and f.ecosystem not in ("npm", "pip", "maven"):
            f.note += f" · ecosystem '{f.ecosystem or '?'}' needs AI bump"
    return findings


def to_targets(findings: list[Finding]) -> list[FixTarget]:
    groups: dict[tuple, list[Finding]] = {}
    for f in findings:
        if f.selected and f.status == "resolved":
            groups.setdefault((f.ecosystem, f.manifest, norm_pkg(f.package, f.ecosystem)), []).append(f)
    targets = []
    for (eco, manifest, _), fs in groups.items():
        version = max((f.patched_version for f in fs), key=_vkey)
        alerts = [Alert(number=int(f.id[1:]) if f.id[1:].isdigit() else 0, ecosystem=eco, package=fs[0].package,
                        manifest_path=manifest, severity=f.severity, ghsa_id=f.ghsa or f.cve, cve_id=f.cve or None,
                        summary=f.title, vulnerable_range=f"= {f.current_version}" if f.current_version else "",
                        patched_version=f.patched_version) for f in fs]
        targets.append(FixTarget(eco, fs[0].package, manifest, version, alerts))
    targets.sort(key=lambda t: SEV_ORDER.index(t.max_severity) if t.max_severity in SEV_ORDER else 99)
    return targets
