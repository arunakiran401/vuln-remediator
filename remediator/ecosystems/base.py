"""Ecosystem fixer interface."""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from ..models import FixTarget


class UnsupportedManifest(Exception):
    """The deterministic fixer can't handle this manifest (AI fallback may)."""


class Fixer(ABC):
    ecosystem: str = ""

    @abstractmethod
    def apply(self, repo_root: Path, target: FixTarget) -> str:
        """Edit manifest(s)/lockfile(s) to reach target.target_version. Return a human summary."""

    @abstractmethod
    def build_command(self, project_dir: Path) -> str:
        """Command that installs, builds and tests the project."""

    @staticmethod
    def project_dir(repo_root: Path, target: FixTarget) -> Path:
        return (repo_root / target.manifest_path).parent
