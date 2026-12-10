#!/usr/bin/env bash
set -euo pipefail
mkdir -p data/raw
for m in 01 02; do
  curl -L --fail -o data/raw/yellow_tripdata_2024-$m.parquet \
    https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2024-$m.parquet
done
python -c "import glob, pyarrow.parquet as pq; [print(f, pq.ParquetFile(f).metadata.num_rows) for f in sorted(glob.glob('data/raw/*.parquet'))]"
