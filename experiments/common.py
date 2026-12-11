"""Shared helpers for the Phase 4 microbenchmarks."""
import json, os, platform, time
from src.table_ops import partition_stats, prepare_workdir, recover_table, rewrite_partition

SCRATCH = os.path.join("data", "scratch")


def fresh_table(cfg, name):
    """Pristine copy of the snapshot in data/scratch/<name>/table (the snapshot itself is never touched)."""
    table = prepare_workdir(cfg["data"]["snapshot"], os.path.join(SCRATCH, name))
    recover_table(table)
    return table


def set_files(spark, table, partitions, f):
    """Rewrite each partition to exactly f files."""
    for p in partitions:
        rewrite_partition(spark, table, p, k=f, shuffle=True)
    st = partition_stats(table).set_index("partition")
    bad = [p for p in partitions if st.n_files[p] != f]
    assert not bad, f"{bad[:3]} do not have {f} files"
    return st


def median_partitions(table, n):
    """The n partitions whose byte size is closest to the median."""
    st = partition_stats(table)
    med = st.bytes.median()
    return list(st.assign(d=(st.bytes - med).abs()).nsmallest(n, "d").sort_values("partition").partition)


def write_meta(path, **extra):
    meta = {"machine": platform.node(), "started": time.strftime("%Y-%m-%d %H:%M:%S"), **extra}
    with open(path, "w") as f:
        json.dump(meta, f, indent=2)
