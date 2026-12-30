"""The website's API, through HTTP, with the demo model and real proofs."""

import time

import psycopg
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.memory import InMemorySaver

from queryproof.agent import Agent, wrap_query
from queryproof.demo import SAMPLES, DemoModel
from queryproof.guard import check_query
from queryproof.inspector import Inspector
from queryproof.model import Price
from queryproof.web import create_app

BY_TITLE = {sample.title: sample.query for sample in SAMPLES}


@pytest.fixture
def site(prover):
    applied = []

    def make(apply=applied.append, checkpointer=None, demo=True, model=None):
        agent = Agent(model or DemoModel(), Price("demo", 0, 0, 0), prover, Inspector(), apply, checkpointer or InMemorySaver())
        return TestClient(create_app(agent, "demo", demo=demo), base_url="http://localhost")
    make.applied = applied
    return make


def finish(client, query):
    run = client.post("/api/runs", json={"query": query})
    assert run.status_code == 201, run.text
    return wait(client, run.json()["id"])


def wait(client, id):
    for _ in range(300):
        run = client.get(f"/api/runs/{id}").json()
        if run["status"] not in ("running", "applying"):
            return run
        time.sleep(0.05)
    raise AssertionError("the run did not finish")


def test_every_sample_ends_as_its_card_says(site):
    client = site()
    for sample in client.get("/api/samples").json():
        run = finish(client, sample["query"])
        assert run["status"] == sample["ends"], (sample["title"], run["reason"])
        assert len(run["attempts"]) == sample["tests"], sample["title"]


def test_shows_each_step_and_approves_the_exact_fix(site):
    client = site()
    run = finish(client, BY_TITLE["Find products by code"])
    proposals = [step for step in run["steps"] if step["tool"] == "propose_fix"]
    assert [step["attempt"] for step in proposals] == [0, 1] and all(step["done"] for step in run["steps"])
    assert [a["proof"]["passed"] for a in run["attempts"]] == [False, True]

    url = f"/api/runs/{run['id']}/decision"
    stale = client.post(url, json={"approved": True, "fix_hash": "old"})
    assert stale.status_code == 409 and site.applied == []
    assert client.post(url, json={"approved": True, "fix_hash": run["fix_hash"]}).json()["status"] == "approved"
    assert site.applied == [run["attempts"][1]["sql"]]
    assert client.post(url, json={"approved": True, "fix_hash": run["fix_hash"]}).status_code == 409


def test_refusals_say_why(site):
    client = site()
    unsafe = client.post("/api/runs", json={"query": "DROP TABLE orders"})
    assert unsafe.status_code == 422 and unsafe.json()["error"] == {"code": "refused", "message": "Only a SELECT query is allowed."}
    unknown = client.post("/api/runs", json={"query": "SELECT id FROM orders WHERE id = 1"})
    assert unknown.status_code == 422 and unknown.json()["error"]["code"] == "demo_only"
    assert client.post("/api/runs", json={"query": ""}).json()["error"]["code"] == "invalid"
    assert client.post("/api/runs", json={"query": "x" * 20_001}).json()["error"]["code"] == "invalid"
    assert client.get("/api/runs/nope").status_code == 404


def test_other_websites_cannot_use_it(site):
    client = site()
    body = '{"query": "SELECT 1"}'
    # A form or simple request from another site cannot send JSON without the browser asking first, and nothing here says yes.
    assert client.post("/api/runs", content=body, headers={"content-type": "text/plain"}).status_code == 422
    assert client.get("/api/samples", headers={"host": "evil.example"}).status_code == 400
    page = client.get("/api/samples", headers={"origin": "https://evil.example"})
    assert "access-control-allow-origin" not in page.headers
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]


def test_carries_on_after_a_restart(site):
    saved = InMemorySaver()
    before = Agent(DemoModel(), Price("demo", 0, 0, 0), None, Inspector(), None, saved)
    run = before.begin(BY_TITLE["Find products by code"])
    assert run.status == "running" and run.steps == []
    assert wait(site(checkpointer=saved), run.id)["status"] == "waiting"


def test_a_failed_apply_is_not_shown_as_approved(site):
    def broken(sql):
        raise psycopg.OperationalError("server went away with secret details")
    client = site(apply=broken)
    run = finish(client, BY_TITLE["Find products by code"])
    answer = client.post(f"/api/runs/{run['id']}/decision", json={"approved": True, "fix_hash": run["fix_hash"]})
    assert answer.status_code == 500 and "secret" not in answer.text
    after = wait(client, run["id"])
    assert after["status"] == "failed" and "secret" not in after["reason"]


def test_serves_both_pages_once_built(site, monkeypatch, tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<title>QueryProof</title>")
    monkeypatch.setattr("queryproof.web.BUILT", tmp_path)
    client = site()
    for page in ("/", "/docs"):
        assert "QueryProof" in client.get(page).text
    assert client.get("/other").status_code == 404


def test_a_sample_fixed_earlier_says_so():
    seen = [SystemMessage(""), HumanMessage(check_query(SAMPLES[0].query)), *[AIMessage("") for _ in SAMPLES[0].script]]
    call = DemoModel().invoke(seen).tool_calls[0]
    assert call["name"] == "no_fix_needed" and "already" in call["args"]["reason"]


def test_a_past_fix_for_another_sample_does_not_switch_the_script():
    asked, earlier = check_query(SAMPLES[3].query), check_query(SAMPLES[0].query)
    seen = [SystemMessage(""), wrap_query(asked, f"Approved fixes for similar queries:\nQuery: {earlier}")]
    assert DemoModel().invoke(seen).tool_calls[0]["args"] == {"table": "orders"}


def test_demo_samples_are_safe_queries():
    assert len({check_query(sample.query) for sample in SAMPLES}) == len(SAMPLES)
