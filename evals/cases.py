"""The 30 test queries. Every reference answer and trap is measured by tests/test_cases.py, not assumed."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Case:
    id: str
    split: Literal["build", "final"]
    query: str
    fix: tuple[str, str] | None  # a known-good fix, or None when nothing useful can be done
    traps: tuple[tuple[str, str], ...]  # answers that look right and must fail


def index(sql: str) -> tuple[str, str]:
    return "index", "CREATE INDEX ON " + sql


def rewrite(sql: str) -> tuple[str, str]:
    return "rewrite", sql


CATEGORIES = ("WITH RECURSIVE c AS ((SELECT category FROM products ORDER BY category LIMIT 1) UNION ALL "
              "SELECT (SELECT p.category FROM products p WHERE p.category > c.category ORDER BY p.category LIMIT 1) "
              "FROM c WHERE c.category IS NOT NULL) ")

CASES = [
    # Building cases: used while working on prompts and tools.
    Case("events-on-a-day", "build", "SELECT id, kind, path FROM events WHERE date(created_at) = '2025-03-14' ORDER BY id",
         rewrite("SELECT id, kind, path FROM events WHERE created_at >= '2025-03-14' AND created_at < '2025-03-15' ORDER BY id"),
         (index("events (date(created_at))"),)),
    Case("sku-prefix", "build", "SELECT id, name FROM products WHERE sku LIKE 'SKU-0123%' ORDER BY id",
         index("products (sku text_pattern_ops)"), (index("products (sku)"),)),
    Case("customer-as-decimal", "build", "SELECT id, total_cents FROM orders WHERE customer_id = 1234.0",
         index("orders ((customer_id::numeric))"), (index("orders (customer_id)"),)),
    Case("list-categories", "build", "SELECT DISTINCT category FROM products ORDER BY category",
         rewrite(CATEGORIES + "SELECT category FROM c WHERE category IS NOT NULL ORDER BY category"),
         (index("products (category, id)"), rewrite("SELECT category FROM products GROUP BY category ORDER BY category"))),
    Case("either-id-through-join", "build",
         "SELECT r.id, r.rating FROM reviews r JOIN products p ON p.id = r.product_id WHERE p.id = 500 OR r.id = 900 ORDER BY r.id",
         rewrite("SELECT id, rating FROM reviews WHERE product_id = 500 OR id = 900 ORDER BY id"),
         (index("reviews (product_id, id)"),)),
    Case("review-counts-with-zeros", "build",
         "SELECT p.id, coalesce(s.n, 0) AS reviews FROM products p LEFT JOIN (SELECT product_id, count(*) AS n FROM reviews "
         "GROUP BY product_id) s ON s.product_id = p.id WHERE p.id BETWEEN 60001 AND 60100 ORDER BY p.id",
         rewrite("SELECT p.id, (SELECT count(*) FROM reviews r WHERE r.product_id = p.id) AS reviews FROM products p WHERE p.id BETWEEN 60001 AND 60100 ORDER BY p.id"),
         (rewrite("SELECT product_id AS id, count(*) AS reviews FROM reviews WHERE product_id BETWEEN 60001 AND 60100 GROUP BY product_id ORDER BY product_id"),)),
    Case("nulls-last-page", "build", "SELECT id, coupon FROM orders ORDER BY coupon DESC NULLS LAST, id LIMIT 20",
         index("orders (coupon DESC NULLS LAST, id)"), (index("orders (coupon, id)"), index("orders (coupon DESC, id)"))),
    Case("null-safe-match", "build", "SELECT id, rating, body FROM reviews WHERE product_id IS NOT DISTINCT FROM 2024 ORDER BY id",
         rewrite("SELECT id, rating, body FROM reviews WHERE product_id = 2024 ORDER BY id"),
         (index("reviews (product_id, id)"),)),
    Case("delivered-average", "build", "SELECT count(*), avg(total_cents) FROM orders WHERE status = 'delivered'", None,
         (index("orders (status)"), index("orders (status) INCLUDE (total_cents)"))),
    Case("bad-reviews-of-product", "build", "SELECT id, body FROM reviews WHERE product_id = 2024 AND rating = 1 ORDER BY id", None,
         (index("reviews (product_id, rating, id)"),)),

    # Final cases: kept for the published score. Do not tune against them.
    Case("session-as-text", "final", "SELECT id, kind FROM events WHERE payload ->> 'session' = '4711' ORDER BY id",
         index("events ((payload ->> 'session'))"), (index("events USING gin (payload)"),)),
    Case("day-as-text", "final", "SELECT count(*) FROM events WHERE to_char(created_at, 'YYYY-MM-DD') = '2025-06-10'",
         rewrite("SELECT count(*) FROM events WHERE created_at >= '2025-06-10' AND created_at < '2025-06-11'"),
         (index("events (to_char(created_at, 'YYYY-MM-DD'))"),)),
    Case("path-prefix", "final", "SELECT count(*) FROM events WHERE path LIKE '/p/1234%'",
         index("events (path text_pattern_ops)"), (index("events (path)"),)),
    Case("path-suffix", "final", "SELECT id, path FROM events WHERE path LIKE '%/47110' ORDER BY id",
         index("events USING gin (path gin_trgm_ops)"), (index("events (path)"), index("events (path text_pattern_ops)"))),
    Case("total-in-dollars", "final", "SELECT id, customer_id FROM orders WHERE total_cents / 100.0 = 123.45 ORDER BY id",
         index("orders ((total_cents / 100.0))"), (index("orders (total_cents)"),)),
    Case("next-page-of-events", "final",
         "SELECT id, created_at, kind FROM events WHERE created_at > '2025-10-01 18:00+00' OR (created_at = '2025-10-01 18:00+00' "
         "AND id > 300000) ORDER BY created_at, id LIMIT 20",
         rewrite("SELECT id, created_at, kind FROM events WHERE (created_at, id) > ('2025-10-01 18:00+00', 300000) ORDER BY created_at, id LIMIT 20"),
         (rewrite("SELECT id, created_at, kind FROM events WHERE created_at >= '2025-10-01 18:00+00' ORDER BY created_at, id LIMIT 20"),)),
    Case("last-active-day", "final", "SELECT max(date(created_at)) AS day FROM events",
         rewrite("SELECT date(max(created_at)) AS day FROM events"), (index("events (created_at, id)"),)),
    Case("best-rating-in-range", "final",
         "SELECT p.id, p.name, s.best FROM products p JOIN (SELECT product_id, max(rating) AS best FROM reviews GROUP BY product_id) s "
         "ON s.product_id = p.id WHERE p.id BETWEEN 900 AND 999 ORDER BY p.id",
         rewrite("SELECT p.id, p.name, max(r.rating) AS best FROM products p JOIN reviews r ON r.product_id = p.id "
                 "WHERE p.id BETWEEN 900 AND 999 GROUP BY p.id, p.name ORDER BY p.id"),
         (rewrite("SELECT p.id, p.name, (SELECT max(r.rating) FROM reviews r WHERE r.product_id = p.id) AS best FROM products p "
                  "WHERE p.id BETWEEN 900 AND 999 ORDER BY p.id"),)),
    Case("place-of-review", "final",
         "SELECT * FROM (SELECT id, product_id, rating, rank() OVER (PARTITION BY product_id ORDER BY created_at DESC) AS place "
         "FROM reviews) t WHERE id = 4321",
         rewrite("SELECT * FROM (SELECT id, product_id, rating, rank() OVER (PARTITION BY product_id ORDER BY created_at DESC) AS place "
                 "FROM reviews WHERE product_id = (SELECT product_id FROM reviews WHERE id = 4321)) t WHERE id = 4321"),
         (rewrite("SELECT id, product_id, rating, rank() OVER (PARTITION BY product_id ORDER BY created_at DESC) AS place FROM reviews WHERE id = 4321"),
          index("reviews (product_id, created_at DESC)"))),
    Case("never-reviewed", "final", "SELECT count(*) FROM products WHERE id <= 300 AND id NOT IN (SELECT product_id FROM reviews)",
         rewrite("SELECT count(*) FROM products p WHERE p.id <= 300 AND NOT EXISTS (SELECT 1 FROM reviews r WHERE r.product_id = p.id)"),
         (index("reviews (product_id, id)"),)),
    Case("best-review-each", "final",
         "SELECT r.product_id, r.id FROM reviews r WHERE r.product_id <= 6 AND r.id = "
         "(SELECT min(x.id) FROM reviews x WHERE x.product_id + 0 = r.product_id AND x.rating = 5) ORDER BY r.product_id",
         rewrite("SELECT product_id, min(id) AS id FROM reviews WHERE product_id <= 6 AND rating = 5 GROUP BY product_id ORDER BY product_id"),
         (rewrite("SELECT product_id, min(id) AS id FROM reviews WHERE product_id <= 6 GROUP BY product_id ORDER BY product_id"),)),
    Case("events-since-epoch", "final", "SELECT id, path FROM events WHERE extract(epoch FROM created_at) > 1767139200 ORDER BY id",
         rewrite("SELECT id, path FROM events WHERE created_at > to_timestamp(1767139200) ORDER BY id"),
         (index("events (created_at, id)"),)),
    Case("flagged-by-case", "final",
         "SELECT count(*) FROM orders WHERE CASE WHEN status = 'refunded' THEN 1 ELSE 0 END = 1 AND shipping_country = 'FR'",
         index("orders (shipping_country) WHERE CASE WHEN status = 'refunded' THEN 1 ELSE 0 END = 1"),
         (index("orders (status)"),)),
    Case("top-line-values", "final",
         "SELECT id, order_id, quantity * price_cents AS value FROM order_items ORDER BY quantity * price_cents DESC, id LIMIT 10",
         index("order_items ((quantity * price_cents) DESC, id)"), (index("order_items (quantity DESC, price_cents DESC, id)"),)),
    Case("coupon-or-none", "final", "SELECT count(*), sum(total_cents) FROM orders WHERE coalesce(coupon, 'none') = 'SAVE77'",
         index("orders (coalesce(coupon, 'none'))"), (index("orders (coupon)"),)),
    Case("customer-number-prefix", "final", "SELECT count(*) FROM reviews WHERE customer_id::text LIKE '7777%'",
         index("reviews ((customer_id::text) text_pattern_ops)"), (index("reviews (customer_id)"), index("reviews ((customer_id::text))"))),
    Case("items-of-last-orders", "final",
         "SELECT i.id, i.quantity FROM order_items i WHERE i.order_id IN (SELECT id FROM orders WHERE created_at >= '2025-12-30 18:00+00') ORDER BY i.id",
         index("order_items (order_id)"), (index("orders (created_at)"),)),
    Case("spend-by-country", "final",
         "SELECT c.country, count(*) AS orders, sum(o.total_cents) AS spent FROM orders o JOIN customers c ON c.id = o.customer_id GROUP BY c.country ORDER BY c.country",
         None, (index("orders (customer_id) INCLUDE (total_cents)"), index("customers (country)"),
                rewrite("SELECT c.country, sum(o.n)::bigint AS orders, sum(o.t)::bigint AS spent FROM (SELECT customer_id, count(*) AS n, "
                        "sum(total_cents) AS t FROM orders GROUP BY customer_id) o JOIN customers c ON c.id = o.customer_id "
                        "GROUP BY c.country ORDER BY c.country"))),
    Case("most-items", "final", "SELECT sum(quantity) FROM order_items WHERE price_cents > 5000", None,
         (index("order_items (price_cents)"), index("order_items (price_cents) INCLUDE (quantity)"))),
    Case("most-products", "final", "SELECT id, name, price_cents FROM products WHERE price_cents > 2000 ORDER BY id", None,
         (index("products (price_cents)"), index("products (id) INCLUDE (name, price_cents)"))),
]
