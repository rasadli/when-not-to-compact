import os, sys
import pytest

# Make `import src...` work when pytest is run from the repo root.
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)


@pytest.fixture(scope="session")
def spark():
    from src.spark_session import get_spark
    s = get_spark(app="tests", cores=2, driver_mem="1g")
    yield s
    s.stop()


def make_synthetic(spark, days=3, rows_per_day=1000, start="2024-01-01"):
    from pyspark.sql import functions as F
    return (spark.range(days * rows_per_day)
            .withColumn("pickup_date", F.expr(f"date_add(date'{start}', cast(id % {days} as int))"))
            .withColumn("trip_distance", F.rand(1) * 10)
            .withColumn("fare_amount", F.rand(2) * 50)
            .withColumn("total_amount", F.col("fare_amount") + 2.5)
            .withColumn("payment_type", (F.col("id") % 4).cast("int")))
