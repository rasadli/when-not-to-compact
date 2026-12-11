import os
import pytest
from conftest import make_synthetic
from src.table_ops import write_fragmented
from src.queries import run_query
from src.eventlog import EventLog, FIELDS


@pytest.fixture(scope="module")
def table(spark, tmp_path_factory):
    t = str(tmp_path_factory.mktemp("q") / "t")
    write_fragmented(make_synthetic(spark, days=3, rows_per_day=2000), t, rows_per_file=250, mode="overwrite")
    return t


def test_filter_matches_pandas(spark, table):
    pdf = make_synthetic(spark, days=3, rows_per_day=2000).toPandas()
    pdf = pdf[(pdf.pickup_date.astype(str) == "2024-01-02") & (pdf.trip_distance > 5)]
    (avg, cnt), = run_query(spark, table, {"qtype": "filter", "partitions": ["2024-01-02"]})
    assert cnt == len(pdf) and avg == pytest.approx(pdf.fare_amount.mean())


def test_count_and_full_scan(spark, table):
    assert run_query(spark, table, {"qtype": "count", "partitions": ["2024-01-01", "2024-01-03"]}) == 4000
    rows = run_query(spark, table, {"qtype": "full_scan", "partitions": []})
    assert len(rows) == 4 and sum(r[1] for r in rows) > 0


def test_eventlog_schema(tmp_path):
    import pandas as pd
    path = str(tmp_path / "events.csv")
    with EventLog(path, {"run_id": "r", "scenario": "stable", "method": "m", "budget_frac": 0.25, "seed": 1}) as log:
        log.write(cycle=0, event="query", qid=0, qtype="filter", partitions="2024-01-01", seconds=0.1)
        log.write(cycle=0, event="cycle_end", seconds=1.0, budget_available=2.0, debt=0.0)
        with pytest.raises(KeyError):
            log.write(cycle=0, event="query", not_a_column=1)
    df = pd.read_csv(path)
    assert list(df.columns) == FIELDS and len(df) == 2
