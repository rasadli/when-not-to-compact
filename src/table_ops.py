"""Phase 2: everything that touches the Parquet table on disk.

Partition statistics (2.1), the small-file writer (2.2), safe compaction (2.3),
the fragmented initial snapshot (2.4) and per-cycle ingestion (2.5).
"""
import math, os, shutil, time, uuid
import pandas as pd
import pyarrow.parquet as pq
from pyspark.sql import functions as F

MB = 1024 * 1024
TARGET_BYTES = 128 * MB
PART_COL = "pickup_date"


def part_dir(table_path, partition):
    return os.path.join(table_path, f"{PART_COL}={partition}")


# ---------------------------------------------------------------- 2.1 stats
def partition_stats(table_path):
    """Files and bytes per partition, read from the file system (no Spark job)."""
    rows = []
    for entry in os.scandir(table_path):
        if not entry.is_dir() or entry.name.startswith(("_", ".")):
            continue
        n, size = 0, 0
        for f in os.scandir(entry.path):
            if f.name.endswith(".parquet"):
                n += 1
                size += f.stat().st_size
        rows.append({"partition": entry.name.split("=", 1)[1], "n_files": n, "bytes": size})
    return pd.DataFrame(rows, columns=["partition", "n_files", "bytes"]).sort_values("partition").reset_index(drop=True)


# ---------------------------------------------------------------- 2.2 writer
def write_fragmented(df, table_path, rows_per_file, mode="append"):
    """Each date goes to one task; maxRecordsPerFile then gives ceil(rows / rows_per_file) files per date."""
    (df.repartition(PART_COL)
       .write.mode(mode)
       .option("maxRecordsPerFile", rows_per_file)
       .partitionBy(PART_COL)
       .parquet(table_path))


# ---------------------------------------------------------------- 2.3 compaction
RETRY_WAITS = [0.05, 0.1, 0.2, 0.4, 0.8, 1.0, 1.0, 2.0, 2.0, 4.0]   # ~11.5 s in total
RETRIES = {"count": 0, "seconds": 0.0}                              # diagnostics: how often Windows interfered


def _retry(fn, *args):
    """On Windows, antivirus or the search indexer can briefly lock freshly written files, so a rename
    or delete fails with PermissionError. Retry with backoff; the waiting stays inside the timed region,
    which every method pays equally."""
    for wait in RETRY_WAITS:
        try:
            return fn(*args)
        except PermissionError:
            RETRIES["count"] += 1
            RETRIES["seconds"] += wait
            time.sleep(wait)
    return fn(*args)


def _rename(src, dst):
    _retry(os.rename, src, dst)


def _rmtree(path):
    _retry(shutil.rmtree, path)


def footer_rows(paths):
    # read_metadata opens and closes the file; an open handle would block the folder rename on Windows
    return sum(pq.read_metadata(p).num_rows for p in paths)


def rewrite_partition(spark, table_path, partition, k, shuffle=False):
    """Rewrite one partition folder into k files. Returns timing and before/after stats."""
    pdir = part_dir(table_path, partition)
    files = [f for f in os.scandir(pdir) if f.name.endswith(".parquet")]
    n_before, nbytes = len(files), sum(f.stat().st_size for f in files)
    tag = f"{partition}-{uuid.uuid4().hex[:8]}"
    tmp_dir = os.path.join(table_path, "_tmp_compact", tag)
    trash_dir = os.path.join(table_path, "_trash", tag)

    t0 = time.perf_counter()
    df = spark.read.parquet(pdir)                 # files hold no pickup_date column: correct
    df = df.repartition(k) if shuffle else df.coalesce(k)
    df.write.mode("overwrite").parquet(tmp_dir)
    old_rows = footer_rows(f.path for f in files)
    new_rows = footer_rows(os.path.join(tmp_dir, n) for n in os.listdir(tmp_dir) if n.endswith(".parquet"))
    if new_rows != old_rows:
        _rmtree(tmp_dir)
        raise RuntimeError(f"{partition}: rewrite has {new_rows} rows, original {old_rows}")
    # sequential replacement (not atomic); recover_table() repairs a crash between the renames
    os.makedirs(os.path.dirname(trash_dir), exist_ok=True)
    _rename(pdir, trash_dir)
    _rename(tmp_dir, pdir)
    _rmtree(trash_dir)
    seconds = time.perf_counter() - t0

    n_after = sum(1 for f in os.scandir(pdir) if f.name.endswith(".parquet"))
    return {"partition": partition, "seconds": seconds, "n_before": n_before,
            "n_after": n_after, "bytes": nbytes, "skipped": False}


def target_files(nbytes, target_bytes=TARGET_BYTES):
    return max(1, math.ceil(nbytes / target_bytes))


def compact_partition(spark, table_path, partition, target_bytes=TARGET_BYTES):
    pdir = part_dir(table_path, partition)
    files = [f for f in os.scandir(pdir) if f.name.endswith(".parquet")]
    nbytes = sum(f.stat().st_size for f in files)
    k = target_files(nbytes, target_bytes)
    if len(files) <= k:
        return {"partition": partition, "seconds": 0.0, "n_before": len(files),
                "n_after": len(files), "bytes": nbytes, "skipped": True}
    return rewrite_partition(spark, table_path, partition, k, shuffle=False)


def recover_table(table_path):
    """Repair a table left mid-replacement by a crash; remove leftovers."""
    trash_root = os.path.join(table_path, "_trash")
    if os.path.isdir(trash_root):
        for name in os.listdir(trash_root):
            partition = name.rsplit("-", 1)[0]          # tag = "<YYYY-MM-DD>-<8 hex>"
            pdir, old = part_dir(table_path, partition), os.path.join(trash_root, name)
            if not os.path.exists(pdir):
                _rename(old, pdir)                      # crash between renames: put original back
            else:
                _rmtree(old)                            # replacement had completed
    shutil.rmtree(os.path.join(table_path, "_tmp_compact"), ignore_errors=True)


# ---------------------------------------------------------------- 2.4 snapshot
def build_snapshot(spark, base_path, snapshot_path, rows_per_file):
    base = spark.read.parquet(base_path)
    write_fragmented(base, snapshot_path, rows_per_file, mode="overwrite")
    st = partition_stats(snapshot_path)
    print(st[["n_files", "bytes"]].describe())
    assert spark.read.parquet(snapshot_path).count() == base.count()
    return st


def prepare_workdir(snapshot_path, run_dir):
    """Every run starts from its own pristine copy; the snapshot itself is never modified."""
    table = os.path.join(run_dir, "table")
    if os.path.exists(table):
        shutil.rmtree(table)
    shutil.copytree(snapshot_path, table)
    return table


# ---------------------------------------------------------------- 2.5 ingestion
def ingest(spark, table_path, holdout_path, cycle, target_dates, rows_per_file):
    """Append chunk `cycle` of the holdout pool, restricted to the target dates. Returns rows ingested."""
    chunk = (spark.read.parquet(f"{holdout_path}/chunk_id={cycle}")
                  .where(F.col(PART_COL).cast("string").isin(list(target_dates))))
    n = chunk.count()
    if n:
        write_fragmented(chunk, table_path, rows_per_file, mode="append")
    return n
