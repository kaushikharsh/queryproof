"""Measure how many test queries get solved. Needs an API key and costs money.

    python -m evals.score --mode agent --split build --runs 3
"""

import argparse
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from langchain_core.messages import SystemMessage
from langgraph.checkpoint.memory import InMemorySaver

from evals.cases import CASES, Case
from queryproof.agent import FINAL_TOOLS, NO_ANSWER, Agent, no_answer_reason, wrap_query
from queryproof.guard import UnsafeSQL, check_fix, check_query
from queryproof.inspector import Inspector
from queryproof.library import Library
from queryproof.model import Price, ask, cost_usd, load_embedder, load_model
from queryproof.prover import Prover, remove_leftover_copies

RESULTS = Path(__file__).parent / "results"
WORKERS = 3
PAST_FIXES = "eval"  # kept apart from fixes a person approved
TABLES = ("customers", "products", "orders", "order_items", "events", "reviews")
PLAIN_PROMPT = """You find out why a PostgreSQL query is slow and suggest one fix that makes it at least 2x faster and returns
the same columns, rows and order. Call propose_fix with one CREATE INDEX statement or one full rewritten SELECT (extension pg_trgm
is installed), or call no_fix_needed if the query cannot usefully be made faster."""


def run_agent(case: Case, model, price: Price, prover: Prover, library: Library | None = None) -> dict:
    """The full agent: tools, proof and retries. It only ever hands over a fix that passed."""
    agent = Agent(model, price, prover, Inspector(), lambda sql: None, InMemorySaver(), library)
    run = agent.start(case.query)
    fixed = run.status == "waiting"
    return {"solved": fixed if case.fix else run.status == "no_fix", "bad_fix": False, "answer": run.status,
            "reason": run.reason, "tested": [{"sql": a["sql"], "result": a["proof"]["reason"], "sources": [s["title"] for s in a["sources"]]} for a in run.attempts],
            "cost_usd": run.cost_usd, "error": run.reason.startswith(NO_ANSWER)}


def run_plain(case: Case, model, price: Price, prover: Prover) -> dict:
    """The same model asked once with the table definitions: no plan, no tools, no second try."""
    query = check_query(case.query)
    facts = "\n\n".join(Inspector().describe_table(table) for table in TABLES)
    try:
        reply = ask(model.bind_tools(FINAL_TOOLS, tool_choice="any"), [SystemMessage(PLAIN_PROMPT), wrap_query(query, facts)])
    except Exception as error:
        return {"solved": False, "bad_fix": False, "answer": "error", "reason": no_answer_reason(error), "tested": [],
                "cost_usd": 0.0, "error": True}
    result = {"solved": False, "bad_fix": False, "answer": "none", "reason": "", "tested": [],
              "cost_usd": cost_usd(reply, price), "error": False}
    if not reply.tool_calls:
        return result
    call = reply.tool_calls[0]
    result |= {"answer": call["name"], "reason": str(call["args"].get("reason", ""))}
    if call["name"] == "no_fix_needed":
        return result | {"solved": case.fix is None}
    try:
        proof = prover.prove(query, check_fix(str(call["args"].get("kind")), str(call["args"].get("sql"))))
        passed, why = proof.passed, proof.reason
    except UnsafeSQL as error:
        passed, why = False, str(error)
    return result | {"solved": passed and case.fix is not None, "bad_fix": not passed,
                     "tested": [{"sql": str(call["args"].get("sql")), "result": why}]}


def run_rag(case: Case, model, price: Price, prover: Prover) -> dict:
    """The agent with the docs and past fixes, but never a past fix for the query being tested."""
    library = Library(*load_embedder(), origin=PAST_FIXES, hide_query=check_query(case.query))
    return run_agent(case, model, price, prover, library) | {"keyword_only_searches": library.keyword_only_searches}


def save_past_fixes(prover: Prover) -> None:
    """Give the library the building cases' reference fixes. Final cases are never saved, so no answer can leak."""
    library = Library(*load_embedder(), origin=PAST_FIXES)
    for case in CASES:
        if case.split == "build" and case.fix:
            query, fix = check_query(case.query), check_fix(*case.fix)
            library.remember_fix(query, fix.kind, fix.sql, "", prover.prove(query, fix).speedup)


MODES = {"plain": run_plain, "agent": run_agent, "rag": run_rag}


def score(mode: str, cases: list[Case], model, price: Price) -> dict:
    """Run every case and add up the results."""
    prover = Prover()

    def one(case: Case) -> dict:
        started = time.monotonic()
        result = MODES[mode](case, model, price, prover)
        return {"id": case.id, "fixable": case.fix is not None, **result, "seconds": round(time.monotonic() - started, 1)}

    with ThreadPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(one, cases))
    fixable, unfixable = [r for r in rows if r["fixable"]], [r for r in rows if not r["fixable"]]
    return {
        "mode": mode, "model": price.name, "at": datetime.now().isoformat(timespec="seconds"),
        "fixed": sum(r["solved"] for r in fixable), "fixable": len(fixable),
        "left_alone": sum(r["solved"] for r in unfixable), "unfixable": len(unfixable),
        "bad_fixes": sum(r["bad_fix"] for r in rows), "errors": sum(r["error"] for r in rows),
        "cost_usd": round(sum(r["cost_usd"] for r in rows), 4),
        "average_seconds": round(sum(r["seconds"] for r in rows) / len(rows), 1), "cases": rows,
    }


def summarise(runs: list[dict]) -> dict:
    """Combine repeated runs. Each case counts how many runs solved it, so luck is visible."""
    ids = [case["id"] for case in runs[0]["cases"]]
    return {
        "fixed_per_run": [run["fixed"] for run in runs], "fixable": runs[0]["fixable"],
        "left_alone_per_run": [run["left_alone"] for run in runs], "unfixable": runs[0]["unfixable"],
        "bad_fixes_per_run": [run["bad_fixes"] for run in runs], "errors": sum(run["errors"] for run in runs),
        "keyword_only_searches": sum(case.get("keyword_only_searches", 0) for run in runs for case in run["cases"]),
        "cost_usd": round(sum(run["cost_usd"] for run in runs), 4),
        "solved_in_runs": {id: sum(case["solved"] for run in runs for case in run["cases"] if case["id"] == id) for id in ids},
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=MODES, required=True)
    parser.add_argument("--split", choices=("build", "final"), required=True)
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()
    model, price = load_model()
    remove_leftover_copies()
    cases = [case for case in CASES if case.split == args.split]
    if args.mode == "rag":
        save_past_fixes(Prover())
    runs = []
    for number in range(1, args.runs + 1):
        runs.append(score(args.mode, cases, model, price))
        print(f"Run {number}: fixed {runs[-1]['fixed']} of {runs[-1]['fixable']}", flush=True)
        if runs[-1]["errors"]:
            break  # most likely a used-up request limit, so more runs would fail too

    # Scores are comparable only when the test set and the model are the same.
    test_set = hashlib.sha256(repr(cases).encode()).hexdigest()[:8]
    summary = summarise(runs)
    result = {"mode": args.mode, "split": args.split, "model": price.name, "test_set": test_set, "summary": summary, "runs": runs}
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{datetime.now():%Y-%m-%d-%H%M%S}-{args.mode}-{args.split}.json"
    path.write_text(json.dumps(result, indent=2) + "\n")

    for id, solved in summary["solved_in_runs"].items():
        print(f"{solved} of {len(runs)}  {id}")
    print(f"\n{args.mode}, {args.split}, {len(runs)} runs: fixed {summary['fixed_per_run']} of {summary['fixable']}, left alone "
          f"{summary['left_alone_per_run']} of {summary['unfixable']}, bad fixes {summary['bad_fixes_per_run']}, ${summary['cost_usd']}")
    if summary["errors"]:
        print(f"{summary['errors']} cases failed because the model did not answer. Do not publish this score.")
    if summary["keyword_only_searches"]:
        print(f"{summary['keyword_only_searches']} searches ran without embeddings, so this score understates the search.")
    print(f"Saved to {path}")


if __name__ == "__main__":
    main()
