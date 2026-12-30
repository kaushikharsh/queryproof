"""Connections and database roles."""

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

HOST, PORT, PASSWORD = "127.0.0.1", 5433, "local-only"
SHOP, APP = "shop", "app"
WEB_SHOP = "shop_web"  # the website and MCP server change this copy, so approvals there cannot affect the scores
ADMIN, OWNER, READER, TESTER, APPLIER, APP_ROLE = (
    "postgres", "qp_owner", "qp_reader", "qp_tester", "qp_applier", "qp_app")

# What the reader, and so the model, may see. Columns left out are private.
READABLE_CUSTOMER_COLUMNS = "id, country, city, created_at"


def connect(role: str, database: str = SHOP, **options) -> psycopg.Connection:
    """Open an autocommit connection. Close it quickly: an open one stops the shop from being copied."""
    return psycopg.connect(
        host=HOST, port=PORT, user=role, password=PASSWORD, dbname=database,
        autocommit=True, connect_timeout=5, **options,
    )


def open_saved_runs() -> ConnectionPool:
    """Connections for the saver that keeps every step of a run. Use as a context manager."""
    return ConnectionPool(f"host={HOST} port={PORT} dbname={APP} user={APP_ROLE} password={PASSWORD}", max_size=8, open=False,
                          kwargs={"autocommit": True, "row_factory": dict_row})


def safe_reason(error: psycopg.Error) -> str:
    """Explain a database error without row contents, which some messages quote."""
    if isinstance(error, psycopg.errors.QueryCanceled):
        return "It hit the time limit."
    # Class 42 covers syntax, unknown names, types and permissions: about the SQL, never about rows.
    if error.sqlstate and error.sqlstate.startswith("42"):
        return f"PostgreSQL refused it: {error.diag.message_primary}"
    return f"PostgreSQL stopped it with error code {error.sqlstate}."


def copy_shop(name: str, *, replace: bool = True) -> None:
    """Make a fresh copy of the shop with the same access rules. `replace=False` keeps a copy that is already there."""
    if name == SHOP:
        raise ValueError("That would delete the shop itself.")
    with connect(ADMIN, "postgres") as admin:
        if not replace and admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", [name]).fetchone():
            return
        copy, reader, applier = map(sql.Identifier, (name, READER, APPLIER))
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(copy))
        admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(copy, sql.Identifier(SHOP)))
        admin.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}, {}").format(copy, reader, applier))


def apply_index(create_index: str, database: str = SHOP) -> None:
    """Build an approved index in the shop. Safe to repeat: the name comes from the definition."""
    with connect(APPLIER, database) as shop:
        shop.execute(create_index)
        shop.execute("ANALYZE")
