"""Maven fixer (pom.xml), text-based so formatting and comments survive.

Direct dep with literal version -> bump <version>.
Direct dep with ${property}     -> bump the property.
Managed / transitive            -> pin in <dependencyManagement>.
"""
from __future__ import annotations

import re
from pathlib import Path

from ..models import FixTarget
from .base import Fixer, UnsupportedManifest

DEP_BLOCK = re.compile(r"<dependency>(?P<body>.*?)</dependency>", re.S)


def _tag(body: str, tag: str):
    return re.search(rf"<{tag}>\s*([^<]+?)\s*</{tag}>", body)


class MavenFixer(Fixer):
    ecosystem = "maven"

    def apply(self, repo_root: Path, target: FixTarget) -> str:
        pom = repo_root / target.manifest_path
        if pom.name != "pom.xml" or not pom.exists():
            raise UnsupportedManifest(f"{target.manifest_path} is not a pom.xml (gradle -> AI fallback)")
        if ":" not in target.package:
            raise UnsupportedManifest(f"unexpected maven coordinate {target.package}")
        group, artifact = target.package.split(":", 1)
        xml, ver = pom.read_text(), target.target_version
        changes: list[str] = []

        def repl(m: re.Match) -> str:
            body = m.group("body")
            g, a = _tag(body, "groupId"), _tag(body, "artifactId")
            if not (g and a and g.group(1) == group and a.group(1) == artifact):
                return m.group(0)
            v = _tag(body, "version")
            if not v:
                return m.group(0)  # managed elsewhere
            val = v.group(1)
            prop = re.fullmatch(r"\$\{([^}]+)\}", val)
            if prop:
                changes.append(f"property:{prop.group(1)}")
                return m.group(0)
            changes.append(f"{target.package} {val} -> {ver}")
            new_body = body[:v.start(1)] + ver + body[v.end(1):]
            return f"<dependency>{new_body}</dependency>"

        xml = DEP_BLOCK.sub(repl, xml)

        for c in [c for c in changes if c.startswith("property:")]:
            name = c.split(":", 1)[1]
            pat = re.compile(rf"(<{re.escape(name)}>)\s*([^<]+?)\s*(</{re.escape(name)}>)")
            pm = pat.search(xml)
            if not pm:
                raise UnsupportedManifest(f"property {name} not defined in this pom (parent?)")
            xml = xml[:pm.start()] + f"{pm.group(1)}{ver}{pm.group(3)}" + xml[pm.end():]
            changes[changes.index(c)] = f"${{{name}}} {pm.group(2)} -> {ver}"

        if not changes:
            entry = (f"      <dependency>\n        <groupId>{group}</groupId>\n"
                     f"        <artifactId>{artifact}</artifactId>\n        <version>{ver}</version>\n"
                     f"        <!-- vuln-remediation: {', '.join(a.ghsa_id for a in target.alerts)} -->\n"
                     f"      </dependency>\n")
            dm = re.search(r"<dependencyManagement>\s*<dependencies>", xml)
            if dm:
                xml = xml[:dm.end()] + "\n" + entry.rstrip("\n") + xml[dm.end():]
            else:
                block = f"  <dependencyManagement>\n    <dependencies>\n{entry}    </dependencies>\n  </dependencyManagement>\n"
                anchor = re.search(r"\n(\s*)<dependencies>", xml)
                if anchor:
                    xml = xml[:anchor.start() + 1] + block + xml[anchor.start() + 1:]
                else:
                    xml = xml.replace("</project>", block + "</project>")
            changes.append(f"dependencyManagement pin {target.package}:{ver}")

        pom.write_text(xml)
        return "; ".join(changes)

    def build_command(self, project_dir: Path) -> str:
        mvn = "./mvnw" if (project_dir / "mvnw").exists() else "mvn"
        return f"{mvn} -B -ntp verify"
