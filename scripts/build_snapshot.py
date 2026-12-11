"""Task 2.4: build the fragmented initial snapshot from data/staging/base (written once).

Usage: python -m scripts.build_snapshot [configs/base.yaml] [--force]
"""
import os, sys
from src.config import load_config
from src.spark_session import get_spark
from src.table_ops import build_snapshot

args = sys.argv[1:]
cfg = load_config(next((a for a in args if not a.startswith("--")), "configs/base.yaml"))
snap = cfg["data"]["snapshot"]
if os.path.exists(snap) and "--force" not in args:
    sys.exit(f"Refusing to overwrite {snap}: the snapshot is written once. Use --force to rebuild.")
spark = get_spark("build_snapshot", cfg["spark"]["cores"], cfg["spark"]["driver_mem"])
st = build_snapshot(spark, cfg["data"]["base"], snap, cfg["table"]["initial_rows_per_file"])
print("partitions:", len(st), "total files:", st.n_files.sum(), "median files:", st.n_files.median(),
      "total MB:", round(st.bytes.sum() / 2**20, 1))
spark.stop()
