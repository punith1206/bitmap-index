"""
Section 9 of "Bitmap Index Design and Evaluation" (Chan & Ioannidis, SIGMOD 1998)
-- implementation, experiments, Figure 16 recreation and additional diagnostics.

IMPORTANT HONESTY NOTE
  The original experiments use TPC-D data (Lineitem.Quantity, Order.OrderDate).
  That data is not available here, so every run uses SYNTHETIC uniform data with
  the same N and C as the paper (or a smaller N for quick testing). Results are
  therefore NOT a reproduction of the paper's measurements; only the qualitative
  trends can be compared. Nothing is extrapolated: space and time are reported
  at the N actually used.

Storage schemes (Section 9.1)
  BS  bitmap-level      one file per bitmap
  CS  component-level   one row-major (N x n_i)-bit file per component
  IS  index-level       whole index, one row-major (N x n)-bit file
  cBS / cCS / cIS       same layouts, zlib (deflate) compressed (per file)

Queries (Section 9.2): 2C selection queries {A <= v, A = v : 0 <= v < C}
  T_avg = 1/(2C) * sum_v (T_v^<= + T_v^=)

Time is split into (never double counted; they are timed sequentially):
  read     reading file bytes from disk (os-level cache dropped when possible)
  decomp   zlib inflate of compressed files
  extract  pulling one bitmap's bits out of a row-major CS/IS stream
  ops      bitmap AND/OR/NOT operations
  other    remainder (Python overhead) = total - (read+decomp+extract+ops)

Usage
  python bitmap_section9.py --selftest                 # correctness tests
  python bitmap_section9.py                            # dataset 1, N=300,000
  python bitmap_section9.py --dataset 2                # dataset 2 (sampled v), N=50,000
  # Each run saves six Figure 16 plots: panels (a), (b), (c), linear and log scales.
  python bitmap_section9.py --dataset 1 --n 6001215    # full-size synthetic dataset 1
Needs: numpy, matplotlib
"""
import argparse
import json
import statistics
import csv
import os
from pathlib import Path
import tempfile
import time
import zlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

pc = time.perf_counter

# ----------------------------------------------------------------------------
# Values taken from the paper (Table 3 and Table 4)
# ----------------------------------------------------------------------------
DATASETS = {
    1: dict(name="Data Set 1", relation="Lineitem", attr="Quantity",
            N=6_001_215, C=50, quick_n=300_000, default_step=1,
            bases=[[50], [5, 10], [2, 5, 5], [2, 3, 3, 3], [2, 2, 2, 2, 4], [2, 2, 2, 2, 2, 2]]),
    2: dict(name="Data Set 2", relation="Order", attr="Order Date",
            N=1_500_000, C=2406, quick_n=50_000, default_step=24,
            bases=[[2406], [43, 56], [11, 13, 17], [5, 7, 7, 10], [4, 5, 5, 5, 5], [3, 3, 3, 3, 5, 6]]),
}
# Table 4: n -> (size of I under BS in bytes, compressibility % of cBS, cCS, cIS)
PAPER_T4 = {
    1: {1: (36_757_448, 77.6, 27.2, 27.2), 2: (9_751_976, 84.1, 58.8, 70.1),
        3: (6_751_368, 89.1, 67.5, 86.3), 4: (5_251_064, 93.2, 82.9, 99.2),
        5: (5_251_064, 94.0, 93.3, 98.7), 6: (4_500_912, 98.4, 98.4, 99.2)},
    2: {1: (450_937_500, 76.2, 2.2, 2.2), 2: (18_187_500, 77.6, 26.3, 28.8),
        3: (7_125_000, 80.7, 40.9, 48.8), 4: (4_687_500, 84.2, 60.5, 76.8),
        5: (3_562_500, 87.7, 67.2, 87.6), 6: (3_187_500, 89.7, 75.1, 93.0)},
}
ALL_SCHEMES = ["BS", "CS", "IS", "cBS", "cCS", "cIS"]
FIG_SCHEMES = ["BS", "cBS", "cCS"]                 # the three schemes of Figure 16
STYLE = {"BS": ("k-o", "BS"), "cBS": ("b--s", "cBS"), "cCS": ("r:^", "cCS"),
         "CS": ("c-.v", "CS"), "IS": ("m-.d", "IS"), "cIS": ("g:x", "cIS")}
SYN = "SYNTHETIC uniform data (not TPC-D)"


# ----------------------------------------------------------------------------
# Building a range-encoded bitmap index
# ----------------------------------------------------------------------------
def decompose(v, base):
    """Value -> digits [v_1 (least significant), ..., v_n] for base <b_n..b_1>."""
    digits = []
    for b in reversed(base):          # b_1 first
        digits.append(v % b)
        v //= b
    return digits


def build_index(values, base):
    """
    Range-encoded index. Component i (1 = least significant, i.e. LAST entry of
    the base list) has b_i - 1 bitmaps:  B_i^j = 1 iff digit_i <= j, j=0..b_i-2
    (B_i^{b_i-1} is all ones and is never stored).
    Returns bit matrix M (N x total_bitmaps, uint8 0/1; columns ordered
    component 1 first) and list of (component_no, first_col, n_bitmaps).
    """
    N = len(values)
    total = sum(b - 1 for b in base)
    M = np.empty((N, total), dtype=np.uint8)          # preallocated (no np.stack copy)
    rem = values.astype(np.int64).copy()
    comps, col = [], 0
    for i, b in enumerate(reversed(base)):
        dig = rem % b
        rem //= b
        comps.append((i + 1, col, b - 1))
        for j in range(b - 1):
            M[:, col] = dig <= j
            col += 1
    assert not rem.any(), "base product must be >= cardinality"
    return M, comps


# ----------------------------------------------------------------------------
# Storage schemes: write files, return sizes
# ----------------------------------------------------------------------------
def pack(bits):
    return np.packbits(bits).tobytes()


def write_file(path, data, do_sync):
    with open(path, "wb") as f:
        f.write(data)
        if do_sync:                       # so that dropping the page cache later is effective
            f.flush()
            os.fsync(f.fileno())
    return len(data)


def store_all(M, comps, root, do_sync=True):
    """Write BS, CS, IS and cBS, cCS, cIS files; return total file bytes per scheme."""
    sizes = {s: 0 for s in ALL_SCHEMES}
    for (ci, c0, nb) in comps:
        for j in range(nb):                                       # bitmap level
            raw = pack(M[:, c0 + j])
            sizes["BS"] += write_file(f"{root}/BS_{ci}_{j}", raw, do_sync)
            sizes["cBS"] += write_file(f"{root}/cBS_{ci}_{j}", zlib.compress(raw), do_sync)
        raw = pack(M[:, c0:c0 + nb].reshape(-1))                  # component level, row-major
        sizes["CS"] += write_file(f"{root}/CS_{ci}", raw, do_sync)
        sizes["cCS"] += write_file(f"{root}/cCS_{ci}", zlib.compress(raw), do_sync)
    raw = pack(M.reshape(-1))                                     # index level, row-major
    sizes["IS"] = write_file(f"{root}/IS", raw, do_sync)
    sizes["cIS"] = write_file(f"{root}/cIS", zlib.compress(raw), do_sync)
    return sizes


def extract_column(raw, N, ncols, col):
    """Bits of column `col` from a row-major (N x ncols) bit stream -> packed bitmap."""
    if ncols == 1:                        # layout is identical to a single bitmap file
        return raw[: (N + 7) // 8]
    pos = np.arange(N, dtype=np.int64) * ncols + col            # bit position of row r, column col
    bits = (raw[pos >> 3] >> (7 - (pos & 7))) & 1
    return np.packbits(bits.astype(np.uint8))


# ----------------------------------------------------------------------------
# Fetching bitmaps at query time (this is where the schemes differ)
# ----------------------------------------------------------------------------
class Stats:
    def __init__(self):
        self.read = self.decomp = self.extract = self.ops = 0.0
        self.files, self.bitmaps, self.bytes = set(), set(), 0


class Fetcher:
    """One instance per query: caches what was already read/decompressed and
    accumulates separate timers (read / decomp / extract / ops) plus access counts."""

    def __init__(self, scheme, root, comps, N, drop_cache=True):
        self.scheme, self.root, self.N, self.drop = scheme, root, N, drop_cache
        self.comps = {ci: (c0, nb) for ci, c0, nb in comps}
        self.total = sum(nb for _, _, nb in comps)
        self.cache, self.s = {}, Stats()

    # --- timed primitives (each timed on its own, never nested -> no double counting)
    def _read(self, name):
        t0 = pc()
        with open(f"{self.root}/{name}", "rb") as f:
            if self.drop and hasattr(os, "posix_fadvise"):
                os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            data = f.read()
        self.s.read += pc() - t0
        self.s.files.add(name)
        self.s.bytes += len(data)
        return data

    def _inflate(self, data):
        t0 = pc()
        out = zlib.decompress(data)
        self.s.decomp += pc() - t0
        return out

    def _extract(self, raw, ncols, col):
        t0 = pc()
        out = extract_column(raw, self.N, ncols, col)
        self.s.extract += pc() - t0
        return out

    def op(self, f, *a):                                  # bitmap operation, timed
        t0 = pc()
        r = f(*a)
        self.s.ops += pc() - t0
        return r

    def get(self, ci, j):
        """Return packed bitmap B_ci^j."""
        key = (ci, j)
        if key in self.cache:
            return self.cache[key]
        self.s.bitmaps.add(key)
        sch = self.scheme
        if sch in ("BS", "cBS"):                          # one small file per bitmap
            data = self._read(f"{sch}_{ci}_{j}")
            if sch == "cBS":
                data = self._inflate(data)
            bm = np.frombuffer(data, dtype=np.uint8)
        else:                                             # CS/cCS: component file; IS/cIS: whole index
            c0, nb = self.comps[ci]
            if sch in ("CS", "cCS"):
                blob_key, name, ncols, col = ("blob", ci), f"{sch}_{ci}", nb, j
            else:
                blob_key, name, ncols, col = ("blob", 0), sch, self.total, c0 + j
            if blob_key not in self.cache:                # whole file must be read (+ inflated)
                data = self._read(name)
                if sch.startswith("c"):
                    data = self._inflate(data)
                self.cache[blob_key] = np.frombuffer(data, dtype=np.uint8)
            bm = self._extract(self.cache[blob_key], ncols, col)
        self.cache[key] = bm
        return bm


# ----------------------------------------------------------------------------
# Query evaluation (RangeEval-Opt style for range-encoded indexes)
# ----------------------------------------------------------------------------
AND, OR, NOT = np.bitwise_and, np.bitwise_or, np.bitwise_not


def eval_le(fetch, base, v, ones):
    """A <= v.  digit_i<v_i = B_i^{v_i-1};  digit_i<=v_i = B_i^{v_i}."""
    d = decompose(v, base)
    b = list(reversed(base))                         # b[0] = b_1
    B = fetch.get(1, d[0]) if d[0] < b[0] - 1 else ones
    for i in range(2, len(base) + 1):
        vi, bi = d[i - 1], b[i - 1]
        if vi == 0:                                  # B = B_i^0 AND B
            B = fetch.op(AND, fetch.get(i, 0), B)
        elif vi == bi - 1:                           # B = B_i^{v_i-1} OR B
            B = fetch.op(OR, fetch.get(i, vi - 1), B)
        else:                                        # B = (B_i^{v_i} AND B) OR B_i^{v_i-1}
            B = fetch.op(OR, fetch.op(AND, fetch.get(i, vi), B), fetch.get(i, vi - 1))
    return B


def eval_eq(fetch, base, v, ones):
    """A = v : AND over components of (digit_i == v_i)."""
    d = decompose(v, base)
    b = list(reversed(base))
    B = None
    for i in range(1, len(base) + 1):
        vi, bi = d[i - 1], b[i - 1]
        if vi == 0:
            e = fetch.get(i, 0)
        elif vi == bi - 1:
            e = fetch.op(NOT, fetch.get(i, bi - 2))
        else:
            e = fetch.op(AND, fetch.get(i, vi), fetch.op(NOT, fetch.get(i, vi - 1)))
        B = e if B is None else fetch.op(AND, B, e)
    return B


def matches_truth(res, values, op, v):
    """Compare with ground truth. The (up to 7) padding bits of the last byte are
    meaningless in `res` (NOT / all-ones set them), so they are masked first."""
    N = len(values)
    want = np.packbits(values <= v if op == "<=" else values == v)
    got = np.array(res, dtype=np.uint8, copy=True)
    if N % 8:
        got[-1] &= (0xFF << (8 - N % 8)) & 0xFF
    return got.shape == want.shape and np.array_equal(got, want)


def run_queries(scheme, root, comps, base, values, C, vs, drop_cache=True, verify=True):
    """
    Average predicate evaluation time over the 2*|vs| queries (|vs| = C -> exactly the
    paper's T_avg = 1/(2C) * sum_v (T_v^<= + T_v^=)).  Every result is checked against
    ground truth (outside the timed region).  Returns dict of averages per predicate.
    """
    N = len(values)
    ones = np.full((N + 7) // 8, 0xFF, dtype=np.uint8)
    acc = dict(total=0.0, read=0.0, decomp=0.0, extract=0.0, ops=0.0, files=0, bytes=0, bitmaps=0)
    for v in vs:
        t_v = 0.0                                              # T_v^<= + T_v^=
        for op, fn in (("<=", eval_le), ("=", eval_eq)):
            t0 = pc()
            fetch = Fetcher(scheme, root, comps, N, drop_cache)
            res = fn(fetch, base, v, ones)
            t_q = pc() - t0
            t_v += t_q
            s = fetch.s
            acc["read"] += s.read; acc["decomp"] += s.decomp
            acc["extract"] += s.extract; acc["ops"] += s.ops
            acc["files"] += len(s.files); acc["bytes"] += s.bytes; acc["bitmaps"] += len(s.bitmaps)
            if verify and not matches_truth(res, values, op, v):
                raise AssertionError(f"WRONG RESULT scheme={scheme} base={base} A {op} {v}")
        acc["total"] += t_v
    q = 2 * len(vs)
    out = {k: acc[k] / q for k in acc}
    out["other"] = out["total"] - out["read"] - out["decomp"] - out["extract"] - out["ops"]
    return out


# ----------------------------------------------------------------------------
# Self test (correctness on small data)
# ----------------------------------------------------------------------------
def selftest():
    """All six schemes, many (C, N, base) combos incl. N not a multiple of 8,
    every v checked for both predicates against ground truth."""
    rng = np.random.default_rng(1)
    cases = [  # (C, N, bases)
        (10, 1001, [[10], [2, 5], [5, 2], [2, 2, 3], [4, 3]]),
        (17, 13, [[17], [5, 4], [2, 3, 3], [2, 2, 2, 3]]),
        (20, 64, [[20], [4, 5], [3, 3, 3], [2, 2, 5]]),
        (2, 9, [[2]]),
        (50, 997, DATASETS[1]["bases"] + [[7, 8], [2, 25]]),
        (300, 515, [[300], [15, 20], [5, 6, 10], [2, 3, 7, 8]]),
    ]
    n_checks = 0
    with tempfile.TemporaryDirectory() as tmp:
        for C, N, bases in cases:
            values = rng.integers(0, C, size=N)
            values[:min(C, N)] = rng.permutation(C)[:min(C, N)]       # make many values present
            for base in bases:
                assert np.prod(base) >= C
                M, comps = build_index(values, base)
                store_all(M, comps, tmp, do_sync=False)
                for sch in ALL_SCHEMES:
                    run_queries(sch, tmp, comps, base, values, C, range(C), drop_cache=False)
                    n_checks += 2 * C
    # DS2-like cardinality (sampled v, incl. edges) on tiny N
    C, N = 2406, 400
    values = rng.integers(0, C, size=N)
    vs = sorted(set(list(range(0, C, 97)) + [0, 1, C - 2, C - 1]))
    with tempfile.TemporaryDirectory() as tmp:
        for base in DATASETS[2]["bases"]:
            M, comps = build_index(values, base)
            store_all(M, comps, tmp, do_sync=False)
            for sch in ALL_SCHEMES:
                run_queries(sch, tmp, comps, base, values, C, vs, drop_cache=False)
                n_checks += 2 * len(vs)
    print(f"SELFTEST PASSED: {n_checks:,} query results matched ground truth "
          f"(6 schemes x multiple cardinalities/bases/N).")


# ----------------------------------------------------------------------------
# Experiment driver
# ----------------------------------------------------------------------------
def run_experiment(cfg, N, step, time_schemes, drop_cache, workdir, seed=42, repeats=2):
    C = cfg["C"]
    rng = np.random.default_rng(seed)
    values = rng.integers(0, C, size=N)                   # synthetic, uniform
    vs = list(range(0, C, step))
    res = {}                                              # res[n][scheme] = dict
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        for base in cfg["bases"]:
            n = len(base)
            t0 = pc()
            M, comps = build_index(values, base)
            sizes = store_all(M, comps, tmp, do_sync=drop_cache)
            del M
            res[n] = {}
            for s in ALL_SCHEMES:
                res[n][s] = dict(space=sizes[s], ratio=100.0 * sizes[s] / sizes["BS"])
            for s in time_schemes:
                # Run the SAME query implementation several times. Keep the
                # average per-predicate metric, and also record the actual
                # elapsed time for the complete repeated query workload.
                runs = [run_queries(s, tmp, comps, base, values, C, vs, drop_cache)
                        for _ in range(repeats)]
                averaged = {}
                for key in runs[0]:
                    averaged[key] = statistics.median(r[key] for r in runs)
                averaged["workload_total"] = statistics.median(r["total"] for r in runs) * (2 * len(vs))
                res[n][s].update(averaged)
            print(f"  base {str(base):<18} done in {pc() - t0:6.1f}s")
    return res, vs


def print_tables(cfg, ds, N, res, vs, time_schemes):
    C = cfg["C"]
    print("\nTable 3 (paper) vs this run")
    print(f"  {'':<26}{'paper':>16}{'this run':>16}")
    print(f"  {'Relation':<26}{cfg['relation']:>16}{'(synthetic)':>16}")
    print(f"  {'Relation cardinality':<26}{cfg['N']:>16,}{N:>16,}")
    print(f"  {'Attribute':<26}{cfg['attr']:>16}{'(synthetic)':>16}")
    print(f"  {'Attribute cardinality C':<26}{C:>16,}{C:>16,}")
    print(f"  queries evaluated: {2 * len(vs)} of the paper's {2 * C} "
          f"({'all v' if len(vs) == C else f'every {C // len(vs) if len(vs) else 0}th-ish v, sampled'})")

    full = (N == cfg["N"])
    print(f"\nTable 4({'a' if ds == 1 else 'b'}): compressibility (% of BS size; LOWER = better compression)")
    print(f"  {SYN}; N = {N:,}" + ("" if full else f"  (paper N = {cfg['N']:,}: sizes NOT comparable)"))
    print(f"  {'n':>2} {'base':<18}{'BS bytes(ours)':>16}{'BS bytes(paper)':>17} | "
          f"{'cBS':>6}{'cCS':>7}{'cIS':>7} | {'paper cBS':>10}{'cCS':>7}{'cIS':>7}")
    for n, base in enumerate(cfg["bases"], start=1):
        r, p = res[n], PAPER_T4[ds][n]
        print(f"  {n:>2} {str(base):<18}{r['BS']['space']:>16,}{p[0]:>17,} | "
              f"{r['cBS']['ratio']:6.1f}{r['cCS']['ratio']:7.1f}{r['cIS']['ratio']:7.1f} | "
              f"{p[1]:10.1f}{p[2]:7.1f}{p[3]:7.1f}")

    print("\nResults per storage scheme (OUR measurements; time in ms per predicate, averaged "
          "over 2|V| queries; read from files with OS cache dropped where supported)")
    hdr = f"  {'n':>2} {'scheme':<5}{'space(KiB)':>11}{'size%BS':>9}{'T_avg':>9}{'read':>9}{'decomp':>9}" \
          f"{'extract':>9}{'ops':>9}{'other':>9}{'files':>7}{'KiB read':>10}"
    print(hdr)
    for n in res:
        for s in ALL_SCHEMES:
            r = res[n][s]
            if s in time_schemes:
                print(f"  {n:>2} {s:<5}{r['space'] / 1024:>11,.0f}{r['ratio']:>9.1f}"
                      f"{r['total'] * 1e3:>9.2f}{r['read'] * 1e3:>9.2f}{r['decomp'] * 1e3:>9.2f}"
                      f"{r['extract'] * 1e3:>9.2f}{r['ops'] * 1e3:>9.2f}{r['other'] * 1e3:>9.2f}"
                      f"{r['files']:>7.1f}{r['bytes'] / 1024:>10,.0f}")
            else:
                print(f"  {n:>2} {s:<5}{r['space'] / 1024:>11,.0f}{r['ratio']:>9.1f}"
                      f"{'(space only; not timed)':>60}")


def write_csv(path, res, time_schemes):
    keys = ["total", "read", "decomp", "extract", "ops", "other", "files", "bitmaps", "bytes"]
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["n_components", "scheme", "space_bytes", "size_pct_of_BS",
                    "T_avg_s", "read_s", "decomp_s", "extract_s", "ops_s", "other_s",
                    "files_accessed", "bitmaps_used", "bytes_read"])
        for n in res:
            for s in ALL_SCHEMES:
                r = res[n][s]
                row = [n, s, r["space"], f"{r['ratio']:.3f}"]
                row += [f"{r[k]:.6g}" if s in time_schemes else "" for k in keys]
                w.writerow(row)


# ----------------------------------------------------------------------------
# Plots
# ----------------------------------------------------------------------------
def series(res, s, key):
    return [res[n][s][key] for n in sorted(res)]


def finish(ax, xl, yl, title):
    ax.set(xlabel=xl, ylabel=yl, title=title)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)



def make_figure16_six(cfg, res, outdir):
    """
    Save the three Figure 16 comparisons separately in both linear and
    logarithmic scales: exactly six PNG files.

    (a) total sampled-query workload time vs number of components
    (b) index space vs number of components
    (c) total sampled-query workload time vs index space

    For (c), log mode uses logarithmic scales on both positive axes
    (space and time). For (a) and (b), only the measured Y-axis is
    logarithmic because the X-axis is a discrete component count. All plotted times are seconds, and all schemes
    are BS, cBS and cCS.
    """
    ns = sorted(res)
    mb = 2 ** 20
    paths = []

    panels = [
        {
            "letter": "a",
            "filename": "figure16a_time_vs_components",
            "x": ns,
            "series": lambda scheme: series(res, scheme, "workload_total"),
            "xlabel": "Number of Components",
            "ylabel": "Total sampled-query workload time (seconds)",
            "title": "(a) Time vs Number of Components",
            "positive_y": True,
        },
        {
            "letter": "b",
            "filename": "figure16b_space_vs_components",
            "x": ns,
            "series": lambda scheme: [v / mb for v in series(res, scheme, "space")],
            "xlabel": "Number of Components",
            "ylabel": "Index space (MiB)",
            "title": "(b) Space vs Number of Components",
            "positive_y": True,
        },
        {
            "letter": "c",
            "filename": "figure16c_time_vs_space",
            "x": None,
            "series": lambda scheme: series(res, scheme, "workload_total"),
            "xlabel": "Index space (MiB)",
            "ylabel": "Total sampled-query workload time (seconds)",
            "title": "(c) Time vs Space",
            "positive_y": True,
        },
    ]

    for scale in ("linear", "log"):
        for panel in panels:
            fig, ax = plt.subplots(figsize=(8.5, 5.6))
            for scheme in FIG_SCHEMES:
                fmt, label = STYLE[scheme]
                if panel["letter"] == "c":
                    x_values = [
                        value / mb for value in series(res, scheme, "space")
                    ]
                else:
                    x_values = panel["x"]
                y_values = panel["series"](scheme)

                # Logarithmic axes cannot display zero or negative values.
                if scale == "log":
                    pairs = [
                        (x, y) for x, y in zip(x_values, y_values)
                        if x > 0 and y > 0
                    ]
                    x_plot = [p[0] for p in pairs]
                    y_plot = [p[1] for p in pairs]
                else:
                    x_plot, y_plot = x_values, y_values

                ax.plot(
                    x_plot, y_plot, fmt, label=label,
                    linewidth=2.5, markersize=8
                )

            if scale == "log":
                # (a) and (b): logarithmic Y-axis; (c): log-log because
                # both space and time are positive continuous measurements.
                ax.set_yscale("log")
                if panel["letter"] == "c":
                    ax.set_xscale("log")
            else:
                ax.set_yscale("linear")
                ax.set_ylim(bottom=0)

            ax.set_xlabel(panel["xlabel"])
            ax.set_ylabel(panel["ylabel"] + (" (log scale)" if scale == "log" else ""))
            if scale == "log" and panel["letter"] == "c":
                ax.set_xlabel(panel["xlabel"] + " (log scale)")
            ax.set_title(
                f"{panel['title']} — {scale.capitalize()} Scale\n"
                f"{cfg['name']} (C={cfg['C']:,}; synthetic uniform data)"
            )
            ax.grid(True, which="both", alpha=0.3)
            ax.legend()
            fig.tight_layout()

            filename = f"{panel['filename']}_{scale}.png"
            path = Path(outdir).resolve() / filename
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                # Passing an opened binary handle is more robust on Windows
                # and OneDrive-synced folders than passing a relative string.
                with path.open("wb") as image_file:
                    fig.savefig(image_file, format="png", dpi=180,
                                bbox_inches="tight")
            finally:
                plt.close(fig)
            paths.append(str(path))

    return paths


# ----------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", type=int, choices=(1, 2), default=2)
    ap.add_argument("--n", type=int, default=None,
                    help="number of synthetic records (default: 100000; paper Dataset 2 has 1500000)")
    ap.add_argument("--repeats", type=int, default=2,
                    help="repeat the same sampled query workload this many times for stable total-time measurements")
    ap.add_argument("--sample-step", type=int, default=None,
                    help="evaluate v = 0, step, 2*step, ... (1 = all C values, as in the paper)")
    ap.add_argument("--time-all", action="store_true", help="also time CS, IS, cIS (default: BS, cBS, cCS)")
    ap.add_argument("--no-drop-cache", action="store_true", help="do not call posix_fadvise(DONTNEED)")
    ap.add_argument("--workdir", default=None, help="directory for index files (use a real disk, not tmpfs)")
    ap.add_argument("--out", default=None, help="output directory")
    ap.add_argument("--logy", action="store_true",
                    help="deprecated compatibility flag; both linear and log versions of all three Figure 16 graphs are always generated")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        selftest()
        return
    ds = args.dataset
    cfg = DATASETS[ds]
    N = args.n if args.n is not None else cfg["quick_n"]
    step = args.sample_step or cfg["default_step"]
    outdir = Path(args.out or f"results_ds{ds}_N{N}").expanduser().resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    time_schemes = ALL_SCHEMES if args.time_all else FIG_SCHEMES
    drop = not args.no_drop_cache

    if args.repeats < 1:
        ap.error("--repeats must be at least 1")
    if N < 1 or step < 1:
        ap.error("--n and --sample-step must be positive")
    print(f"{cfg['name']} ({cfg['relation']}.{cfg['attr']}) | {SYN} | "
          f"N={N:,} C={cfg['C']} step={step} repeats={args.repeats}")
    res, vs = run_experiment(cfg, N, step, time_schemes, drop, args.workdir,
                             repeats=args.repeats)
    print_tables(cfg, ds, N, res, vs, time_schemes)
    write_csv(str(outdir / "results_table.csv"), res, time_schemes)
    metadata = {"dataset_id": ds, "dataset": cfg["name"], "relation": cfg["relation"], "attribute": cfg["attr"], "synthetic_data": True, "N": N, "paper_N": cfg["N"], "C": cfg["C"], "sample_step": step, "sampled_predicate_values": vs, "repeats": args.repeats, "repeat_aggregation": "median", "timed_schemes": time_schemes, "cache_drop_requested": drop, "cache_drop_is_best_effort": True, "seed": 42, "storage_units": "MiB (bytes / 2^20)", "note": "Synthetic uniform data; not original TPC-D data."}
    with open(str(outdir / "run_metadata.json"), "w", encoding="utf-8") as mf:
        json.dump(metadata, mf, indent=2)
    # Generate all three Figure 16 panels in both linear and logarithmic
    # Y-axis scales. This produces six graph files in total.
    graph_paths = make_figure16_six(cfg, res, outdir)

    print("\nSaved:", str(outdir / "results_table.csv"))
    print("Saved:", str(outdir / "run_metadata.json"))
    print("\nGenerated six Figure 16 graphs:")
    for graph_path in graph_paths:
        print("  ", graph_path)
    print("\nNOTE: Time panels show the median elapsed time for one complete sampled-query "
          "workload (seconds); space panels show index size (MiB). T_avg per predicate "
          "remains available in results_table.csv.")


if __name__ == "__main__":
    main()