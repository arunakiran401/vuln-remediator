"""PR title/body for a remediated item."""
from __future__ import annotations


def pr_title(it) -> str:
    ids = ", ".join(it.cves[:3]) + ("…" if len(it.cves) > 3 else "")
    return f"fix(deps): bump {it.package} to {it.to_version} [{it.severity}]" + (f" ({ids})" if ids else "")


def pr_body(it) -> str:
    checks = "\n".join(f"- {'✅' if c['ok'] and not c.get('warn') else '⚠️' if c['ok'] else '❌'} "
                       f"{c['name']}{' — ' + c['detail'] if c.get('detail') else ''}" for c in it.checks)
    parts = [
        f"## Security remediation: `{it.package}` {it.from_version or '?'} → `{it.to_version}`",
        f"**Severity:** {it.severity}  \n**Advisories:** {', '.join(it.cves) or 'n/a'}  \n"
        f"**Manifest:** `{it.manifest}`  \n**Change:** {it.change}",
        f"### Verification\n`{it.build_cmd or 'no build configured'}` — ✅ passed"
        + ("" if it.baseline_green else "  \n_Note: the base branch build was already failing before this change._"),
        f"### Policy checks\n{checks}",
    ]
    if it.major:
        parts.append("> ⚠️ **Major-version upgrade** — check release notes for breaking changes.")
    if it.ai_assisted:
        parts.append(f"### 🤖 AI-assisted changes\n{it.ai_note[:1500]}\n\n"
                     "> Code beyond the version bump was changed by Claude. Review carefully.")
    parts.append("---\n_Opened by vuln-remediator after human approval._")
    return "\n\n".join(parts)
