# Section 9 — Effect of Bitmap Compression on Space-Time Tradeoff

## Purpose

Evaluate bitmap-level, component-level and index-level storage, with and without compression, and compare total workload time and storage.

## Paper reference

Section 9, pp. 363–365, especially Sections 9.1–9.3, Table 3, Table 4 and Figure 16. The paper defines BS, CS and IS, and their compressed forms cBS, cCS and cIS. For Figure 16 it compares BS, cBS and cCS on Data Set 1.

## Source file

`bitmap_section9.py`

## Inputs and configuration

See the command-line arguments and defaults in the Python file. Record the actual dataset, cardinality, record count, seed, repetitions, sampling configuration, cache mode, and software environment for every reported run.

## Running

From this folder:

```bash
python bitmap_section9.py --help
```

Use the arguments supported by the script. If the script does not expose `--help` or a particular option, consult its argument parser and use only supported options.

## Results

All generated CSV files, plots, and run metadata belong in `results/`.

Expected result types:

- storage and workload CSVs
- Figure 16-style time/space/tradeoff plots
- diagnostic plots
- run metadata

## Paper-fidelity and interpretation notes

Paper Table 3: Data Set 1 is Lineitem.Quantity with N=6,001,215 and C=50; Data Set 2 is Order.OrderDate with N=1,500,000 and C=2,406. The paper uses TPC-D data and space-optimal indexes with component count varied from 1 to 6. Clearly label synthetic substitutes and sampled workloads; they are not the original TPC-D experiment. Keep cIS storage results, but do not imply it is part of Figure 16's timed comparison.

## Measurement conventions

- Distinguish bitmap scans from bitmap operations.
- Distinguish raw bitmap payload from compression/container metadata.
- Label MB (10^6 bytes) and MiB (2^20 bytes) correctly.
- Keep correctness checks outside timed regions.
- Report repeated-run statistics and the aggregation method.
- Clearly label synthetic data, sampled workloads, estimates, and bounded candidate searches.

## Implementation notes

`bitmap_section9.py` is the primary implementation. It supports the six schemes BS, CS, IS, cBS, cCS and cIS; the Figure 16 default timing set is BS, cBS and cCS, with cIS storage-only unless `--time-all` is supplied. Repeated timings use the median. The default N is the quick-run size declared per dataset; pass `--n` explicitly for other sizes. Each run writes `results_table.csv`, `run_metadata.json`, and figures to the output directory. Data are synthetic uniform values, not the original TPC-D tables. Cache dropping via `posix_fadvise` is best-effort and not proof of physical disk I/O. Units in charts/tables distinguish MiB/KiB where applicable. The older version is retained under `references/` and is not silently merged.

## Current status

This folder contains the reviewed source baseline and this README. The `results/` directory is initially empty; run the experiment to populate it. The source file is not silently modified by this documentation package.
