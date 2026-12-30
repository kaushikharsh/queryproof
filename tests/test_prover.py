from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from queryproof.db import ADMIN, TESTER, connect
from queryproof import prover as prover_module
from queryproof.guard import check_fix
from queryproof.prover import Proof, Prover, remove_leftover_copies

BY_CUSTOMER = "SELECT id, total_cents FROM orders WHERE customer_id = 4242"
CUSTOMER_INDEX = check_fix("index", "CREATE INDEX ON orders (customer_id)")
BY_DAY = "SELECT id, kind FROM events WHERE date(created_at) = '2025-06-01' ORDER BY id"


def test_useful_index_passes_and_leaves_nothing_behind(prover, copies):
    proof = prover.prove(BY_CUSTOMER, CUSTOMER_INDEX)
    assert proof.passed and proof.same_rows and proof.speedup >= 2
    assert "Seq Scan" in proof.plan_before and CUSTOMER_INDEX.sql.split()[5] in proof.plan_after
    assert copies() == []
    with connect(ADMIN) as shop:
        assert shop.execute("SELECT count(*) FROM pg_indexes WHERE indexname LIKE 'qp_%'").fetchone()[0] == 0


def test_useless_index_fails(prover):
    proof = prover.prove(BY_CUSTOMER, check_fix("index", "CREATE INDEX ON orders (coupon)"))
    assert not proof.passed and proof.same_rows
    assert "faster" in proof.reason


def test_equivalent_rewrite_passes(prover):
    rewrite = check_fix("rewrite", "SELECT id, kind FROM events WHERE created_at >= '2025-06-01' AND created_at < '2025-06-02' ORDER BY id")
    assert prover.prove(BY_DAY, rewrite).passed


def test_faster_rewrite_with_other_rows_fails(prover):
    rewrite = check_fix("rewrite", "SELECT id, kind FROM events WHERE created_at >= '2025-06-01' AND created_at < '2025-06-01 12:00' ORDER BY id")
    proof = prover.prove(BY_DAY, rewrite)
    assert not proof.passed and not proof.same_rows
    assert "rows" in proof.reason


def test_rewrite_that_loses_the_order_fails(prover):
    rewrite = check_fix("rewrite", "SELECT id, kind FROM events WHERE created_at >= '2025-06-01' AND created_at < '2025-06-02' ORDER BY id DESC")
    assert "order" in prover.prove(BY_DAY, rewrite).reason


def test_rewrite_that_changes_columns_fails(prover):
    for columns in ("id, kind AS type", "id::bigint, kind", "id"):
        rewrite = check_fix("rewrite", f"SELECT {columns} FROM events WHERE created_at >= '2025-06-01' AND created_at < '2025-06-02' ORDER BY id")
        assert "columns" in prover.prove(BY_DAY, rewrite).reason


def test_query_over_the_time_limit_is_a_failed_proof(copies):
    slow = "SELECT count(*) FROM orders a, orders b WHERE a.total_cents < b.total_cents"
    proof = Prover(time_limit_s=0.3).prove(slow, CUSTOMER_INDEX)
    assert not proof.passed and "time limit" in proof.reason
    assert copies() == []


def test_broken_fix_reports_the_database_reason(prover):
    proof = prover.prove(BY_CUSTOMER, check_fix("index", "CREATE INDEX ON orders (no_such_column)"))
    assert not proof.passed and "no_such_column" in proof.reason


def test_database_errors_never_carry_row_contents(prover):
    leak = check_fix("rewrite", "SELECT id, email::int AS total_cents FROM customers")
    proof = prover.prove(BY_CUSTOMER, leak)
    assert not proof.passed and "@example.com" not in proof.reason


def test_unused_copies_are_removed_and_busy_ones_kept(copies):
    left, busy = f"{prover_module.COPY_PREFIX}left", f"{prover_module.COPY_PREFIX}busy"
    with connect(ADMIN, "postgres") as admin:
        admin.execute(f"CREATE DATABASE {left}")
        admin.execute(f"CREATE DATABASE {busy}")
        with connect(ADMIN, busy):
            remove_leftover_copies()
            assert copies() == [busy]
        admin.execute(f"DROP DATABASE {busy} WITH (FORCE)")


def test_noise_on_a_fast_query_is_not_a_speedup(prover):
    proof = prover.prove("SELECT id, rating, body FROM reviews WHERE product_id = 2024 ORDER BY id",
                         check_fix("index", "CREATE INDEX ON reviews (product_id, id)"))
    assert not proof.passed


def test_the_role_that_tests_fixes_cannot_open_the_shop():
    with pytest.raises(psycopg.OperationalError, match="permission denied"):
        connect(TESTER)


def test_proofs_take_turns(prover):
    with connect(ADMIN, "postgres") as admin, ThreadPoolExecutor(1) as pool:
        admin.execute("SELECT pg_advisory_lock(%s)", [prover_module.TURN_LOCK])
        waiting = pool.submit(prover.prove, BY_CUSTOMER, CUSTOMER_INDEX)
        with pytest.raises(TimeoutError):
            waiting.result(timeout=0.7)
        admin.execute("SELECT pg_advisory_unlock(%s)", [prover_module.TURN_LOCK])
        assert waiting.result(timeout=20).passed


def test_a_narrow_pass_must_repeat(prover, monkeypatch):
    results = iter([Proof(True, "2.2x faster", speedup=2.2), Proof(False, "1.1x", speedup=1.1)])
    monkeypatch.setattr(prover, "_compare", lambda query, fix: next(results))
    assert not prover.prove(BY_CUSTOMER, CUSTOMER_INDEX).passed
