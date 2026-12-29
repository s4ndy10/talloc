import pytest

from experiments.benchmark import summarize


def sample(task, arm, tokens, passed):
    return dict(task=task, seed=42, arm=arm, input=tokens, output=0, tokens=tokens,
                peak_input=tokens, hint_tokens=5 if arm == "talloc" else 0, passed=passed)


def test_fewer_tokens_can_still_cost_more_per_success():
    rows = [sample("a", "baseline", 100, True), sample("a", "talloc", 70, True),
            sample("b", "baseline", 100, True), sample("b", "talloc", 80, False)]
    result = summarize(rows)
    assert result["net_percent"] == 25
    assert result["per_success_net_percent"] == -50
    assert result["regressions"] == 1
    assert not result["savings_gate"]
    assert result["shared_tokens_saved"] == 30
    with pytest.raises(ValueError):
        summarize(rows[:-1])
    with pytest.raises(ValueError):
        summarize(rows + rows)


def test_no_success_or_zero_baseline_is_not_a_percentage():
    result = summarize([sample("a", "baseline", 0, False), sample("a", "talloc", 10, False)])
    assert result["tokens_saved"] == -10
    assert "net_percent" not in result
    assert "per_success_net_percent" not in result


def test_recovery_cannot_hide_a_regression_or_flat_usage():
    rows = [sample("a", "baseline", 100, True), sample("a", "talloc", 80, False),
            sample("b", "baseline", 100, False), sample("b", "talloc", 80, True)]
    assert not summarize(rows)["savings_gate"]
    rows[1]["passed"] = True
    assert summarize(rows)["savings_gate"]
    rows[1].update(tokens=120, input=120)
    assert not summarize(rows)["savings_gate"]


def test_material_gate_requires_both_scale_and_relative_effect():
    rows = [sample("a", "baseline", 10000, True), sample("a", "talloc", 9000, True)]
    assert summarize(rows)["material_gate"]
    rows[0].update(tokens=20000, input=20000)
    rows[1].update(tokens=19000, input=19000)
    assert not summarize(rows)["material_gate"]
    rows[0].update(tokens=2000, input=2000)
    rows[1].update(tokens=1500, input=1500)
    assert not summarize(rows + [dict(row, seed=43) for row in rows])["material_gate"]
