import json

import pytest

from experiments.session_profile import summarize


def read(call, start, end, changed=0):
    text = "".join(f"{n}: {'changed' if n == changed else 'sensitive text ' * 4}\n"
                   for n in range(start, end))
    return {"type": "assistant", "content": [{
        "type": "tool", "name": "read", "id": call,
        "state": {"status": "completed", "input": {"path": "private.py", "offset": start},
                  "content": [{"type": "text", "text": text}]},
    }]}


def export(root, *messages):
    return {"info": {"id": "private-session", "location": {"directory": str(root)}},
            "messages": messages}


def test_overlap_excludes_exact_repeats_changed_lines_and_compaction(tmp_path):
    data = export(tmp_path, read("a", 1, 41), read("b", 1, 41),
                  read("c", 5, 26, changed=15), {"type": "compaction"}, read("d", 5, 26, changed=15))
    result = summarize(data, "private-session", tmp_path, len)
    row = result["sources"]["read"]
    assert row["repeat_calls"] == row["overlap_calls"] == 1
    assert row["candidate_spans"] == 2
    assert 0 < row["candidate_after_markers"] < row["overlap_output"] < row["repeat_output"]
    assert "sensitive" not in json.dumps(result) and "private" not in json.dumps(result)


def test_spans_cannot_merge_different_origins(tmp_path):
    data = export(tmp_path, read("a", 1, 6), read("b", 6, 11), read("c", 1, 11))
    assert not summarize(data, "private-session", tmp_path, len)["sources"]["read"]["overlap_calls"]


def test_reject_other_session_or_worktree(tmp_path):
    data = export(tmp_path, read("a", 1, 10))
    with pytest.raises(ValueError):
        summarize(data, "different", tmp_path, len)
    with pytest.raises(ValueError):
        summarize(data, "private-session", tmp_path.parent, len)
    data["messages"] += ({"type": "location-switched"},)
    with pytest.raises(ValueError):
        summarize(data, "private-session", tmp_path, len)
