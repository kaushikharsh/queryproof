"""Decides which SQL may run. Everything not listed here is refused."""

import hashlib
from dataclasses import dataclass
from typing import Literal

from pglast import ast, parse_sql
from pglast.parser import ParseError
from pglast.stream import RawStream
from pglast.visitors import Visitor


class UnsafeSQL(ValueError):
    """The SQL was refused. The message says why and is safe to show the model."""


@dataclass(frozen=True)
class Fix:
    kind: Literal["index", "rewrite"]
    sql: str


# Built-in functions that only compute a value from their inputs.
ALLOWED_FUNCTIONS = frozenset("""
    abs array_agg array_length avg bool_and bool_or btrim cardinality ceil ceiling char_length concat concat_ws count
    cume_dist date date_bin date_part date_trunc dense_rank every extract first_value floor format generate_series
    initcap jsonb_agg jsonb_array_elements jsonb_array_elements_text jsonb_array_length jsonb_build_object
    jsonb_each jsonb_each_text jsonb_extract_path jsonb_extract_path_text jsonb_object_agg jsonb_object_keys
    jsonb_path_exists jsonb_path_query jsonb_typeof lag last_value lead left length like_escape lower lpad ltrim
    make_date make_interval make_timestamptz max md5 min mod mode now nth_value ntile octet_length overlaps
    percent_rank percentile_cont percentile_disc position power rank regexp_match regexp_replace repeat replace
    reverse right round row_number rpad rtrim similarity sign split_part sqrt starts_with stddev string_agg strpos
    substr substring sum timezone to_char to_date to_jsonb to_number to_timestamp trim trunc unnest upper variance
""".split())
INDEX_METHODS = frozenset({"btree", "hash", "gin", "gist", "brin"})


def check_query(sql: str) -> str:
    """Return the query, normalised, if it is one read-only SELECT over the shop's tables."""
    statement = _parse_one(sql)
    if not isinstance(statement, ast.SelectStmt):
        raise UnsafeSQL("Only a SELECT query is allowed.")
    _check_nodes(statement)
    return RawStream()(statement)


def check_fix(kind: str, sql: str) -> Fix:
    """Return the fix, normalised, if it is safe to test. An index gets a name made from its definition."""
    if kind == "rewrite":
        return Fix("rewrite", check_query(sql))
    if kind != "index":
        raise UnsafeSQL("The kind of fix must be 'index' or 'rewrite'.")

    index = _parse_one(sql)
    if not isinstance(index, ast.IndexStmt):
        raise UnsafeSQL("An index fix must be a CREATE INDEX statement.")
    if index.concurrent:
        raise UnsafeSQL("Leave out CONCURRENTLY.")
    if index.unique:
        raise UnsafeSQL("UNIQUE indexes are not allowed: they change which data the table accepts.")
    if index.tableSpace or index.options:
        raise UnsafeSQL("TABLESPACE and WITH options are not allowed.")
    if index.accessMethod not in INDEX_METHODS:
        raise UnsafeSQL(f"Index method {index.accessMethod} is not allowed.")
    _check_nodes(index)

    index.relation.schemaname = None
    index.idxname, index.if_not_exists = None, False
    definition = RawStream()(index)
    index.idxname = f"qp_{index.relation.relname[:30]}_{hashlib.sha256(definition.encode()).hexdigest()[:10]}"
    index.if_not_exists = True
    return Fix("index", RawStream()(index))


def _parse_one(sql: str):
    try:
        statements = parse_sql(sql)
    except ParseError as error:
        raise UnsafeSQL(f"PostgreSQL cannot parse this: {error.args[0]}") from error
    if len(statements) != 1:
        raise UnsafeSQL("Send exactly one statement.")
    return statements[0].stmt


def _check_nodes(statement) -> None:
    _Checker()(statement)


class _Checker(Visitor):
    def visit(self, ancestors, node):
        if type(node).__name__.endswith("Stmt") and not isinstance(node, (ast.SelectStmt, ast.IndexStmt)):
            raise UnsafeSQL("Only SELECT is allowed, also inside WITH.")

    def visit_SelectStmt(self, ancestors, node):
        if node.intoClause:
            raise UnsafeSQL("SELECT INTO is not allowed.")
        if node.lockingClause:
            raise UnsafeSQL("Row locks such as FOR UPDATE are not allowed.")

    def visit_RangeVar(self, ancestors, node):
        if node.catalogname or node.schemaname not in (None, "public"):
            raise UnsafeSQL(f"Tables in {node.schemaname} are not allowed.")
        if node.relname.startswith("pg_"):
            raise UnsafeSQL(f"System table {node.relname} is not allowed.")

    def visit_FuncCall(self, ancestors, node):
        *schema, name = [part.sval for part in node.funcname]
        if schema not in ([], ["pg_catalog"]):
            raise UnsafeSQL(f"Functions in {schema[0]} are not allowed.")
        if name not in ALLOWED_FUNCTIONS:
            raise UnsafeSQL(f"Function {name} is not allowed.")
