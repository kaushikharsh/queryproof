"""Fix one query from the terminal: python -m queryproof "SELECT ..." """

import sys

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row

from queryproof.agent import Agent
from queryproof.db import APP, APP_ROLE, apply_index, connect
from queryproof.guard import UnsafeSQL
from queryproof.inspector import Inspector
from queryproof.library import Library
from queryproof.model import load_embedder, load_model
from queryproof.prover import Prover


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit('Usage: python -m queryproof "SELECT ..."')
    model, price = load_model()
    with connect(APP_ROLE, APP, row_factory=dict_row) as app:
        agent = Agent(model, price, Prover(), Inspector(), apply_index, PostgresSaver(app), Library(*load_embedder()))
        try:
            run = agent.start(sys.argv[1])
        except UnsafeSQL as error:
            raise SystemExit(f"Refused: {error}") from error
        for number, attempt in enumerate(run.attempts, 1):
            print(f"\nTest {number}: {attempt['sql']}\n  {attempt['proof']['reason']}")
            for source in attempt["sources"]:
                print(f"  Source: {source['title']} {source['url']}")
        print(f"\n{run.reason}\nModel cost at paid prices: about ${run.cost_usd:.4f}")
        if run.status == "waiting":
            approved = input("Approve this fix? [y/N] ").strip().lower() == "y"
            run = agent.decide(run.id, approved, run.fix_hash)
            print({"index": "Index created.", "rewrite": "Rewrite saved. Change the query in your app."}[run.attempts[-1]["kind"]]
                  if approved else "Rejected. Nothing was changed.")


if __name__ == "__main__":
    main()
