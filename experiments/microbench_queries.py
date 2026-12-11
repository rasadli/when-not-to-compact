"""Task 4.1 (+ the multi-partition check of 4.4): query cost vs number of files.

Usage: python -m experiments.microbench_queries [configs/base.yaml]
Outputs: results/microbench/query_costs.csv, count_multi.csv, query_meta.json
"""
import csv, os, sys, time
from src.config import load_config
from src.spark_session import get_spark
from src.queries import run_query
from src.timing import timed
from src.table_ops import partition_stats
from experiments.common import fresh_table, set_files, median_partitions, write_meta

F_PART = [1, 5, 10, 25, 50, 100, 200, 400]     # filter / count: files per partition (6 partitions)
F_FULL = [1, 10, 50, 100, 200]                  # full scan: files per partition, all 60 partitions
F_MULTI = [1, 50, 200]                          # 4.4: count over 2 and 3 partitions
REPS = 5
OUT = "results/microbench"
COLS = ["qtype", "partition", "files_per_partition", "total_files_read", "bytes_read", "rep", "seconds"]


def main(cfg_path="configs/base.yaml"):
    cfg = load_config(cfg_path)
    os.makedirs(OUT, exist_ok=True)
    spark = get_spark("microbench_queries", cfg["spark"]["cores"], cfg["spark"]["driver_mem"])
    write_meta(f"{OUT}/query_meta.json", f_part=F_PART, f_full=F_FULL, f_multi=F_MULTI, reps=REPS,
               spark_cores=cfg["spark"]["cores"], driver_mem=cfg["spark"]["driver_mem"])
    table = fresh_table(cfg, "mb_queries")
    parts = median_partitions(table, 6)
    print("partitions:", parts, flush=True)
    t_start = time.time()

    with open(f"{OUT}/query_costs.csv", "w", newline="") as fq, open(f"{OUT}/count_multi.csv", "w", newline="") as fm:
        wq, wm = csv.DictWriter(fq, COLS), csv.DictWriter(fm, COLS)
        wq.writeheader(); wm.writeheader()

        # ---- filter and count on single partitions
        for f in F_PART:
            st = set_files(spark, table, parts, f)
            for p in parts:
                for qtype in ("filter", "count"):
                    q = {"qtype": qtype, "partitions": [p]}
                    run_query(spark, table, q)                       # untimed warm-up
                    for rep in range(REPS):
                        wq.writerow({"qtype": qtype, "partition": p, "files_per_partition": f,
                                     "total_files_read": f, "bytes_read": int(st.bytes[p]), "rep": rep,
                                     "seconds": timed(run_query, spark, table, q)})
            # ---- 4.4: multi-partition counts (not used for fitting)
            if f in F_MULTI:
                for k in (2, 3):
                    for i in range(0, 6, k):
                        ps = parts[i:i + k]
                        if len(ps) < k:
                            continue
                        q = {"qtype": "count", "partitions": ps}
                        run_query(spark, table, q)
                        for rep in range(REPS):
                            wm.writerow({"qtype": f"count_{k}", "partition": ";".join(ps), "files_per_partition": f,
                                         "total_files_read": f * k, "bytes_read": int(st.bytes[ps].sum()),
                                         "rep": rep, "seconds": timed(run_query, spark, table, q)})
            fq.flush(); fm.flush()
            print(f"single-partition f={f} done ({time.time() - t_start:.0f}s)", flush=True)

        # ---- full scans: every partition at the same f
        all_parts = list(partition_stats(table).partition)
        for f in F_FULL:
            st = set_files(spark, table, all_parts, f)
            q = {"qtype": "full_scan", "partitions": []}
            run_query(spark, table, q)
            for rep in range(REPS):
                wq.writerow({"qtype": "full_scan", "partition": "ALL", "files_per_partition": f,
                             "total_files_read": f * len(all_parts), "bytes_read": int(st.bytes.sum()),
                             "rep": rep, "seconds": timed(run_query, spark, table, q)})
            fq.flush()
            print(f"full scan f={f} done ({time.time() - t_start:.0f}s)", flush=True)
    spark.stop()
    from src.table_ops import RETRIES
    print(f"total {time.time() - t_start:.0f}s; file-lock retries: {RETRIES}")


if __name__ == "__main__":
    main(*sys.argv[1:])
