"""Parse the portal's vulnerability export (xlsx / xls / csv) into Findings.

Header names differ per portal, so each field has built-in aliases that teams can
extend or override via `columns:` in remediator.yaml."""
from __future__ import annotations

import csv
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

BUILTIN_ALIASES: dict[str, list[str]] = {
    "package": ["package", "package name", "component", "component name", "library", "dependency",
                "artifact", "module", "name"],
    "current_version": ["version", "current version", "installed version", "component version",
                        "detected version", "vulnerable version"],
    "fixed_version": ["fixed version", "fix version", "patched version", "remediation version",
                      "recommended version", "fixed in"],
    "ecosystem": ["ecosystem", "language", "package type", "package manager", "type"],
    "cve": ["cve", "cve id", "cve number", "vulnerability id", "vuln id"],
    "ghsa": ["ghsa", "ghsa id", "advisory id"],
    "severity": ["severity", "risk", "risk rating", "priority", "cvss severity"],
    "title": ["title", "summary", "description", "vulnerability", "vulnerability name"],
    "manifest": ["manifest", "file", "file path", "path", "location", "manifest path"],
    "repo": ["repo", "repository", "repo name", "repository name"],
}

ECOSYSTEM_MAP = {
    "npm": "npm", "node": "npm", "nodejs": "npm", "javascript": "npm", "js": "npm", "yarn": "npm",
    "typescript": "npm", "pip": "pip", "pypi": "pip", "python": "pip", "maven": "maven", "java": "maven",
    "gradle": "gradle", "nuget": "nuget", ".net": "nuget", "go": "go", "golang": "go",
    "rubygems": "rubygems", "ruby": "rubygems", "composer": "composer", "php": "composer",
    "cargo": "rust", "rust": "rust",
}
SEVERITY_MAP = {"critical": "critical", "high": "high", "medium": "medium", "moderate": "medium",
                "low": "low", "info": "low", "informational": "low", "p1": "critical", "p2": "high",
                "p3": "medium", "p4": "low"}


@dataclass
class Finding:
    id: str
    package: str
    current_version: str = ""
    ecosystem: str = ""
    cve: str = ""
    ghsa: str = ""
    severity: str = "unknown"
    title: str = ""
    manifest: str = ""
    portal_fixed_version: str = ""
    # filled by resolver
    patched_version: str = ""
    source: str = ""            # dependabot | advisory | portal
    status: str = "pending"     # resolved | no_fix | unmatched | unsupported
    note: str = ""
    selected: bool = False
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _norm(h) -> str:
    return re.sub(r"[\s_\-]+", " ", str(h or "")).strip().lower()


def _rows(path: Path) -> list[list]:
    suf = path.suffix.lower()
    if suf == ".csv":
        with open(path, newline="", encoding="utf-8-sig") as f:
            return [r for r in csv.reader(f)]
    if suf in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb.active
        return [list(r) for r in ws.iter_rows(values_only=True)]
    if suf == ".xls":
        try:
            import xlrd
        except ImportError as e:
            raise RuntimeError("Legacy .xls needs `pip install xlrd` (or export as .xlsx/.csv)") from e
        sh = xlrd.open_workbook(str(path)).sheet_by_index(0)
        return [sh.row_values(i) for i in range(sh.nrows)]
    raise RuntimeError(f"Unsupported file type {suf}")


def build_aliases(overrides: dict) -> dict[str, list[str]]:
    aliases = {k: list(v) for k, v in BUILTIN_ALIASES.items()}
    for fld, val in (overrides or {}).items():
        vals = [val] if isinstance(val, str) else list(val)
        aliases[fld] = [_norm(v) for v in vals] + aliases.get(fld, [])
    return aliases


def parse(path: str | Path, column_overrides: Optional[dict] = None, repo: str = "") -> tuple[list[Finding], dict]:
    """Returns (findings, info) where info explains the column mapping it used."""
    rows = _rows(Path(path))
    aliases = build_aliases(column_overrides or {})

    # locate header row: the one (within first 15) matching most aliases
    best_idx, best_map = -1, {}
    for i, row in enumerate(rows[:15]):
        heads = [_norm(c) for c in row]
        mapping = {}
        for fld, names in aliases.items():
            for name in names:  # first alias wins; overrides are first
                if name in heads:
                    mapping[fld] = heads.index(name)
                    break
        if len(mapping) > len(best_map):
            best_idx, best_map = i, mapping
    if "package" not in best_map:
        raise RuntimeError("Could not find a package/component column. Add `columns: {package: '<header>'}` "
                           "to remediator.yaml.")

    headers = [str(c or "") for c in rows[best_idx]]
    findings: list[Finding] = []
    repo_short = repo.split("/")[-1].lower() if repo else ""
    for n, row in enumerate(rows[best_idx + 1:], start=1):
        if not row or all(c in (None, "") for c in row):
            continue

        def g(fld):
            idx = best_map.get(fld)
            v = row[idx] if idx is not None and idx < len(row) else ""
            return "" if v is None else str(v).strip()

        pkg = g("package")
        if not pkg:
            continue
        if repo_short and g("repo") and g("repo").lower().split("/")[-1] != repo_short:
            continue
        eco = ECOSYSTEM_MAP.get(g("ecosystem").lower(), g("ecosystem").lower())
        sev = SEVERITY_MAP.get(g("severity").lower(), g("severity").lower() or "unknown")
        cve = g("cve").upper()
        ghsa = g("ghsa")
        if cve.startswith("GHSA-"):
            ghsa, cve = cve, ""
        findings.append(Finding(
            id=f"f{n}", package=pkg, current_version=g("current_version").lstrip("vV"), ecosystem=eco,
            cve=cve, ghsa=ghsa, severity=sev, title=g("title"), manifest=g("manifest"),
            portal_fixed_version=g("fixed_version").lstrip("vV"),
            raw={h: ("" if c is None else str(c)) for h, c in zip(headers, row)},
        ))
    info = {"header_row": best_idx + 1, "mapped": {f: headers[i] for f, i in best_map.items()},
            "rows": len(findings)}
    return findings, info
