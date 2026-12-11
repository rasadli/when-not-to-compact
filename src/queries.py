"""Task 3.1: the three query templates. Every call builds a fresh DataFrame and ends in an action; nothing is cached."""
from pyspark.sql import functions as F


def _read_parts(spark, table, dates):
    # Read only the needed partition folders: mimics catalog partition pruning,
    # so a query's cost depends on its own partitions, not the whole table's file count.
    paths = [f"{table}/pickup_date={d}" for d in dates]
    return spark.read.option("basePath", table).parquet(*paths)


def q_filter(spark, table, date):
    return (_read_parts(spark, table, [date])
            .where(F.col("trip_distance") > 5)
            .agg(F.avg("fare_amount"), F.count(F.lit(1)))
            .collect())


def q_count(spark, table, dates):
    return _read_parts(spark, table, dates).count()


def q_full_scan(spark, table):
    return (spark.read.parquet(table)
            .groupBy("payment_type")
            .agg(F.sum("total_amount"), F.avg("trip_distance"))
            .collect())


def run_query(spark, table, q):
    if q["qtype"] == "filter":
        return q_filter(spark, table, q["partitions"][0])
    if q["qtype"] == "count":
        return q_count(spark, table, q["partitions"])
    if q["qtype"] == "full_scan":
        return q_full_scan(spark, table)
    raise ValueError(f"unknown qtype {q['qtype']!r}")
