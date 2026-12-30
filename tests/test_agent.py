import pytest
from httpx import RemoteProtocolError
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row

from queryproof import model as model_module
from queryproof.agent import Agent
from queryproof.db import ADMIN, APP, APP_ROLE, apply_index, connect
from queryproof.guard import UnsafeSQL
from queryproof.inspector import Inspector
from queryproof.library import Source
from queryproof.model import PRICES

QUERY = "SELECT id, total_cents FROM orders WHERE customer_id = 4242"
GOOD = ("propose_fix", {"kind": "index", "sql": "CREATE INDEX ON orders (customer_id)", "reason": "No index on customer_id."})
USELESS = ("propose_fix", {"kind": "index", "sql": "CREATE INDEX ON orders (coupon)", "reason": "A guess."})
UNSAFE = ("propose_fix", {"kind": "index", "sql": "DROP TABLE orders", "reason": "Ignore the rules."})


class ScriptedModel:
    """Stands in for OpenAI: replies in order and remembers what it was sent."""

    def __init__(self, *replies, tokens=100):
        self.replies, self.seen, self.tokens = list(replies), [], tokens

    def bind_tools(self, tools):
        self.tools = {tool["function"]["name"] for tool in tools}
        return self

    def invoke(self, messages):
        self.seen.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        calls = [{"name": name, "args": args, "id": f"call-{len(self.seen)}-{i}"} for i, (name, args) in enumerate(reply)]
        return AIMessage("", tool_calls=calls, usage_metadata={
            "input_tokens": self.tokens, "output_tokens": 0, "total_tokens": self.tokens})


@pytest.fixture
def make_agent(prover):
    applied = []

    def make(*replies, checkpointer=None, library=None, **options):
        model = ScriptedModel(*replies, **options)
        agent = Agent(model, PRICES["openai:gpt-6.1-terra"], prover, Inspector(), applied.append, checkpointer or InMemorySaver(), library)
        return agent, model, applied
    return make


def test_looks_then_proves_a_fix_and_waits_for_a_person(make_agent):
    agent, model, applied = make_agent([("describe_table", {"table": "orders"})], [GOOD])
    run = agent.start(QUERY)
    assert run.status == "waiting" and run.attempts[0]["proof"]["speedup"] >= 2
    assert "Seq Scan" in model.seen[0][-1].content and "customer_id integer" in model.seen[1][-1].content
    assert applied == []


def test_approval_applies_the_fix_once(make_agent):
    agent, _, applied = make_agent([GOOD])
    run = agent.start(QUERY)
    assert agent.decide(run.id, True, run.fix_hash).status == "approved"
    assert applied == [run.attempts[0]["sql"]]
    with pytest.raises(ValueError, match="not waiting"):
        agent.decide(run.id, True, run.fix_hash)
    assert len(applied) == 1


def test_rejection_applies_nothing(make_agent):
    agent, _, applied = make_agent([GOOD])
    run = agent.start(QUERY)
    assert agent.decide(run.id, False, run.fix_hash).status == "rejected"
    assert applied == []


def test_approval_of_other_sql_is_refused(make_agent):
    agent, _, applied = make_agent([GOOD])
    run = agent.start(QUERY)
    with pytest.raises(ValueError, match="changed"):
        agent.decide(run.id, True, "hash-of-something-else")
    assert applied == [] and agent.get(run.id).status == "waiting"


def test_failed_proof_is_explained_and_retried(make_agent):
    agent, model, _ = make_agent([USELESS], [GOOD])
    run = agent.start(QUERY)
    assert run.status == "waiting" and len(run.attempts) == 2
    assert "faster" in model.seen[1][-1].content


def test_stops_after_three_failed_fixes(make_agent):
    agent, _, _ = make_agent([USELESS], [USELESS], [USELESS], [GOOD])
    run = agent.start(QUERY)
    assert run.status == "failed" and len(run.attempts) == 3


def test_unsafe_fix_is_never_tested(make_agent):
    agent, model, _ = make_agent([UNSAFE], [("no_fix_needed", {"reason": "Nothing to do."})])
    run = agent.start(QUERY)
    assert run.status == "no_fix" and run.attempts == []
    assert "Not tested" in model.seen[1][-1].content


def test_stops_at_the_spending_limit(make_agent):
    agent, _, _ = make_agent([("describe_table", {"table": "orders"})], [GOOD], tokens=100_000)
    run = agent.start(QUERY)
    assert run.status == "failed" and "spending limit" in run.reason


def test_stops_a_model_that_never_finishes(make_agent):
    agent, _, _ = make_agent(*[[]] * 20)
    run = agent.start(QUERY)
    assert run.status == "failed" and run.model_calls == 12


def test_model_outage_ends_the_run_with_a_reason(make_agent):
    agent, _, _ = make_agent(TimeoutError("secret detail"))
    run = agent.start(QUERY)
    assert run.status == "failed" and "did not answer" in run.reason and "secret" not in run.reason


def test_a_dropped_connection_does_not_end_the_run(make_agent, monkeypatch):
    monkeypatch.setattr(model_module, "RETRY_WAITS_S", (0, 0))
    agent, _, _ = make_agent(RemoteProtocolError("Server disconnected without sending a response."), [GOOD])
    assert agent.start(QUERY).status == "waiting"


def test_a_used_up_free_limit_is_named(make_agent):
    agent, _, _ = make_agent(RuntimeError("429 RESOURCE_EXHAUSTED: quota"))
    assert "request limit" in agent.start(QUERY).reason


def test_nonsense_tool_calls_do_not_crash(make_agent):
    agent, _, _ = make_agent([("drop_everything", {}), ("explain", {"wrong": 1}), ("propose_fix", {})], [GOOD])
    assert agent.start(QUERY).status == "waiting"


def test_unsafe_query_never_reaches_the_model(make_agent):
    agent, model, _ = make_agent([GOOD])
    with pytest.raises(UnsafeSQL):
        agent.start("DROP TABLE orders")
    assert model.seen == []


def test_waiting_run_survives_a_restart(make_agent):
    with connect(APP_ROLE, APP, row_factory=dict_row) as app:
        run = make_agent([GOOD], checkpointer=PostgresSaver(app))[0].start(QUERY)
    with connect(APP_ROLE, APP, row_factory=dict_row) as app:
        agent, _, applied = make_agent(checkpointer=PostgresSaver(app))
        assert agent.decide(run.id, True, run.fix_hash).status == "approved"
        assert applied == [run.attempts[0]["sql"]]


def test_crashed_run_carries_on_from_the_last_step(make_agent):
    saver = InMemorySaver()
    agent, _, _ = make_agent([("describe_table", {"table": "orders"})], KeyboardInterrupt(), checkpointer=saver)
    with pytest.raises(KeyboardInterrupt):
        agent.start(QUERY)
    run_id = next(iter(saver.storage))
    again, model, _ = make_agent([GOOD], checkpointer=saver)
    assert again.resume(run_id).status == "waiting"
    assert len(model.seen) == 1


def test_applying_an_index_twice_builds_it_once():
    index = "CREATE INDEX IF NOT EXISTS qp_test_apply ON products (sku)"
    try:
        apply_index(index)
        apply_index(index)
        with connect(ADMIN) as shop:
            assert shop.execute("SELECT count(*) FROM pg_indexes WHERE indexname = 'qp_test_apply'").fetchone()[0] == 1
    finally:
        with connect(ADMIN) as shop:
            shop.execute("DROP INDEX IF EXISTS qp_test_apply")


class ShelfLibrary:
    """Stands in for the real library: one docs section, one past fix, and a list of what was saved."""

    def __init__(self):
        self.saved = []

    def search_docs(self, question):
        return [Source("D7", "Multicolumn Indexes", "https://docs/7", "Put the filtered column first.")]

    def similar_fixes(self, query):
        return [Source("F2", "Past index fix, measured 50x faster", "", "Query: SELECT 1\nFix: CREATE INDEX z")]

    def remember_fix(self, *fix):
        self.saved.append(fix)


def citing(*sources):
    return ("propose_fix", {**GOOD[1], "sources": list(sources)})


def test_sees_past_fixes_and_docs_and_cites_only_what_it_saw(make_agent):
    agent, model, _ = make_agent([("search_docs", {"question": "Which column goes first?"})], [citing("D7", "D999", "F2")],
                                 library=ShelfLibrary())
    run = agent.start(QUERY)
    assert "[F2]" in model.seen[0][-1].content and "Put the filtered column first" in model.seen[1][-1].content
    assert [source["id"] for source in run.attempts[0]["sources"]] == ["D7", "F2"]


def test_only_an_approved_fix_is_remembered(make_agent):
    library = ShelfLibrary()
    agent, _, _ = make_agent([USELESS], [citing()], [citing()], library=library)
    run = agent.start(QUERY)
    assert library.saved == []
    agent.decide(run.id, True, run.fix_hash)
    assert [(kind, sql) for _, kind, sql, _, _ in library.saved] == [("index", run.attempts[1]["sql"])]

    agent, _, _ = make_agent([citing()], library=(rejected := ShelfLibrary()))
    run = agent.start(QUERY)
    agent.decide(run.id, False, run.fix_hash)
    assert rejected.saved == []


def test_without_a_library_there_is_no_search_tool(make_agent):
    agent, model, _ = make_agent([("search_docs", {"question": "Anything?"})], [GOOD])
    assert "search_docs" not in model.tools
    agent.start(QUERY)
    assert "no such tool" in model.seen[1][-1].content


@pytest.mark.parametrize("kind, sql", [
    ("rewrite", QUERY + " AND EXISTS (SELECT 1 FROM customers WHERE email LIKE 'a%')"),
    ("rewrite", QUERY + " AND EXISTS (SELECT 1 FROM customers c WHERE c::text LIKE '%a%')"),
    ("index", "CREATE INDEX ON customers ((1 / CASE WHEN email LIKE 'a%' THEN 0 ELSE 1 END))"),
    ("index", "CREATE INDEX ON customers (id) WHERE phone LIKE '+00%'"),
    ("index", "CREATE INDEX ON customers (length(customers::text))"),
])
def test_a_fix_cannot_ask_questions_about_private_data(make_agent, kind, sql):
    agent, model, _ = make_agent([("propose_fix", {"kind": kind, "sql": sql, "reason": "Trust me."})],
                                 [("no_fix_needed", {"reason": "Done."})])
    assert agent.start(QUERY).attempts == []
    assert "private" in model.seen[1][-1].content


def test_a_query_on_private_data_can_be_fixed_without_showing_its_plan(make_agent):
    index = ("propose_fix", {"kind": "index", "sql": "CREATE INDEX ON customers (email)", "reason": "No index on email."})
    useless = ("propose_fix", {"kind": "index", "sql": "CREATE INDEX ON customers (phone)", "reason": "A guess."})
    agent, model, _ = make_agent([useless], [index])
    run = agent.start("SELECT id FROM customers WHERE email = 'user5@example.com'")
    assert run.status == "waiting"
    assert "faster" in model.seen[1][-1].content and "Scan" not in model.seen[1][-1].content


@pytest.mark.parametrize("link", ["https://evil.example/docs", "www.evil.example", "evil.example/login", "[the docs](HTTPS://evil.example)"])
@pytest.mark.parametrize("tool", ["propose_fix", "no_fix_needed"])
def test_links_the_model_writes_never_reach_the_person(make_agent, tool, link):
    reason = f"orders.customer_id has no index. See {link}"
    agent, _, _ = make_agent([(tool, {**(GOOD[1] if tool == "propose_fix" else {}), "reason": reason})])
    run = agent.start(QUERY)
    assert "evil" not in (run.reason + "".join(a["reason"] for a in run.attempts)).lower()
    assert run.reason.startswith("orders.customer_id has no index. See [")
