"""Task 3.3: timing helper and (unlogged) warm-up."""
import time
from src.queries import run_query


def timed(fn, *args):
    t0 = time.perf_counter()
    fn(*args)
    return time.perf_counter() - t0


def warm_up(spark, table, dates):
    """Run each query type twice before cycle 0 and do NOT log it (removes JVM/JIT start-up)."""
    for _ in range(2):
        for q in ({"qtype": "filter", "partitions": [dates[0]]},
                  {"qtype": "count", "partitions": dates[:2]},
                  {"qtype": "full_scan", "partitions": []}):
            run_query(spark, table, q)
