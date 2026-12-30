"""Checks the scoring arithmetic with models that always give the same answer."""

import json

from langchain_core.messages import AIMessage

from evals import score as score_module
from evals.cases import CASES
from evals.score import score, summarise
from queryproof.model import PRICES


class FixedModel:
    def __init__(self, name, args):
        self.call = {"name": name, "args": args, "id": "1"}

    def bind_tools(self, tools, **options):
        return self

    def invoke(self, messages):
        return AIMessage("", tool_calls=[self.call], usage_metadata={"input_tokens": 1000, "output_tokens": 0, "total_tokens": 1000})


# Two that can be fixed, the first by the index below, and one that needs nothing.
THREE = [c for c in CASES if c.id in ("customer-as-decimal", "null-safe-match", "bad-reviews-of-product")]
CUSTOMER_INDEX = {"kind": "index", "sql": "CREATE INDEX ON orders ((customer_id::numeric))", "reason": "Guess."}


def test_doing_nothing_only_scores_on_queries_that_need_nothing():
    result = score("plain", THREE, FixedModel("no_fix_needed", {"reason": "Fine."}), PRICES["openai:gpt-6.1-terra"])
    assert (result["fixed"], result["fixable"], result["left_alone"], result["unfixable"], result["bad_fixes"]) == (0, 2, 1, 1, 0)
    assert result["cost_usd"] == 0.0037


def test_one_guess_for_everything_is_mostly_bad_fixes():
    result = score("plain", THREE, FixedModel("propose_fix", CUSTOMER_INDEX), PRICES["openai:gpt-6.1-terra"])
    assert (result["fixed"], result["left_alone"], result["bad_fixes"]) == (1, 0, 2)


def test_agent_never_hands_over_a_bad_fix():
    result = score("agent", THREE, FixedModel("propose_fix", CUSTOMER_INDEX), PRICES["openai:gpt-6.1-terra"])
    assert (result["fixed"], result["left_alone"], result["bad_fixes"]) == (1, 0, 0)
    assert max(len(case["tested"]) for case in result["cases"]) == 3


def test_repeated_runs_show_which_cases_were_luck():
    def run(fixed, solved):
        return {"fixed": fixed, "fixable": 2, "left_alone": 0, "unfixable": 0, "bad_fixes": 2 - fixed, "errors": 0, "cost_usd": 0.01,
                "cases": [{"id": "a", "solved": True}, {"id": "b", "solved": solved}]}

    summary = summarise([run(2, True), run(1, False), run(1, False)])
    assert summary["fixed_per_run"] == [2, 1, 1] and summary["solved_in_runs"] == {"a": 3, "b": 1}
    assert summary["cost_usd"] == 0.03


class SilentModel(FixedModel):
    def invoke(self, messages):
        raise TimeoutError("private detail")


def test_a_model_that_does_not_answer_is_an_error_not_a_wrong_answer():
    result = score("plain", THREE, SilentModel("", {}), PRICES["openai:gpt-6.1-terra"])
    assert (result["errors"], result["fixed"], result["bad_fixes"]) == (3, 0, 0)
    assert "private detail" not in json.dumps(result)


def test_an_incomplete_score_stops_early_and_says_not_to_publish(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr("sys.argv", ["score", "--mode", "plain", "--split", "build", "--runs", "3"])
    monkeypatch.setattr(score_module, "load_model", lambda: (SilentModel("", {}), PRICES["openai:gpt-6.1-terra"]))
    monkeypatch.setattr(score_module, "RESULTS", tmp_path)
    score_module.main()
    assert "Do not publish this score" in capsys.readouterr().out
    [saved] = tmp_path.iterdir()
    assert len(json.loads(saved.read_text())["runs"]) == 1
