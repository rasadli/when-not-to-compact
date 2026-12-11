import os, shutil
import pytest
from pyspark.sql import functions as F
from conftest import make_synthetic
from src.table_ops import (write_fragmented, partition_stats, compact_partition, rewrite_partition,
                           recover_table, ingest, part_dir, prepare_workdir)


def totals(spark, table):
    r = spark.read.parquet(table).agg(F.count("*"), F.sum("total_amount")).first()
    return r[0], r[1]


def per_date(spark, table):
    rows = spark.read.parquet(table).groupBy(F.col("pickup_date").cast("string").alias("d")).count().collect()
    return {r["d"]: r["count"] for r in rows}


def test_write_fragmented_file_counts(spark, tmp_path):
    table = str(tmp_path / "t")
    write_fragmented(make_synthetic(spark, days=1, rows_per_day=10_000), table, rows_per_file=500, mode="overwrite")
    st = partition_stats(table)
    assert list(st.n_files) == [20]
    on_disk = [f for f in os.listdir(part_dir(table, st.partition[0])) if f.endswith(".parquet")]
    assert len(on_disk) == 20


def test_compaction_preserves_data(spark, tmp_path):
    table = str(tmp_path / "t")
    write_fragmented(make_synthetic(spark), table, rows_per_file=50, mode="overwrite")
    before = partition_stats(table)
    assert len(before) == 3 and (before.n_files == 20).all()
    n0, s0 = totals(spark, table)
    res = compact_partition(spark, table, before.partition[0])
    assert res["n_after"] == 1 and not res["skipped"] and res["seconds"] > 0
    n1, s1 = totals(spark, table)
    assert n1 == n0 and s1 == pytest.approx(s0, rel=1e-9)
    assert os.listdir(os.path.join(table, "_trash")) == []
    assert os.listdir(os.path.join(table, "_tmp_compact")) == []
    after = partition_stats(table)
    assert list(after.n_files) == [1, 20, 20]
    again = compact_partition(spark, table, before.partition[0])
    assert again["skipped"] and again["seconds"] == 0.0


def test_rewrite_to_exactly_k_files(spark, tmp_path):
    table = str(tmp_path / "t")
    write_fragmented(make_synthetic(spark, days=1), table, rows_per_file=1000, mode="overwrite")
    p = partition_stats(table).partition[0]
    res = rewrite_partition(spark, table, p, k=8, shuffle=True)
    assert res["n_before"] == 1 and res["n_after"] == 8
    assert totals(spark, table)[0] == 1000


def test_ingest_only_target_dates(spark, tmp_path):
    table, hold = str(tmp_path / "t"), str(tmp_path / "hold")
    write_fragmented(make_synthetic(spark, days=5), table, rows_per_file=1000, mode="overwrite")
    (make_synthetic(spark, days=5, rows_per_day=300).withColumn("chunk_id", F.lit(0))
        .write.partitionBy("chunk_id").parquet(hold))
    before_files, before_rows = partition_stats(table).set_index("partition").n_files, per_date(spark, table)
    targets = ["2024-01-02", "2024-01-04"]
    n = ingest(spark, table, hold, cycle=0, target_dates=targets, rows_per_file=100)
    assert n == 600
    after_files, after_rows = partition_stats(table).set_index("partition").n_files, per_date(spark, table)
    for d in after_rows:
        if d in targets:
            assert after_rows[d] == before_rows[d] + 300 and after_files[d] == before_files[d] + 3
        else:
            assert after_rows[d] == before_rows[d] and after_files[d] == before_files[d]


def test_recover_after_crash_between_renames(spark, tmp_path):
    table = str(tmp_path / "t")
    write_fragmented(make_synthetic(spark), table, rows_per_file=100, mode="overwrite")
    n0 = totals(spark, table)[0]
    p = partition_stats(table).partition[1]
    os.makedirs(os.path.join(table, "_trash"))
    os.rename(part_dir(table, p), os.path.join(table, "_trash", f"{p}-deadbeef"))   # simulated crash
    os.makedirs(os.path.join(table, "_tmp_compact", f"{p}-cafebabe"))              # half-written leftover
    assert totals(spark, table)[0] < n0
    recover_table(table)
    assert totals(spark, table)[0] == n0
    assert os.listdir(os.path.join(table, "_trash")) == []
    assert not os.path.exists(os.path.join(table, "_tmp_compact"))


def test_prepare_workdir_leaves_snapshot_untouched(spark, tmp_path):
    snap = str(tmp_path / "snap")
    write_fragmented(make_synthetic(spark), snap, rows_per_file=100, mode="overwrite")
    before = partition_stats(snap)
    table = prepare_workdir(snap, str(tmp_path / "run"))
    compact_partition(spark, table, before.partition[0])
    assert partition_stats(snap).equals(before)
    assert partition_stats(table).n_files[0] == 1


def test_rename_retries_on_transient_lock(tmp_path, monkeypatch):
    import src.table_ops as t
    monkeypatch.setattr(t, "RETRY_WAITS", [0, 0, 0])
    calls = {"n": 0}
    real = os.rename

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError("locked")
        real(src, dst)

    monkeypatch.setattr(t.os, "rename", flaky)
    (tmp_path / "a").mkdir()
    t._rename(str(tmp_path / "a"), str(tmp_path / "b"))
    assert calls["n"] == 3 and (tmp_path / "b").exists()
