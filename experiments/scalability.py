"""Supplementary (exploratory): single-machine scalability of the RQ1 microbenchmarks.

Reruns a reduced version of the RQ1 query and compaction microbenchmarks with Spark local[N] (N worker threads on
ONE machine). This measures single-machine parallelism, not distributed multi-machine scalability.

Usage:
  python -m experiments.scalability --cores 4                       # main snapshot (Jan-Feb 2024)
  python -m experiments.scalability --cores 4 --source data/large_snapshot --tag large --f-full 1 50
Outputs (results/supp/scalability/): <tag>_c<N>_queries.csv, <tag>_c<N>_compaction.csv, <tag>_c<N>_meta.json
"""
import argparse, csv, os, sys, time
from src.config import load_config
from src.spark_session import get_spark
from src.queries import run_query
from src.timing import timed
from src.table_ops import partition_stats, prepare_workdir, recover_table, rewrite_partition, compact_partition
from experiments.common import SCRATCH, set_files, median_partitions, write_meta

OUT = "results/supp/scalability"
QCOLS = ["cores", "qtype", "partition", "files_per_partition", "total_files_read", "bytes_read", "rep", "seconds"]
CCOLS = ["cores", "partition", "n_files", "bytes", "rep", "seconds", "n_after"]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cores", type=int, required=True)
    ap.add_argument("--config", default="configs/base.yaml")
    ap.add_argument("--source", default=None, help="table to copy (default: the config's snapshot)")
    ap.add_argument("--tag", default="main")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--f-part", type=int, nargs="+", default=[1, 50, 200])
    ap.add_argument("--f-full", type=int, nargs="+", default=[1, 50, 200])
    ap.add_argument("--f-compact", type=int, nargs="+", default=[10, 100, 400])
    a = ap.parse_args(argv)

    cfg = load_config(a.config)
    os.makedirs(OUT, exist_ok=True)
    stem = f"{OUT}/{a.tag}_c{a.cores}"
    source = a.source or cfg["data"]["snapshot"]
    spark = get_spark(f"scalability_{a.tag}_c{a.cores}", a.cores, cfg["spark"]["driver_mem"])
    table = prepare_workdir(source, os.path.join(SCRATCH, f"scal_{a.tag}"))
    recover_table(table)
    st0 = partition_stats(table)
    write_meta(f"{stem}_meta.json", cores=a.cores, tag=a.tag, source=source, reps=a.reps, f_part=a.f_part,
               f_full=a.f_full, f_compact=a.f_compact, driver_mem=cfg["spark"]["driver_mem"],
               n_partitions=len(st0), n_files_initial=int(st0.n_files.sum()), bytes_initial=int(st0.bytes.sum()))
    parts = median_partitions(table, 3)
    print(f"local[{a.cores}] {a.tag}: {len(st0)} partitions, {int(st0.bytes.sum()) / 2**20:.1f} MB; "
          f"single-partition queries on {parts}", flush=True)
    t0 = time.time()

    with open(f"{stem}_queries.csv", "w", newline="") as fq:
        w = csv.DictWriter(fq, QCOLS); w.writeheader()
        for f in a.f_part:
            st = set_files(spark, table, parts, f)
            for p in parts:
                for qtype in ("filter", "count"):
                    q = {"qtype": qtype, "partitions": [p]}
                    run_query(spark, table, q)                                   # untimed warm-up
                    for rep in range(a.reps):
                        w.writerow({"cores": a.cores, "qtype": qtype, "partition": p, "files_per_partition": f,
                                    "total_files_read": f, "bytes_read": int(st.bytes[p]), "rep": rep,
                                    "seconds": timed(run_query, spark, table, q)})
            fq.flush()
            print(f"  single-partition f={f} ({time.time() - t0:.0f}s)", flush=True)
        all_parts = list(st0.partition)
        for f in a.f_full:
            st = set_files(spark, table, all_parts, f)
            q = {"qtype": "full_scan", "partitions": []}
            run_query(spark, table, q)
            for rep in range(a.reps):
                w.writerow({"cores": a.cores, "qtype": "full_scan", "partition": "ALL", "files_per_partition": f,
                            "total_files_read": f * len(all_parts), "bytes_read": int(st.bytes.sum()), "rep": rep,
                            "seconds": timed(run_query, spark, table, q)})
            fq.flush()
            print(f"  full scan f={f} ({time.time() - t0:.0f}s)", flush=True)

    target = cfg["table"]["target_file_mb"] * 1024 * 1024
    p = parts[1]
    with open(f"{stem}_compaction.csv", "w", newline="") as fc:
        w = csv.DictWriter(fc, CCOLS); w.writeheader()
        rewrite_partition(spark, table, p, k=10, shuffle=True)                  # untimed warm-up
        compact_partition(spark, table, p, target)
        for f in a.f_compact:
            for rep in range(a.reps):
                rewrite_partition(spark, table, p, k=f, shuffle=True)
                r = compact_partition(spark, table, p, target)
                assert not r["skipped"] and r["n_after"] == 1 and r["n_before"] == f, r
                w.writerow({"cores": a.cores, "partition": p, "n_files": r["n_before"], "bytes": r["bytes"],
                            "rep": rep, "seconds": r["seconds"], "n_after": r["n_after"]})
            fc.flush()
        print(f"  compaction ({time.time() - t0:.0f}s)", flush=True)
    spark.stop()
    from src.table_ops import RETRIES
    print(f"local[{a.cores}] {a.tag} total {time.time() - t0:.0f}s; file-lock retries: {RETRIES}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
