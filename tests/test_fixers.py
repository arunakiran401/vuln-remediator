"""Unit tests for manifest editing (no network)."""
import json
from pathlib import Path

from remediator.resolver import to_targets  # noqa: F401
from remediator.ecosystems.maven import MavenFixer
from remediator.ecosystems.pip import PipFixer, _bump_spec
from remediator.models import Alert, FixTarget

FIX = Path(__file__).parent / "fixtures" / "alerts.json"


def alert(eco, pkg, manifest, ver, sev="high", n=1):
    return Alert(n, eco, pkg, manifest, sev, f"GHSA-{n}", None, "s", "< x", ver)


def target(eco, pkg, manifest, ver):
    return FixTarget(eco, pkg, manifest, ver, [alert(eco, pkg, manifest, ver)])


# ---------- pip ----------
def test_pip_spec_bumps():
    assert _bump_spec("==1.0", "1.2") == "==1.2"
    assert _bump_spec(">=1.0,<2", "1.2") == ">=1.2"
    assert _bump_spec("", "1.2") == ">=1.2"
    assert _bump_spec("!=1.1,>=1.0", "1.2") == ">=1.2,!=1.1"


def test_pip_preserves_extras_markers_comments(tmp_path):
    (tmp_path / "requirements.txt").write_text(
        "# top\nRequests[socks]==2.25.0 ; python_version>'3.6'  # http\nflask\n")
    PipFixer().apply(tmp_path, target("pip", "requests", "requirements.txt", "2.31.0"))
    out = (tmp_path / "requirements.txt").read_text()
    assert "Requests[socks]==2.31.0 ; python_version>'3.6'  # http" in out
    assert out.startswith("# top\n") and "flask\n" in out


def test_pip_transitive_appends(tmp_path):
    (tmp_path / "requirements.txt").write_text("flask==2.0.3")
    PipFixer().apply(tmp_path, target("pip", "urllib3", "requirements.txt", "1.26.18"))
    assert (tmp_path / "requirements.txt").read_text().splitlines()[-1].startswith("urllib3>=1.26.18")


# ---------- maven ----------
POM = """<project>
  <properties>
    <jackson.version>2.13.0</jackson.version>
  </properties>
  <dependencies>
    <dependency>
      <groupId>org.apache.logging.log4j</groupId>
      <artifactId>log4j-core</artifactId>
      <version>2.14.1</version>
    </dependency>
    <dependency>
      <groupId>com.fasterxml.jackson.core</groupId>
      <artifactId>jackson-databind</artifactId>
      <version>${jackson.version}</version>
    </dependency>
  </dependencies>
</project>
"""


def test_maven_literal_version(tmp_path):
    (tmp_path / "pom.xml").write_text(POM)
    MavenFixer().apply(tmp_path, target("maven", "org.apache.logging.log4j:log4j-core", "pom.xml", "2.17.1"))
    out = (tmp_path / "pom.xml").read_text()
    assert "<version>2.17.1</version>" in out and "2.14.1" not in out


def test_maven_property_version(tmp_path):
    (tmp_path / "pom.xml").write_text(POM)
    MavenFixer().apply(tmp_path, target("maven", "com.fasterxml.jackson.core:jackson-databind", "pom.xml", "2.13.4.2"))
    out = (tmp_path / "pom.xml").read_text()
    assert "<jackson.version>2.13.4.2</jackson.version>" in out
    assert "${jackson.version}" in out


def test_maven_transitive_goes_to_dependency_management(tmp_path):
    (tmp_path / "pom.xml").write_text(POM)
    MavenFixer().apply(tmp_path, target("maven", "org.yaml:snakeyaml", "pom.xml", "2.0"))
    out = (tmp_path / "pom.xml").read_text()
    dm = out.index("<dependencyManagement>")
    assert dm < out.index("<artifactId>snakeyaml</artifactId>") < out.index("</dependencyManagement>")
    assert out.index("</dependencyManagement>") < out.index("<artifactId>log4j-core</artifactId>")
