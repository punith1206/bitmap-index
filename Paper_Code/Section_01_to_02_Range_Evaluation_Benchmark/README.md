# Section 1 to 3 — Improved Evaluation Algorithm for Range-Encoded Bitmap Indexes

## Purpose

Compare equality encoding and range encoding, including both Basic RangeEval and RangeEval-Opt for the range-encoded configurations.

## Paper reference

Section 3, especially Figure 6, Table 1 and Figure 8 (printed pages 358–359). The paper says RangeEval-Opt avoids the intermediate equality evaluation for range predicates, reducing range-predicate bitmap operations by about half and one bitmap scan.

## Source file

`bitmap_benchmark.py`

## Inputs and configuration

See the command-line arguments and defaults in the Python file. Record the actual dataset, cardinality, record count, seed, repetitions, sampling configuration, cache mode, and software environment for every reported run.

## Running

From this folder:

```bash
python bitmap_benchmark.py --help
```

Use the arguments supported by the script. If the script does not expose `--help` or a particular option, consult its argument parser and use only supported options.

## Results

All generated CSV files, plots, and run metadata belong in `results/`.

Expected result types:

- CSV summaries for both algorithms
- comparison plots for average bitmap scans and bitmap operations
- run metadata

## Paper-fidelity and interpretation notes

The paper's experimental setup uses C = 50, 100 and 1000, uniform-base range-encoded indexes, and 6C queries per index (six operators and each predicate constant). Match the exact query set and averaging definition before claiming a direct Figure 8 reproduction.

## Measurement conventions

- Distinguish bitmap scans from bitmap operations.
- Distinguish raw bitmap payload from compression/container metadata.
- Label MB (10^6 bytes) and MiB (2^20 bytes) correctly.
- Keep correctness checks outside timed regions.
- Report repeated-run statistics and the aggregation method.
- Clearly label synthetic data, sampled workloads, estimates, and bounded candidate searches.

## Current status

This folder contains the reviewed source baseline and this README. The script now reports repeated-run medians, writes a CSV summary, accepts arbitrary positive N (NumPy packbits pads the final byte), and supports a configurable output directory. Bitmap-array accesses are an algorithmic scan proxy, not physical disk I/O. The range algorithm comparison is explicit in the CSV as `range/basic` and `range/opt`.
