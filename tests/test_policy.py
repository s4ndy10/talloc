import pytest

from talloc import memory, storage


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    storage.register(tmp_path)
    (tmp_path / "README.md").write_text("The worker queue limit is 50.\n")
    (tmp_path / "DESIGN.md").write_text("The worker queue limit is 20.\n")
    (tmp_path / "worker_queue.py").touch()
    memory.index(tmp_path, ["README.md", "DESIGN.md"], paths={"worker_queue.py"})
    return tmp_path


@pytest.mark.parametrize("request_text", [
    "Set the worker queue limit to 30.",
    "Change the worker queue mode to 'strict'.",
    "Switch worker queue processing to off.",
    "Override worker queue limit=100",
    "Read config.yaml for the worker queue limit.",
    "Use docs/README.md for the worker queue limit.",
    "What is the worker queue limit?",
])
def test_suppress_overrides_other_sources_and_tied_advice(root, request_text):
    assert not memory.retrieve(root, request_text)


def test_explicit_evidence_resolves_ties(root):
    assert "50" in memory.retrieve(root, "Set worker queue limit according to README.md.")
    assert "20" in memory.retrieve(root, "Use ./DESIGN.md for the worker queue limit")
    assert "20" in memory.retrieve(root, "Why did 3 worker queue jobs fail? Check DESIGN.md.")


def test_weak_match_does_not_inject_a_paragraph(root):
    (root / "README.md").write_text("Worker queue limits apply. " + "More details " * 25)
    memory.index(root, ["README.md"])
    assert not memory.retrieve(root, "worker queue")
