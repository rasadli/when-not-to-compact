import json, os, platform, subprocess, sys
import pyspark

java = subprocess.run(["java", "-version"], capture_output=True, text=True).stderr.splitlines()[0]
info = {
    "machine": platform.node(),
    "os": platform.platform(),
    "cpu": platform.processor() or platform.machine(),
    "logical_cores": os.cpu_count(),
    "python": sys.version.split()[0],
    "pyspark": pyspark.__version__,
    "java": java,
    "ram_gb": None,      # fill in by hand
    "disk": None,        # e.g. "NVMe SSD"
}
os.makedirs("results", exist_ok=True)
with open(f"results/machine_{platform.node()}.json", "w") as f:
    json.dump(info, f, indent=2)
print(json.dumps(info, indent=2))
