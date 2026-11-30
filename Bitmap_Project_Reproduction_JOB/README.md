# ADBMS Bitmap Index Project — Reproduction Guide

This Folder documents the ClickHouse database experiment from a clean setup through JOB data loading, bitmap construction, correctness checks, storage/construction measurements, and query benchmarking.

## 1. Requirements

- Windows 10/11
- Docker Desktop with WSL2 enabled
- Python 3.12+
- PowerShell
- Internet connection to download the JOB dataset

Check:

```powershell
docker --version
py --version
```

Start Docker Desktop before continuing.

## 2. Create and start ClickHouse

The original project used container `adbms-clickhouse`, ClickHouse image `clickhouse/clickhouse-server:latest`, ports 8123 (HTTP) and 9000 (native), database `adbms`, and user `adbms`.

Choose a strong password and replace `CHANGE_ME_TO_A_STRONG_PASSWORD` below before running. Do not commit real credentials.

Run once:

```powershell
docker run -d `
  --name adbms-clickhouse `
  --restart unless-stopped `
  -p 8123:8123 `
  -p 9000:9000 `
  -v adbms_clickhouse_data:/var/lib/clickhouse `
  -e CLICKHOUSE_DB=adbms `
  -e CLICKHOUSE_USER=adbms `
  -e CLICKHOUSE_PASSWORD=CHANGE_ME_TO_A_STRONG_PASSWORD `
  -e CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT=1 `
  clickhouse/clickhouse-server:latest
```

Check startup:

```powershell
docker logs adbms-clickhouse
docker exec adbms-clickhouse clickhouse-client --user adbms --password --query "SELECT version()"
```

The recorded project version was `26.11.2.4`.

Connect interactively:

```powershell
docker exec -it adbms-clickhouse clickhouse-client --user adbms --password --database adbms
```

Enter the password you configured when creating the container; exit with `exit`.

Start/stop later:

```powershell
docker start adbms-clickhouse
docker stop adbms-clickhouse
```

Data persists in Docker volume `adbms_clickhouse_data`. Do not remove the volume if you want to preserve the database.

## 3. Download the JOB data

The source used was the CWI JOB archive:

`https://event.cwi.nl/da/job/imdb.tgz`

Run:

```powershell
py .\scripts\download_job.py
```

The script downloads and extracts the archive under `data/`. The title file should be:

```text
data\job-data\title.csv
```

The JOB CSVs have no header row. The title relation has 12 columns.

## 4. Prepare the title CSV

Run:

```powershell
py .\scripts\prepare_title_csv.py
```

This writes `data\title_clickhouse.csv`. It expects comma-delimited input with 12 columns and converts empty nullable fields to ClickHouse's `\N` NULL representation. The parser uses Latin-1 input decoding and backslash escape handling, matching the preparation approach used for the project.

Column order and types:

| # | Column | Type |
|---:|---|---|
| 1 | id | Int32 |
| 2 | title | String |
| 3 | imdb_index | Nullable(String) |
| 4 | kind_id | Int32 |
| 5 | production_year | Nullable(Int32) |
| 6 | imdb_id | Nullable(Int32) |
| 7 | phonetic_code | Nullable(String) |
| 8 | episode_of_id | Nullable(Int32) |
| 9 | season_nr | Nullable(Int32) |
| 10 | episode_nr | Nullable(Int32) |
| 11 | series_years | Nullable(String) |
| 12 | md5sum | Nullable(String) |

If the script reports a row with a column count other than 12, stop and inspect the source delimiter/quoting rather than loading malformed data.

## 5. Create the base table

Run from PowerShell:

```powershell
Get-Content .\sql\01_create_title.sql | docker exec -i adbms-clickhouse clickhouse-client --user adbms --password --database adbms
```

## 6. Load title.csv into ClickHouse

Recommended command prompt redirection from PowerShell:

```powershell
cmd /c "docker exec -i adbms-clickhouse clickhouse-client --user adbms --password --database adbms --query ""INSERT INTO title FORMAT CSV"" < data\title_clickhouse.csv"
```

Verify:

```sql
SELECT count() FROM title;
```

Expected: `2528312`.

Check year statistics:

```sql
SELECT
    count() AS total_rows,
    countIf(production_year IS NULL) AS missing_years,
    uniqExact(production_year) AS distinct_years,
    min(production_year) AS minimum_year,
    max(production_year) AS maximum_year
FROM title;
```

Recorded values: 2,528,312 rows; 72,094 missing years; 132 distinct observed years; minimum 1880; maximum 2019.

Check categories:

```sql
SELECT kind_id, count()
FROM title
GROUP BY kind_id
ORDER BY kind_id;
```

Observed values: 1, 2, 3, 4, 6, 7.

## 7. Create and populate bitmap indexes

Run:

```powershell
Get-Content .\sql\02_create_bitmap_indexes.sql | docker exec -i adbms-clickhouse clickhouse-client --user adbms --password --database adbms
```

Tables created:

| Table | Meaning |
|---|---|
| `bitmap_year_eq` | Single-component equality index |
| `bitmap_year_range` | Single-component cumulative range index |
| `bitmap_year_multi_eq` | Two-component `(12,12)` equality index |
| `bitmap_year_multi_range` | Two-component `(12,12)` range index |
| `bitmap_year_466_eq` | Three-component `(4,6,6)` equality index |
| `bitmap_year_466_range` | Three-component `(4,6,6)` range index |
| `bitmap_kind_eq` | Equality index for `kind_id` |

The numeric year is shifted to a nonnegative offset:

```text
x = production_year - 1880
```

Two components:

```text
x = 12*d1 + d0
d1 = floor(x/12)
d0 = x mod 12
```

Three components:

```text
x = 36*d2 + 6*d1 + d0
d2 = floor(x/36)
d1 = floor(x/6) mod 6
d0 = x mod 6
```

Component 0 is the most significant component in the multi-component tables. For `(4,6,6)`, component 0 has values 0–3 and components 1 and 2 have values 0–5.

The index tables use `AggregatingMergeTree` and `AggregateFunction(groupBitmap, UInt32)`. `groupBitmapState` creates aggregate states; `groupBitmapMergeState` merges states; `groupBitmapMerge` returns cardinality; `bitmapAnd`, `bitmapOr`, `bitmapAndnot`, and `bitmapCardinality` perform query operations.

Range bitmaps store cumulative sets for component values `<= threshold`. Multi-component numeric ranges must be evaluated lexicographically. Intersecting independent component ranges is not sufficient.

**Do not execute the index build file twice on the same populated tables.** Repeated INSERTs can duplicate aggregate-state rows. For a clean rebuild, use a fresh database or drop the project's bitmap tables first.

## 8. Correctness checks

Run:

```powershell
Get-Content .\sql\03_correctness_checks.sql | docker exec -i adbms-clickhouse clickhouse-client --user adbms --password --database adbms
```

Recorded expected counts:

| Predicate | Count |
|---|---:|
| `production_year = 2012` | 164,307 |
| `production_year BETWEEN 2010 AND 2012` | 466,027 |
| `production_year BETWEEN 1990 AND 2000` | 390,619 |

For year 2012, offset is 132. Its `(12,12)` digits are `(11,0)` and its `(4,6,6)` digits are `(3,4,0)`.

The correctness SQL includes the tested three-component equality and range expressions and direct SQL counts. Compare the results; they must match.

## 9. Storage measurement

Run:

```powershell
Get-Content .\sql\04_storage_measurement.sql | docker exec -i adbms-clickhouse clickhouse-client --user adbms --password --database adbms
```

The measurement uses active rows in `system.parts`, summing `bytes_on_disk`, compressed bytes, and uncompressed bytes.

Previously recorded disk sizes:

| Configuration | Equality | Range | Combined |
|---|---:|---:|---:|
| Single (140) | 3.92 MiB | 15.64 MiB | 19.56 MiB |
| Two (12,12) | 3.99 MiB | 4.02 MiB | 8.01 MiB |
| Three (4,6,6) | 3.22 MiB | 3.03 MiB | 6.25 MiB |

These are ClickHouse on-disk sizes, not theoretical raw bitmap sizes. `bitmap_kind_eq` is a separate auxiliary index and is not included in the three year-configuration totals.

## 10. Construction-time measurement

After building the indexes, run:

```powershell
Get-Content .\sql\05_construction_time.sql | docker exec -i adbms-clickhouse clickhouse-client --user adbms --password --database adbms
```

The SQL flushes logs and reads the INSERT durations from `system.query_log`.

Recorded INSERT durations:

| Table | Duration |
|---|---:|
| `bitmap_year_eq` | 119 ms |
| `bitmap_year_range` | 1,147 ms |
| `bitmap_year_multi_eq` | 189 ms |
| `bitmap_year_multi_range` | 202 ms |
| `bitmap_year_466_eq` | 251 ms |
| `bitmap_year_466_range` | 183 ms |

Important: range indexes were constructed from equality bitmap states rather than independently scanning the base table. These are durations for the implemented INSERT operations, not independent full-table build costs.

## 11. Query benchmark

Run:

```powershell
py .\scripts\benchmark_clickhouse.py
```

The script prompts for the ClickHouse password. It sends HTTP queries to `localhost:8123`, disables query cache, performs 3 warm-ups and 20 measured repetitions, randomizes execution order with seed 42, checks result-count agreement, and writes:

```text
results\query_times_clickhouse.csv
results\query_summary_clickhouse.csv
```

It tests:
- Equality: year 2012.
- Short range: 2010–2012.
- Wide range: 1990–2000.

Methods:
- Original SQL.
- Single-component bitmap.
- Two-component bitmap.
- Three-component bitmap.

Timing uses ClickHouse JSON `statistics.elapsed`. It includes database execution overhead and is not a pure CPU-only measurement of bitmap operators.

Recorded median times from the raw CSV included in `results/query_times_clickhouse.csv`:

| Query | Original SQL | Single (140) | Two (12,12) | Three (4,6,6) |
|---|---:|---:|---:|---:|
| Equality (2012) | 3.353 ms | 3.253 ms | 8.331 ms | 9.787 ms |
| Short range (2010–2012) | 3.618 ms | 17.651 ms | 15.742 ms | 15.841 ms |
| Wide range (1990–2000) | 3.865 ms | 17.502 ms | 16.091 ms | 19.896 ms |

All methods in the included raw benchmark returned matching result counts for each predicate. New runs may differ due to machine load, Docker resource allocation, ClickHouse version, merges, and cache state. The analyzer recalculates these medians from the raw CSV.

## 12. Recreate graphs

Run the included analysis script from the project root:

```powershell
py .\scripts\analyze_bitmap_results.py
```

It reads `results/query_times_clickhouse.csv` and creates:

```text
results/graphs/
  query_performance_equality_2012.png
  query_performance_short_range_2010_2012.png
  query_performance_wide_range_1990_2000.png
  bitmap_storage_comparison.png
  bitmap_construction_time.png
  query_performance_summary.csv
  storage_summary.csv
  construction_summary.csv
```

The storage and construction graphs use the historical measurements recorded in this project README and exported by the analyzer. They are not recalculated by the query benchmark. Update the values in the analyzer if you collect new measurements.

## 13. Resume work later

```powershell
docker start adbms-clickhouse
docker exec -it adbms-clickhouse clickhouse-client --user adbms --password --database adbms
```

The named Docker volume retains the database.

To delete everything and start from scratch, only if you no longer need the stored database:

```powershell
docker stop adbms-clickhouse
docker rm adbms-clickhouse
docker volume rm adbms_clickhouse_data
```

Then repeat Sections 2 onward.

## 14. Reproducibility cautions

1. Run SQL files in numeric order.
2. Ensure `title` has exactly 2,528,312 rows before index construction.
3. Do not run the index-build SQL twice without clearing the target tables.
4. Do not include unrelated `test_table` in the storage totals.
5. NumPy and ClickHouse experiments are distinct; do not compare their absolute timings.
6. The range-index construction timings are derived-state INSERT durations.
7. Query times may differ on another machine or ClickHouse version.
