# Data (tasks 1.3 – 1.5)

Source: NYC TLC Yellow Taxi Trip Records, https://d37ci6vzurychx.cloudfront.net/trip-data/ (downloaded 2026-12-10).
Data files are not committed (`data/` is gitignored).

| File | Size (bytes) | Rows |
|---|---|---|
| `data/raw/yellow_tripdata_2024-01.parquet` | 49,961,641 | 2,964,624 |
| `data/raw/yellow_tripdata_2024-02.parquet` | 50,349,284 | 3,007,526 |

## Cleaning (`src/prepare_data.py`)
Each month is read separately, a fixed 10-column subset is cast to fixed types, `pickup_date = to_date(tpep_pickup_datetime)`
is derived and rows whose date lies outside the file's month are dropped. Output: `data/staging/clean` (8 files).

## Split
70% base / 30% held-out pool (seed 42); each pool row gets `chunk_id` in 0…15 (seed 43). Cycle *c* ingests chunk *c*,
but only the rows for that cycle's 10 target dates, so roughly 1/6 of the pool (≈5% of all rows) is actually ingested.
The exact ingested row count is taken from the run logs.

## Results of the split
Run on 2026-12-10 (`python -m src.prepare_data`, ~28 s):

| | Rows |
|---|---|
| raw (Jan + Feb) | 5,972,150 |
| clean (dates inside their file's month) | 5,972,117 (33 stray-date rows dropped) |
| base (`data/staging/base`) | 4,180,670 (70.00%) |
| holdout pool (`data/staging/holdout/chunk_id=0…15`) | 1,791,447 |

Check: base + holdout = clean ✔. 60 distinct dates, 2024-01-01 … 2024-02-29, no gaps.
Rows per day: mean 99,535, min 67,543, max 129,890. The five lowest days are plausible
(Sun 2024-01-07; 2024-02-13 snowstorm; 2024-01-02; Presidents' Day 2024-02-19; MLK Day 2024-01-15).
