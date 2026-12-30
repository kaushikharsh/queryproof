import pytest

from queryproof.inspector import Inspector


@pytest.fixture
def inspector():
    return Inspector(time_limit_s=2)


def test_describes_a_table_with_its_indexes(inspector):
    text = inspector.describe_table("events")
    assert "created_at timestamp with time zone not null" in text and "events_created_at_idx" in text


def test_private_columns_are_invisible(inspector):
    text = inspector.describe_table("customers")
    assert "country" in text
    assert not any(f"- {name}" in text for name in ("email", "full_name", "phone"))
    assert "no statistics" in inspector.column_stats("customers", "email")
    assert "permission denied" in inspector.explain("SELECT id FROM customers WHERE email = 'a@example.com'")


def test_statistics_give_shares_but_not_values(inspector):
    text = inspector.column_stats("orders", "status")
    assert "4 distinct values" in text and ("89." in text or "90." in text)
    assert "delivered" not in text


def test_explain_returns_a_measured_plan(inspector):
    assert "Execution Time" in inspector.explain("SELECT count(*) FROM products")


def test_bad_input_gets_an_answer_the_model_can_use(inspector):
    assert "no table" in inspector.describe_table("orders; DROP TABLE orders")
    assert "SELECT" in inspector.explain("DROP TABLE orders")
    assert "time limit" in inspector.explain("SELECT count(*) FROM orders a, orders b WHERE a.total_cents < b.total_cents")
