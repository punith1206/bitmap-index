# Section 10 — Effect of Buffering on Space-Time Tradeoff

## Purpose

Evaluate optimal bitmap-buffer assignments and the space-time tradeoff as the number of buffered bitmaps changes.

## Paper reference

Section 10, pp. 365–366, Equation (5), Theorems 10.1 and 10.2, and Figure 17. Theorem 10.1 prioritizes components using the partition X={i | b_i ≤ 1.5b_1}; within each partition smaller bases have higher priority.

## Source file

`bitmap_section10.py`

## Inputs and configuration

See the command-line arguments and defaults in the Python file. Record the actual dataset, cardinality, record count, seed, repetitions, sampling configuration, cache mode, and software environment for every reported run.

## Running

From this folder:

```bash
python bitmap_section10.py --help
```

Use the arguments supported by the script. If the script does not expose `--help` or a particular option, consult its argument parser and use only supported options.

## Results

All generated CSV files, plots, and run metadata belong in `results/`.

Expected result types:

- candidate/index/buffer-assignment CSVs
- buffered scan-cost and frontier CSVs
- Figure 17-style plot
- diagnostic plots
- run metadata

## Paper-fidelity and interpretation notes

The paper's m-buffer assignment is well-defined when 0 ≤ f_i ≤ b_i and sum(f_i)=m. Theorem 10.2 gives the time-optimal index for m>0; preserve its exact statement and verify the implementation against the rendered paper page before modifying its formula.

## Measurement conventions

- Distinguish bitmap scans from bitmap operations.
- Distinguish raw bitmap payload from compression/container metadata.
- Label MB (10^6 bytes) and MiB (2^20 bytes) correctly.
- Keep correctness checks outside timed regions.
- Report repeated-run statistics and the aggregation method.
- Clearly label synthetic data, sampled workloads, estimates, and bounded candidate searches.

## Implementation notes

The script accepts `--C`, `--max-space`, `--max-components`, and `--out`. It exports candidate/frontier/theorem/knee rows to `section10_results.csv` and saves Figure 17 under the output directory. The generated search is deliberately bounded by the space and component limits; the frontier is only for that candidate family, not a proof of the global Pareto frontier. Buffer assignments are checked for capacity and per-component bounds. Theoretical expected scans are not measured wall-clock times.

## Current status

This folder contains the reviewed source baseline and this README. The `results/` directory is initially empty; run the experiment to populate it. The source file is not silently modified by this documentation package.
