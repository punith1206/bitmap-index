# Quick Run Guide (Windows PowerShell)

## A. Reproduce the ClickHouse + JOB workflow

1. Install Docker Desktop and Python 3.12+.
2. Start Docker Desktop.
3. Follow `README.md` Sections 2–11 in order.
4. Download and prepare JOB:
   ```powershell
   py .\scripts\download_job.py
   py .\scripts\prepare_title_csv.py
   ```
5. Create/load the `title` table, then build bitmap tables using the SQL commands in README.
6. Run correctness checks, storage measurement and construction-time measurement.
7. Run the benchmark:
   ```powershell
   py .\scripts\benchmark_clickhouse.py
   ```
8. Generate graphs:
   ```powershell
   py .\scripts\analyze_bitmap_results.py
   ```

## B. Optional alternate benchmark

`scripts/benchmark_queries_extended.py` is an alternate benchmark entry point from the separately uploaded script. It writes `results/query_times_all_configs.csv`. The recommended primary entry point is `benchmark_clickhouse.py`; do not run both unless you intentionally want separate result files.

