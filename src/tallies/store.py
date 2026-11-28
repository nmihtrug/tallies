"""A read-only, time-limited DuckDB store over the cleaned tables."""

from __future__ import annotations

import threading
from dataclasses import dataclass

import duckdb
import pandas as pd


class SQLError(Exception):
    pass


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]


class Store:
    def __init__(self, con: duckdb.DuckDBPyConnection, tables: list[str]):
        self._con = con
        self.tables = tables

    @classmethod
    def from_frames(cls, tables: dict[str, pd.DataFrame]) -> "Store":
        con = duckdb.connect(":memory:")
        for i, (name, df) in enumerate(tables.items()):
            tmp = f"__frame_{i}"
            con.register(tmp, df)
            quoted = '"' + name.replace('"', '""') + '"'
            con.execute(f"CREATE TABLE {quoted} AS SELECT * FROM {tmp}")
            con.unregister(tmp)
        con.execute("SET enable_external_access = false")
        con.execute("SET lock_configuration = true")
        return cls(con, list(tables))

    def _check(self, sql: str) -> None:
        try:
            stmts = self._con.extract_statements(sql)
        except duckdb.Error as e:
            raise SQLError(f"cannot parse SQL: {e}") from e
        if len(stmts) != 1:
            raise SQLError("exactly one statement is allowed")
        if stmts[0].type != duckdb.StatementType.SELECT:
            raise SQLError(f"only SELECT/WITH queries are allowed, got {stmts[0].type.name}")

    def run(self, sql: str, params: list | None = None, timeout_s: float = 10.0, max_rows: int = 1000) -> QueryResult:
        self._check(sql)
        timer = threading.Timer(timeout_s, self._con.interrupt)
        timer.start()
        try:
            cur = self._con.execute(sql, params or [])
            rows = cur.fetchmany(max_rows)
            cols = [d[0] for d in cur.description]
        except duckdb.InterruptException as e:
            raise SQLError(f"timeout after {timeout_s:g}s") from e
        except duckdb.Error as e:
            if not timer.is_alive():
                raise SQLError(f"timeout after {timeout_s:g}s") from e
            raise SQLError(str(e).splitlines()[0]) from e
        finally:
            timer.cancel()
        return QueryResult(cols, [tuple(r) for r in rows])
