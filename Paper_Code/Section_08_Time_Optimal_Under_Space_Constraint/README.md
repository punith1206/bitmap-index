# Section 8 — Time-Optimal Bitmap Index Under Space Constraint

## Purpose

Implement TimeOptAlg and TimeOptHeur, compare heuristic results with an exhaustive reference, and reproduce the paper's plots/table.

## Paper reference

Section 8, pp. 361–363, Figure 12–15, Theorem 8.1 and Table 2. Figure 12 defines the exact and heuristic algorithms; Figure 15 gives FindSmallestN and RefineIndex.

## Source file

`time_opt_under_space.py`

## Inputs and configuration

See the command-line arguments and defaults in the Python file. Record the actual dataset, cardinality, record count, seed, repetitions, sampling configuration, cache mode, and software environment for every reported run.

## Running

From this folder:

```bash
python time_opt_under_space.py --help
```

Use the arguments supported by the script. If the script does not expose `--help` or a particular option, consult its argument parser and use only supported options.

## Results

All generated CSV files, plots, and run metadata belong in `results/`.

Expected result types:

- Table 2 results CSV
- exact/heuristic/brute-force comparison CSV
- candidate-set-size CSV
- worked-example CSV
- Figure 13–15 plots
- run metadata

## Paper-fidelity and interpretation notes

Theorem 8.1's refinement must preserve the integer base-product invariant. Figure 14 counts the candidate set Z described on p. 362: all k-component indexes for n ≤ k < n' satisfying product(b_i) ≥ C and sum(b_i−1) ≤ M, plus the n'-component time-optimal index. Do not substitute a count of only minimal bases without demonstrating equivalence.

## Measurement conventions

- Distinguish bitmap scans from bitmap operations.
- Distinguish raw bitmap payload from compression/container metadata.
- Label MB (10^6 bytes) and MiB (2^20 bytes) correctly.
- Keep correctness checks outside timed regions.
- Report repeated-run statistics and the aggregation method.
- Clearly label synthetic data, sampled workloads, estimates, and bounded candidate searches.

## Implementation notes

The n-component space-optimal base uses an exact integer ceil-root. Infeasible space budgets now produce a clear ValueError rather than an index error. The refinement update preserves integer product arithmetic when divisible and uses a rounded fallback otherwise; validate unusual parameter ranges against the paper before interpreting them. Figure 14 candidate-set counts are based on the script’s minimal candidate family and should be labelled accordingly unless the complete paper-defined Z set is enumerated.

## Current status

This folder contains the reviewed source baseline and this README. The `results/` directory is initially empty; run the experiment to populate it. The source file is not silently modified by this documentation package.
