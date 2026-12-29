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
    with pytest.raises(ValueError):
        summarize(rows[:-1])
    with pytest.raises(ValueError):
        summarize(rows + rows)


def test_no_success_or_zero_baseline_is_not_a_percentage():
    result = summarize([sample("a", "baseline", 0, False), sample("a", "talloc", 10, False)])
    assert result["tokens_saved"] == -10
    assert "net_percent" not in result
    assert "per_success_net_percent" not in result
