# Windows equivalent of download_data.sh (run from the repo root).
New-Item -ItemType Directory -Force data/raw | Out-Null
foreach ($m in "01", "02") {
  curl.exe -L --fail -o "data/raw/yellow_tripdata_2024-$m.parquet" "https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2024-$m.parquet"
}
python -c "import glob, pyarrow.parquet as pq; [print(f, pq.ParquetFile(f).metadata.num_rows) for f in sorted(glob.glob('data/raw/*.parquet'))]"
