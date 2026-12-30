"""Search over the PostgreSQL docs and fixes people approved earlier (the retrieval part of RAG)."""

import hashlib
from dataclasses import dataclass
from threading import Lock

import psycopg
from langchain_core.embeddings import Embeddings

from queryproof.db import APP, APP_ROLE, connect

DIMENSIONS = 768
CANDIDATES = 20
RANK_OFFSET = 60  # the usual constant for reciprocal rank fusion

TABLES = f"""
CREATE TABLE IF NOT EXISTS doc_chunks (
  id serial PRIMARY KEY, url text NOT NULL, heading text NOT NULL, body text NOT NULL, hash text NOT NULL UNIQUE,
  embedder text, embedding vector({DIMENSIONS}),
  words tsvector GENERATED ALWAYS AS (setweight(to_tsvector('english', heading), 'A') || to_tsvector('english', body)) STORED);
CREATE TABLE IF NOT EXISTS past_fixes (
  id serial PRIMARY KEY, origin text NOT NULL, query text NOT NULL, kind text NOT NULL, sql text NOT NULL, reason text NOT NULL,
  speedup real NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), embedder text, embedding vector({DIMENSIONS}),
  UNIQUE (origin, query, sql));
"""


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    url: str
    text: str


class Library:
    def __init__(self, embedder: Embeddings, embedder_name: str, *, origin: str = "approved",
                 hide_query: str | None = None, database: str = APP):
        """`hide_query` leaves out past fixes for that exact query, so a test cannot look up its own answer."""
        self._embedder, self._embedder_name = embedder, embedder_name
        self._origin, self._hide_query, self._database = origin, hide_query, database
        self.keyword_only_searches = 0
        self._lock = Lock()

    def search_docs(self, question: str, limit: int = 4, method: str = "vector") -> list[Source]:
        """Find docs sections that answer a question. `method` is 'keyword', 'vector' or 'both'.

        Vector is the default because it measured best (python -m evals.search). Keyword takes over if embedding fails.
        """
        vector = self._embed(question) if method != "keyword" else None
        with self._open() as app:
            rankings = []
            if method != "vector" or not vector:
                rankings.append(app.execute(
                    "WITH q AS (SELECT replace(plainto_tsquery('english', %s)::text, '&', '|')::tsquery AS words) "
                    "SELECT id FROM doc_chunks, q WHERE doc_chunks.words @@ q.words "
                    "ORDER BY ts_rank_cd(doc_chunks.words, q.words, 1) DESC, id LIMIT %s", [question, CANDIDATES]).fetchall())
            if vector:
                rankings.append(app.execute(
                    "SELECT id FROM doc_chunks WHERE embedder = %s ORDER BY embedding <=> %s::vector, id LIMIT %s",
                    [self._embedder_name, vector, CANDIDATES]).fetchall())
            ids = _merge(rankings)[:limit]
            rows = app.execute("SELECT id, heading, url, body FROM doc_chunks WHERE id = ANY(%s)", [ids]).fetchall()
        return [Source(f"D{id}", heading, url, body) for id, heading, url, body in sorted(rows, key=lambda r: ids.index(r[0]))]

    def similar_fixes(self, query: str, limit: int = 3) -> list[Source]:
        """Find approved fixes for queries that look like this one."""
        where = "origin = %s AND query IS DISTINCT FROM %s"
        scope = [self._origin, self._hide_query]
        with self._open() as app:
            rankings = [app.execute(f"SELECT id FROM past_fixes WHERE {where} ORDER BY similarity(query, %s) DESC, id LIMIT %s",
                                    [*scope, query, CANDIDATES]).fetchall()]
            if rankings[0] and (vector := self._embed(query)):
                rankings.append(app.execute(
                    f"SELECT id FROM past_fixes WHERE {where} AND embedder = %s ORDER BY embedding <=> %s::vector, id LIMIT %s",
                    [*scope, self._embedder_name, vector, CANDIDATES]).fetchall())
            ids = _merge(rankings)[:limit]
            rows = app.execute("SELECT id, kind, query, sql, reason, speedup FROM past_fixes WHERE id = ANY(%s)", [ids]).fetchall()
        return [Source(f"F{id}", f"Past {kind} fix, measured {speedup:.0f}x faster", "",
                       f"Query: {old}\nFix: {sql}\nWhy: {reason}")
                for id, kind, old, sql, reason, speedup in sorted(rows, key=lambda r: ids.index(r[0]))]

    def remember_fix(self, query: str, kind: str, sql: str, reason: str, speedup: float) -> None:
        """Save an approved fix. Saving the same one again changes nothing."""
        vector = self._embed(query)
        with self._open() as app:
            app.execute("INSERT INTO past_fixes (origin, query, kind, sql, reason, speedup, embedder, embedding) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector) ON CONFLICT DO NOTHING",
                        [self._origin, query, kind, sql, reason, speedup, self._embedder_name if vector else None, vector])

    def add_docs(self, sections: list[tuple[str, str, str]]) -> int:
        """Store (url, heading, body) sections, skipping known ones, and return how many still need embedding."""
        with self._open() as app:
            for url, heading, body in sections:
                digest = hashlib.sha256(f"{url}\n{heading}\n{body}".encode()).hexdigest()
                app.execute("INSERT INTO doc_chunks (url, heading, body, hash) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                            [url, heading, body, digest])
        return self._docs_to_embed()

    def embed_docs(self, batch: int = 20) -> int:
        """Embed the next batch of sections and return how many are left. Raises if the provider fails."""
        with self._open() as app:
            rows = app.execute("SELECT id, heading, body FROM doc_chunks WHERE embedder IS DISTINCT FROM %s ORDER BY id LIMIT %s",
                               [self._embedder_name, batch]).fetchall()
        vectors = self._embedder.embed_documents([f"{heading}\n{body}" for _, heading, body in rows]) if rows else []
        with self._open() as app, app.transaction():
            for (id, _, _), vector in zip(rows, vectors, strict=True):
                app.execute("UPDATE doc_chunks SET embedder = %s, embedding = %s::vector WHERE id = %s",
                            [self._embedder_name, _literal(vector), id])
        return self._docs_to_embed()

    def _docs_to_embed(self) -> int:
        with self._open() as app:
            return app.execute("SELECT count(*) FROM doc_chunks WHERE embedder IS DISTINCT FROM %s", [self._embedder_name]).fetchone()[0]

    def _embed(self, text: str) -> str | None:
        try:
            return _literal(self._embedder.embed_query(text))
        except Exception:  # any provider fault: keyword search still works
            with self._lock:
                self.keyword_only_searches += 1
            return None

    def _open(self) -> psycopg.Connection:
        return connect(APP_ROLE, self._database)


def _merge(rankings: list[list[tuple[int]]]) -> list[int]:
    """Reciprocal rank fusion: an item near the top of either list wins, and in both lists wins more."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for place, (id,) in enumerate(ranking, 1):
            scores[id] = scores.get(id, 0) + 1 / (RANK_OFFSET + place)
    return sorted(scores, key=lambda id: (-scores[id], id))


def _literal(vector: list[float]) -> str:
    return "[" + ",".join(map(str, vector)) + "]"
