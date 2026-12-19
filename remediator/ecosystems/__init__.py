from .base import Fixer, UnsupportedManifest
from .maven import MavenFixer
from .npm import NpmFixer
from .pip import PipFixer

FIXERS: dict[str, Fixer] = {f.ecosystem: f for f in (NpmFixer(), PipFixer(), MavenFixer())}

__all__ = ["FIXERS", "Fixer", "UnsupportedManifest"]
