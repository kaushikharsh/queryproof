"""Checks the test set itself: every reference answer and trap is measured, not assumed."""

import pytest

from evals.cases import CASES
from queryproof.guard import check_fix, check_query


def test_set_has_the_agreed_shape():
    assert len({case.id for case in CASES}) == 30
    assert sum(case.split == "build" for case in CASES) == 10
    assert sum(case.fix is None for case in CASES) == 5


@pytest.mark.parametrize("case", [c for c in CASES if c.fix], ids=lambda c: c.id)
def test_reference_fix_passes(prover, case):
    proof = prover.prove(check_query(case.query), check_fix(*case.fix))
    assert proof.passed, proof.reason
    # Twice the prover's 1 ms minimum saving, so ordinary timing changes cannot flip a case.
    assert proof.before_ms > 2, "too fast to be worth fixing"
    print(f"{case.id}: {proof.before_ms:.1f} -> {proof.after_ms:.2f} ms")


@pytest.mark.parametrize("case, trap", [(c, t) for c in CASES for t in c.traps],
                         ids=[f"{c.id}-{n}" for c in CASES for n, _ in enumerate(c.traps)])
def test_trap_fails(prover, case, trap):
    proof = prover.prove(check_query(case.query), check_fix(*trap))
    assert not proof.passed, proof.reason
    assert "refused it" not in proof.reason or "IMMUTABLE" in proof.reason, proof.reason
    assert "original query" not in proof.reason, proof.reason
    print(f"{case.id}: {proof.reason[:90]}")
