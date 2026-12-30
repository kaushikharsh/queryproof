"""Tests a fix on a throwaway copy of the shop. Contains no AI."""

import hashlib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from statistics import median

import psycopg
from pglast import parse_sql
from psycopg import sql

from queryproof.db import ADMIN, SHOP, TESTER, connect, safe_reason
from queryproof.guard import Fix

MIN_SPEEDUP = 2.0
MIN_SAVED_MS = 1.0  # below this, timing noise alone can look like 2x
SURE_SPEEDUP = 5.0  # below this, a pass must repeat on a second copy: a busy computer can fake 2x
RUNS = 5
MAX_ROWS = 200_000
COPY_PREFIX = "qp_copy_"
TURN_LOCK = 7_309_001  # any fixed number; every prover asks the server for the same one


@dataclass(frozen=True)
class Proof:
    passed: bool
    reason: str
    before_ms: float | None = None
    after_ms: float | None = None
    speedup: float | None = None
    same_rows: bool | None = None
    plan_before: str = ""
    plan_after: str = ""


@dataclass(frozen=True)
class _Result:
    columns: tuple
    in_order: str
    any_order: int
    ms: float
    plan: str


class _CannotMeasure(Exception):
    pass


class Prover:
    def __init__(self, time_limit_s: float = 10, database: str = SHOP):
        self._database = database
        self._time_limit_ms = int(time_limit_s * 1000)

    def prove(self, query: str, fix: Fix) -> Proof:
        """Compare the query before and after the fix. Takes SQL that already passed the guard."""
        proof = self._compare(query, fix)
        if proof.passed and proof.speedup < SURE_SPEEDUP:
            again = self._compare(query, fix)
            return min(proof, again, key=lambda p: (p.passed, p.speedup or 0))
        return proof

    def _compare(self, query: str, fix: Fix) -> Proof:
        with _copy_of(self._database) as name, connect(TESTER, name) as copy:
            copy.execute(f"SET statement_timeout = {self._time_limit_ms}")
            try:
                before = self._measure(copy, query)
            except (psycopg.Error, _CannotMeasure) as error:
                return Proof(False, f"The original query could not be measured. {_reason(error)}")
            try:
                if fix.kind == "index":
                    copy.execute(fix.sql)
                    table = parse_sql(fix.sql)[0].stmt.relation.relname
                    # An index on an expression needs its own statistics.
                    copy.execute(sql.SQL("ANALYZE {}").format(sql.Identifier(table)))
                after = self._measure(copy, query if fix.kind == "index" else fix.sql)
            except (psycopg.Error, _CannotMeasure) as error:
                return Proof(False, f"The fix could not be tested. {_reason(error)}",
                             before_ms=before.ms, plan_before=before.plan)
        return _verdict(query, fix, before, after)

    def _measure(self, copy: psycopg.Connection, query: str) -> _Result:
        copy.execute("SET default_transaction_read_only = on")
        try:
            columns, in_order, any_order = _fingerprint(copy, query)  # doubles as the warm-up run
            times = []
            for _ in range(RUNS):
                report = copy.execute(f"EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) {query}").fetchone()[0][0]
                times.append(report["Planning Time"] + report["Execution Time"])
            plan = "\n".join(r[0] for r in copy.execute(f"EXPLAIN (ANALYZE, BUFFERS, TIMING OFF) {query}"))
        finally:
            copy.execute("SET default_transaction_read_only = off")
        return _Result(columns, in_order, any_order, median(times), plan)


def remove_leftover_copies() -> None:
    """Delete copies left by a crash. Skips copies that are in use."""
    with connect(ADMIN, "postgres") as admin:
        unused = admin.execute(
            "SELECT datname FROM pg_database WHERE starts_with(datname, %s) "
            "AND datname NOT IN (SELECT datname FROM pg_stat_activity WHERE datname IS NOT NULL)", [COPY_PREFIX]).fetchall()
        for (name,) in unused:
            _drop(admin, name)


@contextmanager
def _copy_of(database: str) -> Iterator[str]:
    name = COPY_PREFIX + uuid.uuid4().hex[:12]
    with connect(ADMIN, "postgres") as admin:
        # Proofs take turns, across processes too: overlapping ones slow each other down and distort the times.
        admin.execute("SELECT pg_advisory_lock(%s)", [TURN_LOCK])
        try:
            # shortcut: PostgreSQL waits 5 s for other shop connections to close, then fails; queue proofs if that happens
            admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(sql.Identifier(name), sql.Identifier(database)))
            admin.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(name), sql.Identifier(TESTER)))
            yield name
        finally:
            _drop(admin, name)


def _drop(admin: psycopg.Connection, name: str) -> None:
    admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def _fingerprint(copy: psycopg.Connection, query: str) -> tuple[tuple, str, int]:
    """Hash the result two ways: in the order returned, and regardless of order."""
    in_order, any_order, count = hashlib.sha256(), 0, 0
    with copy.transaction(), copy.cursor("rows") as cursor:
        cursor.itersize = 5000
        cursor.execute(query)
        columns = tuple((column.name, column.type_code) for column in cursor.description)
        for row in cursor:
            count += 1
            if count > MAX_ROWS:
                raise _CannotMeasure(f"It returns more than {MAX_ROWS:,} rows.")
            digest = hashlib.sha256(repr(row).encode()).digest()
            in_order.update(digest)
            any_order = (any_order + int.from_bytes(digest)) % 2**256
    return columns, in_order.hexdigest(), any_order


def _verdict(query: str, fix: Fix, before: _Result, after: _Result) -> Proof:
    passed, speedup = False, before.ms / after.ms
    has_order = bool(parse_sql(query)[0].stmt.sortClause)
    same_rows = before.columns == after.columns and before.any_order == after.any_order
    # An index leaves the query as it was, so only tied rows can swap places. A rewrite must keep the order.
    if same_rows and fix.kind == "rewrite" and has_order:
        same_rows = before.in_order == after.in_order

    if before.columns != after.columns:
        reason = "The columns changed: names, types and order must match the original."
    elif before.any_order != after.any_order:
        reason = "It returns different rows."
    elif not same_rows:
        reason = "It returns the rows in a different order."
    elif speedup < MIN_SPEEDUP:
        reason = f"It is {speedup:.1f}x as fast as before; it must be at least {MIN_SPEEDUP:g}x faster."
    elif before.ms - after.ms < MIN_SAVED_MS:
        reason = f"The query already takes only {before.ms:.2f} ms, so there is nothing worth saving."
    else:
        passed, reason = True, f"{speedup:.1f}x faster with the same rows."
    return Proof(passed, reason, before.ms, after.ms, speedup, same_rows,
                 before.plan, after.plan)


def _reason(error: Exception) -> str:
    return safe_reason(error) if isinstance(error, psycopg.Error) else str(error)
