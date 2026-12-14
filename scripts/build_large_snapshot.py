"""Supplementary (exploratory): a larger table for one microbenchmark at local[4].

Cleans NYC TLC yellow taxi data for January-June 2024 with the same rules as the main table (src/prepare_data.py)
and writes it partitioned by pickup_date with the main snapshot's initial fragmentation (table.initial_rows_per_file).
The main experiment's data and snapshot are not touched.

Usage: python scripts/build_large_snapshot.py [--force]
Output: data/large_clean/, data/large_snapshot/ (+ results/supp/scalability/large_snapshot_stats.json)
"""
import json, os, shutil, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from src.config import load_config
from src.spark_session import get_spark
from src.prepare_data import build_clean
from src.table_ops import write_fragmented, partition_stats

CLEAN, SNAP = "data/large_clean", "data/large_snapshot"
MONTHS = [(2024, m) for m in range(1, 7)]

if __name__ == "__main__":
    cfg = load_config("configs/base.yaml")
    if os.path.exists(SNAP):
        if "--force" not in sys.argv:
            sys.exit(f"{SNAP} exists; use --force to rebuild")
        shutil.rmtree(SNAP)
    spark = get_spark("build_large_snapshot", cfg["spark"]["cores"], cfg["spark"]["driver_mem"])
    build_clean(spark, MONTHS, cfg["data"]["raw_dir"], CLEAN)
    df = spark.read.parquet(CLEAN)
    rows = df.count()
    write_fragmented(df, SNAP, cfg["table"]["initial_rows_per_file"], mode="overwrite")
    spark.stop()
    st = partition_stats(SNAP)
    stats = {"months": "2024-01..2024-06", "rows": rows, "partitions": len(st), "files": int(st.n_files.sum()),
             "median_files_per_partition": float(st.n_files.median()), "mb": round(st.bytes.sum() / 2**20, 1)}
    os.makedirs("results/supp/scalability", exist_ok=True)
    json.dump(stats, open("results/supp/scalability/large_snapshot_stats.json", "w"), indent=2)
    print(stats)
