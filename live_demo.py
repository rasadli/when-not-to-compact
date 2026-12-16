"""Live demo for the presentation: the project's own code on a small table, in three steps.

Run from the repository folder, with the same Python environment as the experiments:

    Windows:  .venv\\Scripts\\python.exe demo\\live_demo.py
    Mac:      .venv/bin/python demo/live_demo.py

Options:  --replay   show the last recorded run again (backup, needs no Spark)
          --auto     do not wait for Enter (for a quick test)

It writes only to data/live_demo/. The experiment data and results are never changed.
"""
import json, math, os, shutil, statistics, sys, time
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = next((p for p in HERE.parents if (p / "src" / "table_ops.py").exists()), None)
if ROOT is None:
    sys.exit("Put this file in the demo/ folder of the when-not-to-compact repository.")
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

WORK = Path("data/live_demo")               # relative to the repository, like all paths in the project
TABLE = "data/live_demo/table"
RECORD = HERE.parent / "last_run.json"
DATES = [f"2024-02-{d}" for d in range(20, 30)]
HOT = ["2024-02-24", "2024-02-29"]          # the dates that the recent queries read most
NEARLY_CLEAN = ["2024-02-21", "2024-02-22", "2024-02-26"]   # few small files: probably not worth compacting
MANY, FEW = 200, 20                         # files per date
BUDGET = 2.0                                # seconds (the experiments used 0.93 s; here the files are more numerous)

os.system("")                               # switches on colours in the Windows console
Y, K, G, D, R, B = "\033[93m", "\033[7m", "\033[92m", "\033[90m", "\033[0m", "\033[1m"
AUTO, REPLAY = "--auto" in sys.argv, "--replay" in sys.argv


def line(text=""):
    print(text, flush=True)


def title(text):
    line(f"\n{Y}{B}{'=' * 74}\n  {text}\n{'=' * 74}{R}")


def wait(text):
    if AUTO:
        line(f"\n{D}[{text}]{R}")
    else:
        input(f"\n{K}  Press Enter: {text}  {R} ")


def bar(value, top, width=34):
    return "#" * max(1, round(width * value / top))


def show_table(files):
    top = max(MANY, max(files.values()))
    for d in DATES:
        line(f"  {d}{' *' if d in HOT else '  '} {files[d]:>4} files  {Y}{bar(files[d], top)}{R}")
    line(f"  {B}Total: {sum(files.values())} files{R}        * = hot date, read most often")


def show_times(rows):
    top = max(s for _, s in rows)
    for name, s in rows:
        line(f"  {name:<34}{B}{s:6.2f} s{R}  {Y}{bar(s, top, 26)}{R}")


def show_decisions(dec):
    line(f"  {'date':<13}{'files':>5}{'saving':>10}{'cost':>9}   decision")
    words = {"fits_budget": f"{G}{B}COMPACT{R}", "over_budget": "wait, over budget",
             "not_worth_it": f"{D}skip, not worth it{R}"}
    for d in dec:
        line(f"  {d['partition']}{' *' if d['partition'] in HOT else '  '}{d['files']:>6}{d['benefit']:>8.2f} s"
             f"{d['cost']:>7.2f} s   {words[d['reason']]}")


def step1(rec):
    title("1. The table: many small files")
    show_table(rec["files_0"])
    line()
    show_times([(f"Filter on {HOT[1]}", rec["filter_0"]), ("Full scan of all dates", rec["scan_0"])])


def step2a(rec):
    title(f"2. Our policy decides, with a budget of {BUDGET:.1f} s")
    show_decisions(rec["decisions"])


def step2b(rec):
    chosen = [d["partition"] for d in rec["decisions"] if d["reason"] == "fits_budget"]
    line(f"\n  Compacted {len(chosen)} of {len(DATES)} dates in {B}{rec['policy_s']:.2f} s{R}\n")
    show_times([("Filter before", rec["filter_0"]), ("Filter now", rec["filter_1"]),
                ("Full scan before", rec["scan_0"]), ("Full scan now", rec["scan_1"])])
    line(f"\n  Filter on a hot date: {G}{B}{rec['filter_0'] / rec['filter_1']:.1f}x faster{R}."
         f"  Full scan: {rec['scan_0'] / rec['scan_1']:.1f}x.")


def step3(rec):
    title("3. No budget: compact everything")
    line(f"  {sum(rec['files_1'].values())} files -> {sum(rec['files_2'].values())} files, "
         f"another {B}{rec['rest_s']:.2f} s{R} of compaction\n")
    show_times([("Full scan at the start", rec["scan_0"]), ("Full scan after our policy", rec["scan_1"]),
                ("Full scan, everything compacted", rec["scan_2"])])
    line(f"\n  Full scan: {G}{B}{rec['scan_0'] / rec['scan_2']:.1f}x faster{R}, "
         f"but {(rec['policy_s'] + rec['rest_s']) / rec['policy_s']:.1f}x the compaction time.\n")


def replay():
    if not RECORD.exists():
        sys.exit("No recorded run yet. Run the demo once without --replay first.")
    rec = json.loads(RECORD.read_text())
    line(f"\n{K}  RECORDED RUN from {rec['when']} on {rec['machine']}  {R}")
    wait("show the table")
    step1(rec)
    wait("let the policy decide")
    step2a(rec)
    step2b(rec)
    wait("compact everything")
    step3(rec)


def build_table(spark, T, F):
    """Ten dates of trips, written as many small files on purpose."""
    shutil.rmtree(WORK, ignore_errors=True)
    snap = "data/snapshots/initial"
    if os.path.isdir(snap):
        source = "NYC taxi trips from the project's snapshot"
        df = spark.read.parquet(snap).where(F.col("pickup_date").cast("string").isin(DATES))
        df = df.withColumn("pickup_date", F.col("pickup_date").cast("string"))
    else:
        source = "generated trips (the taxi snapshot is not on this computer)"
        df = (spark.range(len(DATES) * 70000)
              .withColumn("pickup_date", F.expr(f"cast(date_add(date'{DATES[0]}', cast(id % {len(DATES)} as int)) as string)"))
              .withColumn("trip_distance", F.round(F.rand(1) * 12, 2)).withColumn("fare_amount", F.round(F.rand(2) * 60, 2))
              .withColumn("tip_amount", F.round(F.rand(3) * 9, 2)).withColumn("total_amount", F.round(F.rand(4) * 75, 2))
              .withColumn("payment_type", (F.rand(5) * 4 + 1).cast("int")).drop("id"))
    df = df.cache()
    rows = {r["pickup_date"]: r["count"] for r in df.groupBy("pickup_date").count().collect()}
    typical = sorted(rows.values())[len(rows) // 2]
    for dates, n in ((NEARLY_CLEAN, FEW), ([d for d in DATES if d not in NEARLY_CLEAN], MANY)):
        T.write_fragmented(df.where(F.col("pickup_date").isin(dates)), TABLE, math.ceil(typical / n))
    df.unpersist()
    return source


def recent_queries():
    """Four cycles of 20 queries with the project's mix: 10 filters, 7 counts, 3 full scans, mostly on the hot dates."""
    others = [d for d in DATES if d not in HOT]
    cycles = []
    for c in range(4):
        q = [{"qtype": "filter", "partitions": [HOT[i % 2]]} for i in range(9)]
        q += [{"qtype": "filter", "partitions": [others[c]]}]
        q += [{"qtype": "count", "partitions": [HOT[(i + 1) % 2]]} for i in range(6)]
        q += [{"qtype": "count", "partitions": [others[c + 4]]}]
        q += [{"qtype": "full_scan", "partitions": []} for _ in range(3)]
        cycles.append(q)
    return cycles


def live():
    line(f"{D}Preparing: starting Spark and writing small files. This can take a minute or two.{R}")
    from src.config import load_config
    from src.cost_model import CostModel
    from src.policies import make_policy
    from src.spark_session import get_spark
    from src import queries as Q, table_ops as T
    from pyspark.sql import functions as F
    import platform

    cfg = load_config("configs/base.yaml")
    cm = CostModel.load(cfg["cost_model"])
    spark = get_spark("live_demo", cores=cfg["spark"]["cores"], driver_mem=cfg["spark"]["driver_mem"])
    spark.sparkContext.setLogLevel("ERROR")
    source = build_table(spark, T, F)

    def timed(fn, *args, reps=1):
        secs = []
        for _ in range(reps):
            t0 = time.perf_counter()
            fn(spark, TABLE, *args)
            secs.append(time.perf_counter() - t0)
        return statistics.median(secs)

    def files():
        st = T.partition_stats(TABLE)
        return dict(zip(st.partition, (int(n) for n in st.n_files)))

    for _ in range(3):                       # warm-up, as in the experiments
        Q.q_filter(spark, TABLE, HOT[0])
        Q.q_full_scan(spark, TABLE)
    rec = {"when": time.strftime("%d %b %Y, %H:%M"), "machine": platform.node(), "source": source}
    line(f"{G}{B}Ready.{R} Data: {source}")

    wait("show the table and run two queries")
    rec["files_0"] = files()
    rec["filter_0"] = timed(Q.q_filter, HOT[1], reps=3)
    rec["scan_0"] = timed(Q.q_full_scan)
    step1(rec)

    wait("let our policy decide and compact")
    policy = make_policy("ours", cfg, cm)    # the same policy and parameters as in the 40 runs
    for cycle in recent_queries():
        policy.observe(cycle)
    chosen = policy.select(T.partition_stats(TABLE), BUDGET)
    order = {"fits_budget": 0, "over_budget": 1, "not_worth_it": 2}
    rec["decisions"] = sorted(({"partition": d["partition"], "reason": d["reason"], "benefit": d["benefit"],
                                "cost": d["cost"], "files": rec["files_0"][d["partition"]]} for d in policy.decisions),
                              key=lambda d: (order[d["reason"]], d["partition"]))
    step2a(rec)
    rec["policy_s"] = sum(T.compact_partition(spark, TABLE, p)["seconds"] for p in chosen)
    rec["files_1"] = files()
    rec["filter_1"] = timed(Q.q_filter, HOT[1], reps=3)
    rec["scan_1"] = timed(Q.q_full_scan)
    step2b(rec)

    wait("compact everything")
    line(f"{D}  Compacting the other dates ...{R}")
    rec["rest_s"] = sum(T.compact_partition(spark, TABLE, p)["seconds"] for p in DATES if p not in chosen)
    rec["files_2"] = files()
    rec["scan_2"] = timed(Q.q_full_scan)
    step3(rec)
    RECORD.write_text(json.dumps(rec, indent=1))
    spark.stop()
    shutil.rmtree(WORK, ignore_errors=True)


if __name__ == "__main__":
    replay() if REPLAY else live()
