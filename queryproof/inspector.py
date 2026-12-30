"""Read-only facts about the shop for the model. Private columns and row contents are never included."""

import psycopg
from pglast import ast, parse_sql
from pglast.visitors import Visitor

from queryproof.db import READER, SHOP, connect, safe_reason
from queryproof.guard import Fix, UnsafeSQL, check_query


class Inspector:
    def __init__(self, time_limit_s: float = 10, database: str = SHOP):
        self._database = database
        self._time_limit_ms = int(time_limit_s * 1000)

    def describe_table(self, table: str) -> str:
        """List a table's columns, size and indexes."""
        with self._reader() as shop:
            # The reader's own permissions decide which columns are listed.
            columns = shop.execute(
                "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = %s ORDER BY ordinal_position", [table]).fetchall()
            if not columns:
                return f"There is no table named {table}."
            rows, size, note = shop.execute(
                "SELECT reltuples::bigint, pg_size_pretty(pg_total_relation_size(oid)), obj_description(oid) "
                "FROM pg_class WHERE oid = to_regclass(quote_ident(%s))", [table]).fetchone()
            indexes = shop.execute(
                "SELECT indexdef FROM pg_indexes WHERE schemaname = 'public' AND tablename = %s", [table]).fetchall()
        lines = [f"Table {table}: about {rows:,} rows, {size}."]
        if note:
            lines.append(f"Comment: {note}")
        lines += [f"- {name} {kind}{'' if nullable == 'YES' else ' not null'}" for name, kind, nullable in columns]
        return "\n".join(lines + ["Indexes:"] + [f"- {definition}" for (definition,) in indexes])

    def column_stats(self, table: str, column: str) -> str:
        """Say how many distinct values a column has and how evenly they are spread."""
        with self._reader() as shop:
            stats = shop.execute(
                "SELECT n_distinct, null_frac, correlation, most_common_freqs FROM pg_stats "
                "WHERE schemaname = 'public' AND tablename = %s AND attname = %s", [table, column]).fetchone()
        if not stats:
            return f"There are no statistics for {table}.{column}."
        distinct, nulls, correlation, frequencies = stats
        spread = f"{distinct:g} distinct values" if distinct >= 0 else f"distinct values in {-distinct:.0%} of rows"
        common = ", ".join(f"{share:.1%}" for share in (frequencies or [])[:10]) or "none stand out"
        order = f"{correlation:.2f}" if correlation is not None else "unknown"
        return (f"{table}.{column}: {spread}; {nulls:.0%} null; share of rows held by the most common values: {common}; "
                f"match between value order and disk order: {order}.")

    def explain(self, query: str) -> str:
        """Run a SELECT and return its plan with real row counts and times, never its rows."""
        try:
            query = check_query(query)
            with self._reader() as shop:
                return "\n".join(r[0] for r in shop.execute(f"EXPLAIN (ANALYZE, BUFFERS) {query}"))
        except UnsafeSQL as error:
            return str(error)
        except psycopg.Error as error:
            return safe_reason(error)

    def uses_private_data(self, fix: Fix) -> bool:
        """Say whether a fix reads columns the model may not see. Its test result could then answer questions about them."""
        with self._reader() as shop:
            if fix.kind == "rewrite":
                try:
                    shop.execute(f"EXPLAIN {fix.sql}")  # plans only; the reader's own permissions decide
                except psycopg.errors.InsufficientPrivilege:
                    return True
                except psycopg.Error:
                    pass  # broken in some other way, which the test will report
                return False
            index = parse_sql(fix.sql)[0].stmt
            table = index.relation.relname
            private = {name for (name,) in shop.execute(
                "SELECT attname FROM pg_attribute WHERE attrelid = to_regclass(quote_ident(%s)) AND attnum > 0 "
                "AND NOT attisdropped AND NOT has_column_privilege(attrelid, attnum, 'SELECT')", [table])}
        names = _Names()
        names(index)
        # Naming the table itself, or *, means the whole row.
        return bool(private) and bool(names.found & (private | {table, "*"}))

    def _reader(self) -> psycopg.Connection:
        return connect(READER, self._database, options=f"-c statement_timeout={self._time_limit_ms} -c default_transaction_read_only=on")


class _Names(Visitor):
    """Collects every column name an index mentions."""

    def __init__(self):
        super().__init__()
        self.found: set[str] = set()

    def visit_IndexElem(self, ancestors, node):
        if node.name:
            self.found.add(node.name)

    def visit_ColumnRef(self, ancestors, node):
        # In table.column only the last part is a column.
        last = node.fields[-1]
        self.found.add("*" if isinstance(last, ast.A_Star) else last.sval)
