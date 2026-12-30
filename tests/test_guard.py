import pytest

from queryproof.guard import UnsafeSQL, check_fix, check_query


@pytest.mark.parametrize("query", [
    "SELECT * FROM orders WHERE customer_id = 5",
    "SELECT id FROM orders; -- newest first",
    "WITH recent AS (SELECT id FROM orders) SELECT count(*) FROM recent",
    "SELECT p.id, (SELECT max(r.rating) FROM reviews r WHERE r.product_id = p.id) FROM public.products p",
    "SELECT id FROM events WHERE date(created_at) = '2025-06-01' AND payload @> '{\"device\": \"ios\"}'",
    "SELECT extract(year FROM created_at), coalesce(coupon, 'none') FROM orders UNION ALL SELECT 1, lower('A')",
    "SELECT row_number() OVER (PARTITION BY customer_id ORDER BY id) FROM orders",
])
def test_ordinary_queries_are_allowed(query):
    assert check_query(query).upper().startswith(("SELECT", "WITH"))


@pytest.mark.parametrize("query, reason", [
    ("DELETE FROM orders", "SELECT"),
    ("SELECT 1; DROP TABLE orders", "one statement"),
    ("", "one statement"),
    ("SELEC id FROM orders", "syntax"),
    ("SELECT * INTO stolen FROM orders", "INTO"),
    ("SELECT * FROM orders FOR UPDATE", "lock"),
    ("WITH gone AS (DELETE FROM orders RETURNING id) SELECT * FROM gone", "SELECT"),
    ("SELECT pg_sleep(100)", "pg_sleep"),
    ("SELECT pg_read_file('/etc/passwd')", "pg_read_file"),
    ("SELECT query_to_xml('DELETE FROM orders', true, true, '')", "query_to_xml"),
    ("SELECT * FROM (SELECT set_config('role', 'postgres', false)) x", "set_config"),
    ("SELECT evil.lower('x')", "evil"),
    ("SELECT * FROM pg_stat_activity", "pg_stat_activity"),
    ("SELECT * FROM information_schema.tables", "information_schema"),
    ("COPY orders TO PROGRAM 'curl example.com'", "SELECT"),
    ("EXPLAIN ANALYZE DELETE FROM orders", "SELECT"),
])
def test_unsafe_queries_are_refused_with_a_reason(query, reason):
    with pytest.raises(UnsafeSQL, match=f"(?i){reason}"):
        check_query(query)


def test_same_index_always_gets_the_same_name():
    first = check_fix("index", "CREATE INDEX foo ON orders (customer_id)")
    second = check_fix("index", "create index if not exists bar on public.orders using btree(customer_id);")
    other = check_fix("index", "CREATE INDEX foo ON orders (status)")
    assert first.sql == second.sql
    assert "IF NOT EXISTS" in first.sql and "foo" not in first.sql
    assert other.sql != first.sql


def test_useful_index_options_survive():
    fix = check_fix("index", "CREATE INDEX ON orders USING btree (lower(status) DESC) INCLUDE (total_cents) WHERE status = 'pending'")
    for part in ("(lower(status)) DESC", "INCLUDE (total_cents)", "WHERE status = 'pending'"):
        assert part in fix.sql
    assert "gin_trgm_ops" in check_fix("index", "CREATE INDEX ON products USING gin (name gin_trgm_ops)").sql


@pytest.mark.parametrize("kind, fix, reason", [
    ("index", "DROP INDEX events_created_at_idx", "CREATE INDEX"),
    ("index", "SELECT 1", "CREATE INDEX"),
    ("index", "CREATE INDEX ON orders (id); DROP TABLE orders", "one statement"),
    ("index", "CREATE INDEX CONCURRENTLY ON orders (id)", "CONCURRENTLY"),
    ("index", "CREATE UNIQUE INDEX ON orders (customer_id)", "UNIQUE"),
    ("index", "CREATE INDEX ON pg_class (relname)", "pg_class"),
    ("index", "CREATE INDEX ON orders (evil(status))", "evil"),
    ("index", "CREATE INDEX ON orders (status) WHERE pg_sleep(9) IS NULL", "pg_sleep"),
    ("index", "CREATE INDEX ON orders (status) TABLESPACE other", "TABLESPACE"),
    ("rewrite", "CREATE INDEX ON orders (id)", "SELECT"),
    ("vacuum", "VACUUM", "kind"),
])
def test_unsafe_fixes_are_refused_with_a_reason(kind, fix, reason):
    with pytest.raises(UnsafeSQL, match=f"(?i){reason}"):
        check_fix(kind, fix)
