"""Rebuild the sample database and roles. Deletes the existing sample data, and keeps the history of runs."""

from pathlib import Path

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from psycopg.rows import dict_row

from queryproof.db import ADMIN, APP, APP_ROLE, APPLIER, OWNER, PASSWORD, READABLE_CUSTOMER_COLUMNS, READER, SHOP, TESTER, connect
from queryproof.library import TABLES

SHOP_SQL = Path(__file__).parent.parent / "sql" / "shop.sql"
# One plan shape on every run, so times before and after are comparable.
STEADY = {"jit": "off", "max_parallel_workers_per_gather": "0", "search_path": "public", "timezone": "UTC"}


def prepare_app_database(name: str) -> None:
    """Create the database for runs, documents and past fixes if it is missing."""
    with connect(ADMIN, "postgres") as admin:
        if not admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", [name]).fetchone():
            admin.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(name), sql.Identifier(APP_ROLE)))
            admin.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name)))
    with connect(ADMIN, name) as app:
        app.execute("CREATE EXTENSION IF NOT EXISTS vector")
        app.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    with connect(APP_ROLE, name, row_factory=dict_row) as app:
        PostgresSaver(app).setup()
        app.execute(TABLES)


def main() -> None:
    with connect(ADMIN, "postgres") as admin:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(SHOP)))
        for role in (OWNER, READER, TESTER, APPLIER, APP_ROLE):
            name = sql.Identifier(role)
            if not admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [role]).fetchone():
                admin.execute(sql.SQL("CREATE ROLE {}").format(name))
            admin.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(name, sql.Literal(PASSWORD)))
            for setting, value in STEADY.items():
                admin.execute(sql.SQL("ALTER ROLE {} SET {} = {}").format(name, sql.Identifier(setting), sql.Literal(value)))
        admin.execute(f"GRANT {OWNER} TO {TESTER}, {APPLIER}")
        admin.execute(f"CREATE DATABASE {SHOP} OWNER {OWNER}")
        # The tester may connect to copies only; the prover grants that on each copy.
        admin.execute(f"REVOKE ALL ON DATABASE {SHOP} FROM PUBLIC, {OWNER}")
        admin.execute(f"GRANT CONNECT ON DATABASE {SHOP} TO {READER}, {APPLIER}")

    prepare_app_database(APP)

    with connect(ADMIN) as shop:
        shop.execute(SHOP_SQL.read_text())
        shop.execute(f"GRANT CREATE ON SCHEMA public TO {OWNER}")
        tables = [r[0] for r in shop.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
        for table in tables:
            shop.execute(sql.SQL("ALTER TABLE {} OWNER TO {}").format(sql.Identifier(table), sql.Identifier(OWNER)))
            columns = f"({READABLE_CUSTOMER_COLUMNS})" if table == "customers" else ""
            shop.execute(sql.SQL("GRANT SELECT {} ON {} TO {}").format(
                sql.SQL(columns), sql.Identifier(table), sql.Identifier(READER)))
        shop.execute("VACUUM (FREEZE, ANALYZE)")
        size = shop.execute("SELECT pg_size_pretty(pg_database_size(current_database()))").fetchone()[0]
    print(f"Sample database ready: {len(tables)} tables, {size}")


if __name__ == "__main__":
    main()
