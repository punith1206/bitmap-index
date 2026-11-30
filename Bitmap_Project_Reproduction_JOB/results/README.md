# Results Directory

## Included recorded benchmark outputs
- `query_times_clickhouse.csv`: 240 raw ClickHouse measurements (3 predicate categories × 4 methods × 20 runs).
- `query_summary_clickhouse.csv`: recorded summary table from the uploaded project archive.

## Generated analysis outputs
Run `py .\scripts\analyze_bitmap_results.py` from the project root to regenerate `graphs/`.

`graphs/` contains three median query-time plots, a storage comparison plot, a construction-time plot, and CSV summaries.

The storage and construction measurements are historical values documented in the main README. They are not recomputed by the query benchmark.
