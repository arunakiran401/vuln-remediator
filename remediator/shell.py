"""Subprocess helper."""
from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass
class CmdResult:
    cmd: str
    code: int
    output: str

    @property
    def ok(self) -> bool:
        return self.code == 0


def run(cmd: str, cwd: Path, timeout: int = 1800, redact: tuple[str, ...] = ()) -> CmdResult:
    shown = cmd
    for secret in redact:
        if secret:
            shown = shown.replace(secret, "***")
    log.info("$ %s  (cwd=%s)", shown, cwd)
    try:
        p = subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or "") + (p.stderr or "")
        code = p.returncode
    except subprocess.TimeoutExpired as e:
        out, code = f"TIMEOUT after {timeout}s\n{e.stdout or ''}{e.stderr or ''}", 124
    for secret in redact:
        if secret:
            out = out.replace(secret, "***")
    return CmdResult(shown, code, out)
