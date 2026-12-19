"""Core data models."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Alert:
    number: int
    ecosystem: str            # npm | pip | maven | ...
    package: str              # e.g. "lodash", "requests", "org.foo:bar"
    manifest_path: str        # e.g. "package.json", "services/api/requirements.txt"
    severity: str
    ghsa_id: str
    cve_id: Optional[str]
    summary: str
    vulnerable_range: str
    patched_version: Optional[str]
    html_url: str = ""

    @classmethod
    def from_api(cls, a: dict) -> "Alert":
        dep = a.get("dependency", {})
        pkg = dep.get("package", {})
        adv = a.get("security_advisory", {})
        vuln = a.get("security_vulnerability", {})
        patched = (vuln.get("first_patched_version") or {}).get("identifier")
        return cls(
            number=a["number"],
            ecosystem=pkg.get("ecosystem", "").lower(),
            package=pkg.get("name", ""),
            manifest_path=dep.get("manifest_path", ""),
            severity=(vuln.get("severity") or adv.get("severity") or "unknown").lower(),
            ghsa_id=adv.get("ghsa_id", ""),
            cve_id=adv.get("cve_id"),
            summary=adv.get("summary", ""),
            vulnerable_range=vuln.get("vulnerable_version_range", ""),
            patched_version=patched,
            html_url=a.get("html_url", ""),
        )


@dataclass
class FixTarget:
    """All alerts for one package in one manifest, collapsed to a single bump."""
    ecosystem: str
    package: str
    manifest_path: str
    target_version: str
    alerts: list[Alert] = field(default_factory=list)

    @property
    def max_severity(self) -> str:
        order = ["critical", "high", "medium", "moderate", "low", "unknown"]
        sev = [a.severity for a in self.alerts]
        return min(sev, key=lambda s: order.index(s) if s in order else len(order))

    @property
    def branch_name(self) -> str:
        safe = self.package.replace("/", "-").replace(":", "-").replace("@", "")
        return f"vuln-remediation/{self.ecosystem}/{safe}-{self.target_version}"


@dataclass
class FixResult:
    target: FixTarget
    status: str               # pr_created | dry_run_ok | build_failed | skipped | error
    detail: str = ""
    pr_url: Optional[str] = None
    ai_assisted: bool = False
