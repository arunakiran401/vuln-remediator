"""XLS parsing + Dependabot resolution (no network)."""
from remediator import demo
from remediator.intake.xls_parser import parse
from remediator.models import Alert
from remediator.resolver import is_major_bump, resolve, to_targets


def _findings(tmp_path):
    p = tmp_path / "export.xlsx"
    demo.write_portal_xlsx(p, demo.DEMO_KEY)
    return parse(p, {}, demo.DEMO_REPO)


def test_parser_finds_header_below_title_and_maps_aliases(tmp_path):
    findings, info = _findings(tmp_path)
    assert info["header_row"] == 3
    assert info["mapped"]["package"] == "Component Name"
    assert info["mapped"]["current_version"] == "Installed Version"
    f = next(f for f in findings if f.package == "werkzeug")
    assert (f.ecosystem, f.severity, f.cve) == ("pip", "high", "CVE-2024-34069")


def test_parser_column_override(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("Lib,Ver,Vuln Ref,Rating\nlodash,4.17.15,CVE-2021-23337,P2\n")
    findings, info = parse(p, {"package": "Lib", "current_version": "Ver", "cve": "Vuln Ref", "severity": "Rating"})
    assert findings[0].package == "lodash" and findings[0].severity == "high"


def test_resolver_sources_and_statuses(tmp_path):
    findings, _ = _findings(tmp_path)
    alerts = [Alert.from_api(a) for a in demo.DEPENDABOT]
    resolve(findings, alerts, advisory_lookup=lambda **k: [], fallback_to_portal=True)
    by = {(f.package, f.cve): f for f in findings}
    assert by[("lodash", "CVE-2021-23337")].patched_version == "4.17.21"
    assert by[("lodash", "CVE-2021-23337")].manifest == "web/package-lock.json"
    assert by[("urllib3", "CVE-2023-43804")].source == "portal"
    assert by[("left-pad", "CVE-2099-0001")].status == "no_fix"


def test_advisory_db_fallback(tmp_path):
    findings, _ = _findings(tmp_path)
    adv = lambda **k: [{"ghsa_id": "GHSA-v845", "vulnerabilities": [  # noqa: E731
        {"package": {"ecosystem": "pip", "name": "urllib3"}, "first_patched_version": "1.26.17"}]}] \
        if k.get("cve_id") == "CVE-2023-43804" else []
    resolve(findings, [], advisory_lookup=adv, fallback_to_portal=False)
    u = next(f for f in findings if f.package == "urllib3")
    assert (u.source, u.patched_version) == ("advisory", "1.26.17")


def test_targets_group_by_package_highest_version(tmp_path):
    findings, _ = _findings(tmp_path)
    resolve(findings, [Alert.from_api(a) for a in demo.DEPENDABOT], lambda **k: [], True)
    for f in findings:
        f.selected = f.status == "resolved"
    ts = {t.package: t for t in to_targets(findings)}
    assert ts["lodash"].target_version == "4.17.21" and len(ts["lodash"].alerts) == 2
    assert list(ts)[0] == "minimist"  # critical first


def test_major_bump():
    assert is_major_bump("2.0.3", "3.0.3") and is_major_bump("0.0.8", "0.2.4")
    assert not is_major_bump("4.17.15", "4.17.21")
