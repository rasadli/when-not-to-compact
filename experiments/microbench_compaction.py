"""Task 4.2: compaction cost vs number of files and bytes.

Usage: python -m experiments.microbench_compaction [configs/base.yaml]
Output: results/microbench/compaction_costs.csv, compaction_meta.json
"""
import csv, os, sys, time
from src.config import load_config
from src.spark_session import get_spark
from src.table_ops import partition_stats, rewrite_partition, compact_partition, TARGET_BYTES
from experiments.common import fresh_table, write_meta

F_VALUES = [10, 50, 100, 200, 400]
REPS = 5
OUT = "results/microbench"


def main(cfg_path="configs/base.yaml"):
    cfg = load_config(cfg_path)
    os.makedirs(OUT, exist_ok=True)
    spark = get_spark("microbench_compaction", cfg["spark"]["cores"], cfg["spark"]["driver_mem"])
    target = cfg["table"]["target_file_mb"] * 1024 * 1024
    write_meta(f"{OUT}/compaction_meta.json", f_values=F_VALUES, reps=REPS, target_bytes=target)
    table = fresh_table(cfg, "mb_compaction")
    st = partition_stats(table).sort_values("bytes").reset_index(drop=True)
    picks = {"smallest": st.partition.iloc[0], "median": st.partition.iloc[len(st) // 2],
             "largest": st.partition.iloc[-1]}
    print("partitions:", picks, flush=True)
    t_start = time.time()
    with open(f"{OUT}/compaction_costs.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, ["size_class", "partition", "n_files", "bytes", "rep", "seconds", "n_after"])
        w.writeheader()
        # one untimed compaction first, so JVM start-up does not land in the first measurement
        rewrite_partition(spark, table, picks["median"], k=10, shuffle=True)
        compact_partition(spark, table, picks["median"], target)
        for f in F_VALUES:
            for size_class, p in picks.items():
                for rep in range(REPS):
                    rewrite_partition(spark, table, p, k=f, shuffle=True)       # fragment (untimed)
                    r = compact_partition(spark, table, p, target)
                    assert not r["skipped"] and r["n_after"] == 1 and r["n_before"] == f, r
                    w.writerow({"size_class": size_class, "partition": p, "n_files": r["n_before"],
                                "bytes": r["bytes"], "rep": rep, "seconds": r["seconds"], "n_after": r["n_after"]})
            fh.flush()
            print(f"f={f} done ({time.time() - t_start:.0f}s)", flush=True)
    spark.stop()
    from src.table_ops import RETRIES
    print(f"total {time.time() - t_start:.0f}s; file-lock retries: {RETRIES}")


if __name__ == "__main__":
    main(*sys.argv[1:])
