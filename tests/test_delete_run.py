"""Deleting a run removes its folder, and it stays gone after a restart."""
import pytest

from remediator.config import Config
from remediator.pipeline import Engine


def _engine(tmp_path):
    cfg = Config.load(tmp_path / "missing.yaml")
    cfg["workdir"] = str(tmp_path / "work")
    return Engine(cfg, github=None, portal_factory=None)


def test_delete_removes_folder_and_survives_restart(tmp_path):
    eng = _engine(tmp_path)
    r = eng.create_run("acme/demo", "", {})
    folder = eng.runs_dir / r.id
    (folder / "repo" / ".git").mkdir(parents=True)
    (folder / "wt" / "i1").mkdir(parents=True)
    (folder / "export.xlsx").write_bytes(b"x")
    eng.baselines[f"{r.id}:.:mvn verify"] = True
    other = eng.create_run("acme/other", "", {})

    eng.delete(r.id)

    assert not folder.exists()
    assert r.id not in eng.runs and not any(k.startswith(r.id) for k in eng.baselines)
    eng.emit(r, "late event from a background thread")  # must not recreate the folder
    assert not folder.exists()
    assert set(_engine(tmp_path).runs) == {other.id}  # a restart doesn't bring it back


def test_delete_refused_while_working(tmp_path):
    eng = _engine(tmp_path)
    r = eng.create_run("acme/demo", "", {})
    r.status = "working"
    with pytest.raises(RuntimeError):
        eng.delete(r.id)
    assert (eng.runs_dir / r.id / "run.json").exists() and r.id in eng.runs


def test_delete_unknown_run(tmp_path):
    with pytest.raises(KeyError):
        _engine(tmp_path).delete("nope")
