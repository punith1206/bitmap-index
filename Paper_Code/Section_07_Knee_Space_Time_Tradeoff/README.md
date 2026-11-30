# Section 7 — Bitmap Index with Optimal Space-Time Tradeoff (Knee)

## Purpose

Enumerate candidate range-encoded indexes, construct the optimal set, and identify the knee using the gradient definition and Theorem 7.1.

## Paper reference

Section 7, pp. 360–361, Figure 10, Figure 11 and Theorem 7.1. The paper explicitly describes its knee characterization as approximate and identifies the most time-efficient two-component space-optimal index as the approximation.

## Source file

`knee_index.py`

## Inputs and configuration

See the command-line arguments and defaults in the Python file. Record the actual dataset, cardinality, record count, seed, repetitions, sampling configuration, cache mode, and software environment for every reported run.

## Running

From this folder:

```bash
python knee_index.py --help
```

Use the arguments supported by the script. If the script does not expose `--help` or a particular option, consult its argument parser and use only supported options.

## Results

All generated CSV files, plots, and run metadata belong in `results/`.

Expected result types:

- candidate index CSV
- Pareto/optimal-set CSV
- gradient and knee analysis CSV
- Figure 10/11 recreations and diagnostic plot
- run metadata

## Paper-fidelity and interpretation notes

Preserve the paper's LG/RG definitions and Theorem 7.1. For validation, compare the theorem candidate with the two-component space-optimal candidates; do not reinterpret the theorem or silently replace a candidate.

## Measurement conventions

- Distinguish bitmap scans from bitmap operations.
- Distinguish raw bitmap payload from compression/container metadata.
- Label MB (10^6 bytes) and MiB (2^20 bytes) correctly.
- Keep correctness checks outside timed regions.
- Report repeated-run statistics and the aggregation method.
- Clearly label synthetic data, sampled workloads, estimates, and bounded candidate searches.

## Implementation notes

The base-root calculation uses exact integer arithmetic to avoid floating-point rounding at perfect-power boundaries. The script keeps both the gradient-based knee definition and Theorem 7.1 result visible. They need not coincide for every C because Theorem 7.1 is an approximate characterization; do not force the two outputs to match. The generated frontier is over the enumerated minimal base family.

## Current status

This folder contains the reviewed source baseline and this README. The `results/` directory is initially empty; run the experiment to populate it. The source file is not silently modified by this documentation package.
