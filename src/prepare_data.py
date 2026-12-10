"""Tasks 1.4 + 1.5: clean the raw TLC files and split them into base table and held-out ingestion pool.

Usage:  python -m src.prepare_data [configs/base.yaml] [--force]
The outputs are written ONCE and reused by every run; --force is needed to overwrite them.
"""
import datetime as dt
import os, sys
from pyspark.sql import functions as F
from src.config import load_config
from src.spark_session import get_spark

SCHEMA = {
    "tpep_pickup_datetime": "timestamp",
    "tpep_dropoff_datetime": "timestamp",
    "passenger_count": "double",
    "trip_distance": "double",
    "PULocationID": "int",
    "DOLocationID": "int",
    "payment_type": "int",
    "fare_amount": "double",
    "tip_amount": "double",
    "total_amount": "double",
}


def load_month(spark, path, year, month):
    start = dt.date(year, month, 1)
    end = dt.date(year + month // 12, month % 12 + 1, 1)
    df = spark.read.parquet(path)
    df = df.select([F.col(c).cast(t).alias(c) for c, t in SCHEMA.items()])
    df = df.withColumn("pickup_date", F.to_date("tpep_pickup_datetime"))
    return df.where((F.col("pickup_date") >= F.lit(start)) & (F.col("pickup_date") < F.lit(end)))


def build_clean(spark, months, raw_dir, out):
    parts = [load_month(spark, f"{raw_dir}/yellow_tripdata_{y}-{m:02d}.parquet", y, m) for y, m in months]
    clean = parts[0]
    for p in parts[1:]:
        clean = clean.unionByName(p)
    clean.repartition(8).write.mode("overwrite").parquet(out)
    per_day = (spark.read.parquet(out).groupBy("pickup_date").count()
               .orderBy("pickup_date").toPandas())
    print("distinct dates:", len(per_day), "min", per_day["pickup_date"].min(), "max", per_day["pickup_date"].max())
    print(per_day["count"].describe())
    return per_day


def split_base_holdout(spark, clean_path, base_out, hold_out, n_cycles, seed=42, base_fraction=0.7):
    clean = spark.read.parquet(clean_path).withColumn("_r", F.rand(seed))
    base = clean.where(F.col("_r") < base_fraction).drop("_r")
    hold = (clean.where(F.col("_r") >= base_fraction)
                 .withColumn("chunk_id", (F.rand(seed + 1) * n_cycles).cast("int"))
                 .drop("_r"))
    base.write.mode("overwrite").parquet(base_out)
    hold.write.mode("overwrite").partitionBy("chunk_id").parquet(hold_out)
    n_c = spark.read.parquet(clean_path).count()
    n_b = spark.read.parquet(base_out).count()
    n_h = spark.read.parquet(hold_out).count()
    print(n_c, n_b, n_h, "OK" if n_b + n_h == n_c else "MISMATCH", f"base share {n_b / n_c:.4f}")
    return n_c, n_b, n_h


def main(argv):
    force = "--force" in argv
    paths = [a for a in argv if not a.startswith("--")]
    cfg = load_config(paths[0] if paths else "configs/base.yaml")
    d = cfg["data"]
    existing = [p for p in (d["clean"], d["base"], d["holdout"]) if os.path.exists(p)]
    if existing and not force:
        sys.exit(f"Refusing to overwrite {existing}: staging data is written once. Use --force to rebuild.")
    spark = get_spark("prepare_data", cfg["spark"]["cores"], cfg["spark"]["driver_mem"])
    build_clean(spark, d["months"], d["raw_dir"], d["clean"])
    split_base_holdout(spark, d["clean"], d["base"], d["holdout"],
                       cfg["workload"]["n_cycles"], d["split_seed"], d["base_fraction"])
    spark.stop()


if __name__ == "__main__":
    main(sys.argv[1:])
