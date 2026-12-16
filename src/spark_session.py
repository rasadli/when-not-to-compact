import json, os, sys
from pyspark.sql import SparkSession

# Workers must use the same interpreter as the driver (on Windows, plain "python" may be a different version).
os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)

# Windows: Hadoop needs winutils.exe / hadoop.dll. Use tools/hadoop in the repo if HADOOP_HOME is not set.
_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_LOCAL_HADOOP = os.path.join(_REPO, "tools", "hadoop")
if os.name == "nt" and not os.environ.get("HADOOP_HOME") and os.path.isdir(_LOCAL_HADOOP):
    os.environ["HADOOP_HOME"] = _LOCAL_HADOOP
    os.environ["PATH"] = os.path.join(_LOCAL_HADOOP, "bin") + os.pathsep + os.environ["PATH"]


def get_spark(app="compaction", cores=4, driver_mem="4g"):
    return (SparkSession.builder
            .appName(app)
            .master(f"local[{cores}]")
            .config("spark.driver.memory", driver_mem)       # only applies to a fresh JVM
            .config("spark.sql.shuffle.partitions", "8")
            .config("spark.sql.session.timeZone", "UTC")
            # Table paths are local folders (src/table_ops.py uses os.*). Without this, a machine with a Hadoop
            # config (HADOOP_CONF_DIR, fs.defaultFS = hdfs://...) would resolve them against HDFS instead.
            .config("spark.hadoop.fs.defaultFS", "file:///")
            .config("spark.ui.showConsoleProgress", "false")
            .config("spark.driver.bindAddress", "127.0.0.1") # avoids macOS/VPN bind errors
            .config("spark.driver.host", "localhost")
            .getOrCreate())


def dump_conf(spark, path):
    with open(path, "w") as f:
        json.dump(dict(spark.sparkContext.getConf().getAll()), f, indent=2, sort_keys=True)
