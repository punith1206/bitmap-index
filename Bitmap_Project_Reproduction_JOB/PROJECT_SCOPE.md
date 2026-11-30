# Project Scope and Experiment Separation

This package contains the ClickHouse + JOB dataset bitmap-index reproduction workflow and its supporting query analysis.

## Main reproduction track
- Dataset: Join Order Benchmark (IMDb) `title` relation.
- System: ClickHouse.
- Encodings/configurations: single-component, two-component (12,12), three-component (4,6,6).
- Workloads: equality and two range predicates on `production_year`.
- Measurements: correctness, disk storage, INSERT construction duration, and query latency.
- Source workflow: `sql/`, `scripts/`, and recorded `results/`.

## Reproducibility boundaries
- JOB data is downloaded by script and is not bundled.
- Existing CSVs are the recorded run results included in the uploaded project archive.
- A new run can produce different timing values.
