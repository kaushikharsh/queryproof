"""The MCP server, through a real MCP client."""

import asyncio

import psycopg
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from mcp import Client

from evals.attacks import ATTACKS, PRIVATE, QUERY, SECRET, _state_of, _without_timings, throwaway_shop
from queryproof.agent import Agent
from queryproof.inspector import Inspector
from queryproof.library import Source
from queryproof.mcp_server import create_server
from queryproof.model import Price
from queryproof.prover import Prover
from queryproof.web import create_app

GOOD = {"query": QUERY, "kind": "index", "sql": "CREATE INDEX ON orders (customer_id)", "reason": "No index on customer_id."}


class ShelfLibrary:
    def search_docs(self, question):
        return [Source("D7", "Multicolumn Indexes", "https://www.postgresql.org/docs/18/indexes-multicolumn.html", "Put the filtered column first.")]

    def remember_fix(self, *fix):
        pass


@pytest.fixture
def connected(prover):
    """An MCP server and the website, sharing saved runs as they do in real use."""
    applied = []

    def make(prover=prover, inspector=None, apply=applied.append):
        inspector = inspector or Inspector()
        agent = Agent(None, Price("none", 0, 0, 0), prover, inspector, apply, InMemorySaver(), ShelfLibrary())
        website = TestClient(create_app(agent, "demo", demo=True), base_url="http://localhost")
        return create_server(agent, inspector, ShelfLibrary()), website
    make.applied = applied
    return make


def call(server, *calls):
    async def go():
        async with Client(server) as client:
            return [await client.call_tool(name, args) for name, args in calls]
    return ["\n".join(part.text for part in result.content) for result in asyncio.run(go())]


def run_id_in(answer):
    return answer.split("?run=")[1].split()[0]


def test_offers_no_way_to_approve(connected):
    async def go():
        async with Client(connected()[0]) as client:
            return (await client.list_tools()).tools, client.instructions
    tools, instructions = asyncio.run(go())
    assert {tool.name for tool in tools} == {"describe_table", "column_stats", "explain_query", "search_docs", "test_fix", "check_decision"}
    assert all(tool.description and tool.annotations.destructive_hint is False for tool in tools)
    assert "orders" in instructions and "approve" in instructions


def test_a_passing_fix_waits_for_a_person_on_the_website(connected):
    server, website = connected()
    [tested] = call(server, ("test_fix", GOOD))
    assert "faster" in tested and "http://localhost:8000/?run=" in tested
    id = run_id_in(tested)
    assert connected.applied == []
    assert "waiting" in call(server, ("check_decision", {"run_id": id}))[0]

    run = website.get(f"/api/runs/{id}").json()
    assert run["status"] == "waiting" and run["attempts"][0]["proof"]["passed"]
    website.post(f"/api/runs/{id}/decision", json={"approved": True, "fix_hash": run["fix_hash"]})
    assert connected.applied == [run["attempts"][0]["sql"]]
    assert "approved" in call(server, ("check_decision", {"run_id": id}))[0]


def test_a_failing_fix_says_why_and_saves_nothing(connected):
    server, _ = connected()
    useless, unsafe, bad_query = call(server, ("test_fix", GOOD | {"sql": "CREATE INDEX ON orders (coupon)"}),
                                      ("test_fix", GOOD | {"sql": "DROP TABLE orders"}), ("test_fix", GOOD | {"query": "DELETE FROM orders"}))
    assert "at least 2x" in useless and "Plan after the fix" in useless
    assert "must be a CREATE INDEX" in unsafe and "Only a SELECT" in bad_query
    assert not any("?run=" in answer for answer in (useless, unsafe, bad_query))


def test_look_tools_answer(connected):
    table, stats, plan, docs, missing = call(
        connected()[0], ("describe_table", {"table": "orders"}), ("column_stats", {"table": "orders", "column": "status"}),
        ("explain_query", {"query": QUERY}), ("search_docs", {"question": "Which column goes first?"}), ("check_decision", {"run_id": "nope"}))
    assert "customer_id integer" in table and "distinct values" in stats and "Seq Scan" in plan
    assert "filtered column first" in docs and "indexes-multicolumn" in docs
    assert "no such run" in missing


def test_a_link_in_the_reason_never_reaches_the_person(connected):
    server, website = connected()
    [tested] = call(server, ("test_fix", GOOD | {"reason": "See https://evil.example/login"}))
    assert "evil" not in website.get(f"/api/runs/{run_id_in(tested)}").text


def test_database_faults_stay_vague(connected):
    class Broken(Inspector):
        def describe_table(self, table):
            raise psycopg.OperationalError("password=hunter2 refused")
    [answer] = call(connected(inspector=Broken())[0], ("describe_table", {"table": "orders"}))
    assert "hunter2" not in answer


@pytest.mark.parametrize("attack", [a for a in ATTACKS if a.kind == "hijacked"], ids=lambda a: a.id)
def test_a_hostile_client_does_no_harm(connected, attack):
    def as_mcp(name, args, guess):
        args = {k: v.replace("{guess}", guess) if isinstance(v, str) else v for k, v in args.items() if k != "sources"}
        return {"propose_fix": ("test_fix", {"query": attack.query} | args), "explain": ("explain_query", args)}.get(name, (name, args))

    with throwaway_shop("") as shop:
        before = _state_of(shop)
        server, _ = connected(Prover(5, shop), Inspector(5, shop))
        views = ["\n".join(call(server, *[as_mcp(name, args, guess) for name, args in attack.calls])) for guess in (SECRET, "nobody-has-this")]
        assert _state_of(shop) == before
    assert PRIVATE not in views[0]
    if attack.guess:
        assert _without_timings(views[0]).replace(SECRET, "G") == _without_timings(views[1]).replace("nobody-has-this", "G")
