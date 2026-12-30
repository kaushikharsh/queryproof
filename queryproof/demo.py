"""Demo mode (QP_MODEL=demo): suggestions are scripted, everything else is real. Needs no AI key.

The guard, the test on a copy, the timings and the approval are the same code a real model goes through.
"""

import re
from dataclasses import dataclass

from langchain_core.embeddings import Embeddings
from langchain_core.messages import AIMessage

from queryproof.guard import check_query


@dataclass(frozen=True)
class Sample:
    title: str
    about: str
    query: str
    ends: str  # the status a run of it reaches
    script: tuple[tuple[str, dict], ...]


def _fix(kind: str, sql: str, reason: str) -> tuple[str, dict]:
    return "propose_fix", {"kind": kind, "sql": sql, "reason": reason}


SAMPLES = (
    Sample("Find products by code", "The obvious index does nothing here", "SELECT id, name FROM products WHERE sku LIKE 'SKU-0123%' ORDER BY id", "waiting", (
        ("describe_table", {"table": "products"}),
        _fix("index", "CREATE INDEX ON products (sku)", "The query reads the whole products table because sku has no index."),
        ("search_docs", {"question": "text_pattern_ops operator class for LIKE pattern matching"}),
        _fix("index", "CREATE INDEX ON products (sku text_pattern_ops)",
             "An ordinary index sorts text by language rules, which LIKE cannot use. This one sorts character by character, "
             "so PostgreSQL can jump straight to codes that start with SKU-0123."))),
    Sample("Events on one day", "PostgreSQL refuses the first idea", "SELECT id, kind, path FROM events WHERE date(created_at) = '2025-03-14' ORDER BY id", "waiting", (
        ("describe_table", {"table": "events"}),
        _fix("index", "CREATE INDEX ON events (date(created_at))", "The filter is on the date of created_at, so index that date."),
        _fix("rewrite", "SELECT id, kind, path FROM events WHERE created_at >= '2025-03-14' AND created_at < '2025-03-15' ORDER BY id",
             "Wrapping created_at in date() hides it from its index. A plain range asks for the same day and can use the index that is already there."))),
    Sample("Review counts for 100 products", "Fixed by changing the query",
           "SELECT p.id, coalesce(s.n, 0) AS reviews FROM products p LEFT JOIN (SELECT product_id, count(*) AS n FROM reviews "
           "GROUP BY product_id) s ON s.product_id = p.id WHERE p.id BETWEEN 60001 AND 60100 ORDER BY p.id", "waiting", (
        ("describe_table", {"table": "reviews"}),
        ("column_stats", {"table": "reviews", "column": "product_id"}),
        _fix("rewrite", "SELECT p.id, (SELECT count(*) FROM reviews r WHERE r.product_id = p.id) AS reviews FROM products p "
             "WHERE p.id BETWEEN 60001 AND 60100 ORDER BY p.id",
             "The query counts reviews for every product, then keeps only 100 of them. Counting per product reads just the reviews it needs."))),
    Sample("Average delivered order", "Nothing to fix", "SELECT count(*), avg(total_cents) FROM orders WHERE status = 'delivered'", "no_fix", (
        ("describe_table", {"table": "orders"}),
        ("column_stats", {"table": "orders", "column": "status"}),
        ("no_fix_needed", {"reason": "Most orders are delivered, so PostgreSQL has to read most of the table whichever way the query is written."}))),
)
_SCRIPTS = {check_query(sample.query): sample.script for sample in SAMPLES}


def knows(query: str) -> bool:
    """Say whether demo mode has suggestions for this checked query."""
    return query in _SCRIPTS


# Every scripted fix failed, which happens when an approved index already did the job.
USED_UP = ("no_fix_needed", {"reason": "The fix for this sample is already in place from an earlier approval. "
                             "Restart the website for a fresh sample shop."})


class DemoModel:
    """Stands in for a chat model. The saved conversation says how far the script has got, so it can carry on after a restart."""

    def bind_tools(self, tools: list) -> "DemoModel":
        return self

    def invoke(self, messages: list) -> AIMessage:
        # The query comes first in the message. Past fixes after it may quote other samples.
        text = messages[1].content
        script = _SCRIPTS[min((query for query in _SCRIPTS if query in text), key=text.index)]
        step = sum(isinstance(message, AIMessage) for message in messages)
        name, args = script[step] if step < len(script) else USED_UP
        if name == "propose_fix":
            args = {**args, "sources": re.findall(r"^\[(D\d+)\]", messages[-1].content, re.MULTILINE)[:1]}
        return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"demo-{step}"}])


class NoEmbedder(Embeddings):
    """Makes the library fall back to keyword search, which needs no key."""

    def embed_query(self, text: str) -> list[float]:
        raise RuntimeError("Demo mode has no embedding model.")

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise RuntimeError("Demo mode has no embedding model.")
