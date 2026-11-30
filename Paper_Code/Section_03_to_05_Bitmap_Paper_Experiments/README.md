# Sections 3–5 — Evaluation Algorithms and Encoding-Scheme Comparison

## Purpose

Run the broader evaluation-algorithm, cost-model and equality-versus-range encoding experiments.

## Paper reference

Section 3 (pp. 358–359), Section 4 (p. 359), and Section 5 (pp. 359–360). Section 4 defines space as number of stored bitmaps and time as expected bitmap scans under a uniform query distribution. Section 5 compares equality and range encoding.

## Source file

`bitmap_paper_experiments.py`

## Inputs and configuration

See the command-line arguments and defaults in the Python file. Record the actual dataset, cardinality, record count, seed, repetitions, sampling configuration, cache mode, and software environment for every reported run.

## Running

From this folder:

```bash
python bitmap_paper_experiments.py --help
```

Use the arguments supported by the script. If the script does not expose `--help` or a particular option, consult its argument parser and use only supported options.

## Results

All generated CSV files, plots, and run metadata belong in `results/`.

Expected result types:

- range-evaluation CSV
- equality-versus-range comparison CSV
- plots corresponding to the implemented experiments
- run metadata

## Paper-fidelity and interpretation notes

The paper's time metric counts bitmap scans (I/O proxy), not CPU operations. Keep bitmap operations as a separate metric. The paper's query space has six comparison operators; document any restricted query subset.

## Measurement conventions

- Distinguish bitmap scans from bitmap operations.
- Distinguish raw bitmap payload from compression/container metadata.
- Label MB (10^6 bytes) and MiB (2^20 bytes) correctly.
- Keep correctness checks outside timed regions.
- Report repeated-run statistics and the aggregation method.
- Clearly label synthetic data, sampled workloads, estimates, and bounded candidate searches.

## Implementation notes

The timed loop excludes correctness verification. Bitmap payload sizing uses ceil(N/8), so non-byte-aligned record counts are supported. The experiment writes per-part CSV/PNG outputs to the selected output directory. `get()` counts bitmap-array accesses; it is not a count of physical disk reads. The script reports synthetic uniform data, and wall-clock values should be compared as trends rather than expected to match the 1998 hardware results.

## Current status

This folder contains the reviewed source baseline and this README. The `results/` directory is initially empty; run the experiment to populate it. The source file is not silently modified by this documentation package.
