"""python -m queryproof "SELECT ...", with the demo model and nothing really applied."""

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from queryproof import __main__ as terminal
from queryproof.demo import SAMPLES, DemoModel
from queryproof.model import Price

BY_INDEX, BY_REWRITE, HEALTHY = SAMPLES[0].query, SAMPLES[2].query, SAMPLES[3].query


@pytest.fixture
def run(monkeypatch, prover, capsys):
    applied = []

    def run(*arguments, answer=None):
        def ask(question):
            assert answer is not None, "asked for a decision with nothing to decide"
            return answer
        monkeypatch.setattr("sys.argv", ["queryproof", *arguments])
        monkeypatch.setattr("builtins.input", ask)
        terminal.main()
        return capsys.readouterr().out, applied

    monkeypatch.setattr(terminal, "load_model", lambda: (DemoModel(), Price("demo", 0, 0, 0)))
    monkeypatch.setattr(terminal, "load_embedder", lambda: ())
    monkeypatch.setattr(terminal, "Library", lambda: None)
    monkeypatch.setattr(terminal, "PostgresSaver", lambda connection: InMemorySaver())
    monkeypatch.setattr(terminal, "Prover", lambda: prover)
    monkeypatch.setattr(terminal, "apply_index", applied.append)
    return run


def test_yes_applies_the_index_that_was_shown(run):
    shown, applied = run(BY_INDEX, answer="y")
    assert "Index created." in shown
    assert len(applied) == 1 and applied[0] in shown


@pytest.mark.parametrize("answer", ["n", "", "yes please"])
def test_anything_but_y_applies_nothing(run, answer):
    shown, applied = run(BY_INDEX, answer=answer)
    assert "Nothing was changed" in shown and applied == []


def test_an_approved_rewrite_leaves_the_database_alone(run):
    shown, applied = run(BY_REWRITE, answer="Y")
    assert "Rewrite saved" in shown and applied == []


def test_a_healthy_query_asks_for_no_decision(run):
    shown, applied = run(HEALTHY)
    assert "Most orders are delivered" in shown and applied == []


@pytest.mark.parametrize("arguments, message", [((), "Usage"), (("DELETE FROM orders",), "Refused")])
def test_bad_input_stops_with_a_reason(run, arguments, message):
    with pytest.raises(SystemExit, match=message):
        run(*arguments)
