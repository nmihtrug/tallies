import pandas as pd
import pytest

from tallies.store import SQLError, Store


@pytest.fixture
def store():
    return Store.from_frames({"t": pd.DataFrame({"a": [1, 2, 3], "Thành tiền": [10.0, 20.0, 30.0]})})


def test_select(store):
    assert store.run("SELECT 1").rows == [(1,)]
    r = store.run('SELECT sum("Thành tiền") AS s FROM t WHERE a >= ?', [2])
    assert r.columns == ["s"] and r.rows == [(50.0,)]


@pytest.mark.parametrize("sql", [
    "DROP TABLE t",
    "SELECT 1; DROP TABLE t",
    "SELECT * FROM read_csv('x.csv')",
    "COPY t TO 'x.csv'",
    "INSERT INTO t VALUES (1, 2)",
])
def test_rejects_non_readonly(store, sql):
    with pytest.raises(SQLError):
        store.run(sql)


def test_with_cte_allowed(store):
    assert store.run("WITH x AS (SELECT a FROM t) SELECT count(*) FROM x").rows == [(3,)]


def test_timeout(store):
    with pytest.raises(SQLError, match="timeout"):
        store.run("SELECT count(*) FROM range(1000000000000) a", timeout_s=0.5)


def test_max_rows(store):
    assert len(store.run("SELECT * FROM range(5000)", max_rows=100).rows) == 100


def test_bad_sql_is_sqlerror(store):
    with pytest.raises(SQLError):
        store.run("SELECT nope FROM t")
