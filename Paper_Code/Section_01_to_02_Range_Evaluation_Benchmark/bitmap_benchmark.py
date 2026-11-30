"""
Benchmark of bitmap index designs from Chan & Ioannidis, "Bitmap Index Design
and Evaluation" (SIGMOD '98).

Designs compared (same data, same queries):
  - Equality-encoded, 1 component   (Value-List index, Fig 1)
  - Equality-encoded, multi-component (Fig 3 style)
  - Range-encoded, 1 component      (Fig 4b)
  - Range-encoded, multi-component  (Fig 4c style)

Range-encoded indexes are evaluated with RangeEval-Opt (Fig 6 of the paper).
Every query result is verified against a plain NumPy scan.

Usage:
    python bitmap_benchmark.py                 # defaults: N=1,000,000, C=100
    python bitmap_benchmark.py --n 2000000 --c 1000
"""
import argparse
import time
import os
import csv
import statistics
import json
import numpy as np

OPS = ["<", "<=", ">", ">=", "=", "!="]


class BitmapIndex:
    def __init__(self, data, base, encoding):
        """
        data     : numpy int array of attribute values in [0, C)
        base     : list <b_n, ..., b_1> as written in the paper
        encoding : 'equality' or 'range'
        """
        self.encoding = encoding
        self.base_paper = list(base)
        self.b = list(reversed(base))          # self.b[0] = b_1 (least significant)
        self.n = len(self.b)
        self.N = len(data)
        
        prod = int(np.prod(self.b))
        assert prod >= data.max() + 1, "base product must cover the cardinality"

        # decompose values into digits (v_1 is least significant)
        digits, rest = [], data.copy()
        for bi in self.b:
            digits.append(rest % bi)
            rest = rest // bi

        # build bitmaps: self.maps[i][j] -> packed uint8 array
        self.maps = []
        for i, bi in enumerate(self.b):
            comp = []
            if encoding == "equality":
                for j in range(bi):
                    comp.append(np.packbits(digits[i] == j))
            else:  # range: B^j = 1 where digit <= j, B^(b-1) not stored
                for j in range(bi - 1):
                    comp.append(np.packbits(digits[i] <= j))
            self.maps.append(comp)

        self.ones = np.packbits(np.ones(self.N, dtype=bool))
        self.scans = 0

    # ---- storage metrics -------------------------------------------------
    def num_bitmaps(self):
        return sum(len(c) for c in self.maps)

    def size_bytes(self):
        return self.num_bitmaps() * (self.N // 8)

    # ---- bitmap access (counts scans) ------------------------------------
    def get(self, i, j):
        self.scans += 1
        return self.maps[i][j]

    def digits_of(self, v):
        d = []
        for bi in self.b:
            d.append(v % bi)
            v //= bi
        return d  # d[0] = v_1

    # ---- query evaluation ------------------------------------------------
    def query(self, op, v, algorithm="opt"):
        if self.encoding == "range":
            return self._range_eval_basic(op, v) if algorithm == "basic" else self._range_eval_opt(op, v)
        return self._equality_eval(op, v)

    def _equality_eval(self, op, v):
        d = self.digits_of(v)
        # compute 'eq' prefix and 'lt' (A < v) bitmaps, high digit -> low digit
        lt = np.zeros_like(self.ones)
        eq = self.ones.copy()
        for i in range(self.n - 1, -1, -1):
            if op in ("<", "<=", ">", ">="):
                if d[i] > 0:
                    part = self.get(i, 0).copy()
                    for j in range(1, d[i]):
                        part |= self.get(i, j)
                    lt |= eq & part
            eq &= self.get(i, d[i])
        if op == "=":
            res = eq
        elif op == "!=":
            res = ~eq
        elif op == "<":
            res = lt
        elif op == "<=":
            res = lt | eq
        elif op == ">":
            res = ~(lt | eq)
        else:  # >=
            res = ~lt
        return res & self.ones


    def _range_eval_basic(self, op, v):
        """RangeEval baseline: construct equality-prefix plus LT/GT bitmap."""
        d = self.digits_of(v)
        eq = self.ones.copy()
        lt = np.zeros_like(self.ones)
        gt = np.zeros_like(self.ones)
        need_lt, need_gt = op in ("<", "<="), op in (">", ">=")
        for i in range(self.n - 1, -1, -1):
            digit, bi = d[i], self.b[i]
            if need_lt and digit > 0:
                lt |= eq & self.get(i, digit - 1)
            if need_gt and digit < bi - 1:
                gt |= eq & ~self.get(i, digit)
            if digit == 0:
                digit_eq = self.get(i, 0)
            elif digit == bi - 1:
                digit_eq = ~self.get(i, bi - 2)
            else:
                digit_eq = self.get(i, digit) & ~self.get(i, digit - 1)
            eq &= digit_eq
        if op == "=": return eq & self.ones
        if op == "!=": return ~eq & self.ones
        if op == "<": return lt & self.ones
        if op == "<=": return (lt | eq) & self.ones
        if op == ">": return gt & self.ones
        if op == ">=": return (gt | eq) & self.ones
        raise ValueError(f"Unknown operator: {op}")

    def _range_eval_opt(self, op, v):
        """Algorithm RangeEval-Opt (Figure 6 of the paper)."""
        # identities: A<v == A<=v-1 ; A>v == not(A<=v) ; A>=v == not(A<=v-1)
        if op in ("<", ">="):
            v -= 1
            if v < 0:   # A < 0 -> empty ; A >= 0 -> all
                return np.zeros_like(self.ones) if op == "<" else self.ones.copy()
        d = self.digits_of(v)
        n, b = self.n, self.b
        B = self.ones.copy()
        if op in ("<", "<=", ">", ">="):
            if d[0] < b[0] - 1:
                B = self.get(0, d[0]).copy()
            for i in range(1, n):
                if d[i] != b[i] - 1:
                    B = B & self.get(i, d[i])
                if d[i] != 0:
                    B = B | self.get(i, d[i] - 1)
        else:
            for i in range(n):
                if d[i] == 0:
                    B = B & self.get(i, 0)
                elif d[i] == b[i] - 1:
                    B = B & ~self.get(i, b[i] - 2)
                else:
                    B = B & (self.get(i, d[i]) ^ self.get(i, d[i] - 1))
        if op in (">", ">=", "!="):
            return ~B & self.ones
        return B & self.ones


def ground_truth(data, op, v):
    m = {"<": data < v, "<=": data <= v, ">": data > v,
         ">=": data >= v, "=": data == v, "!=": data != v}[op]
    return np.packbits(m)


def run(index, data, queries, check=True, algorithm="opt"):
    index.scans = 0
    t0 = time.perf_counter()
    results = [index.query(op, v, algorithm=algorithm) for op, v in queries]
    elapsed = time.perf_counter() - t0
    scans = index.scans
    if check:
        for (op, v), r in zip(queries, results):
            assert np.array_equal(r, ground_truth(data, op, v)), \
                f"WRONG RESULT: {index.encoding} {index.base_paper} A {op} {v}"
    return elapsed, scans


def plot_operator_times(op_times, N, C, out="bitmap_operator_times.png"):
    """Two grouped bar charts: equality-encoded vs 6 operators, range-encoded vs 6 operators."""
    import matplotlib
    matplotlib.use("Agg")          # works without a display; PNG is saved
    import matplotlib.pyplot as plt

    

    fig, axes = plt.subplots(1, 2, figsize=(14, 5.5), sharey=True)
    colors = ["#4C72B0", "#DD8452", "#55A868"]
    width = 0.26
    x = np.arange(len(OPS))

    for ax, enc in zip(axes, ("equality", "range")):
        series = [(key, t) for key, t in op_times.items() if key[0].startswith(enc + "/")]
        local_width = min(width, 0.8 / max(1, len(series)))
        offsets = (np.arange(len(series)) - (len(series)-1)/2) * local_width
        for k, ((_, base), times) in enumerate(series):
            bars = ax.bar(x + offsets[k], times, local_width,
                          label=f"base {base} ({_[len(enc)+1:]})", color=colors[k % len(colors)])
            for r in bars:
                ax.text(r.get_x() + r.get_width() / 2, r.get_height(),
                        f"{r.get_height():.2f}", ha="center", va="bottom", fontsize=7)
        ax.set_xticks(x)
        ax.set_xticklabels(OPS, fontsize=12)
        ax.set_xlabel("Predicate operator")
        ax.set_title(f"{enc.capitalize()}-encoded index")
        ax.grid(axis="y", alpha=0.3)
        ax.legend()
    axes[0].set_ylabel("Avg time per query (ms)")
    fig.suptitle(f"Bitmap index query time by operator  (N = {N:,}, C = {C})", fontsize=14)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    print(f"\nPlot saved to {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=1_000_000, help="number of records")
    ap.add_argument("--c", type=int, default=100, help="attribute cardinality")
    ap.add_argument("--repeat", type=int, default=5, help="timing repetitions; report median")
    ap.add_argument("--out", default="results", help="directory for CSV and plots")
    args = ap.parse_args()

    N, C = args.n, args.c
    if N < 1 or C < 2 or args.repeat < 1:
        ap.error("--n must be positive, --c >= 2, and --repeat >= 1")
    os.makedirs(args.out, exist_ok=True)
    rng = np.random.default_rng(42)
    data = rng.integers(0, C, size=N)

    # base lists in paper order <b_n, ..., b_1>; product must be >= C
    def two_comp(C):
        b1 = int(np.ceil(np.sqrt(C)))
        return [int(np.ceil(C / b1)), b1]

    def three_comp(C):
        b = int(np.ceil(C ** (1 / 3)))
        return [int(np.ceil(C / (b * b))), b, b]

    configs = []
    for enc in ("equality", "range"):
        for base in ([C], two_comp(C), three_comp(C)):
            if enc == "range":
                configs.extend([(enc, base, "basic"), (enc, base, "opt")])
            else:
                configs.append((enc, base, "standard"))

    # all 6C queries: every operator x every value (as in paper Sec 3.2)
    queries = [(op, v) for op in OPS for v in range(C)]

    print(f"N = {N:,} records, C = {C}, queries = {len(queries)} (6C)\n")
    header = (f"{'encoding/algorithm':<20} {'base':<14} {'#bitmaps':>8} {'size(MB)':>9} "
              f"{'avg scans':>10} {'total(s)':>9} {'avg/query(ms)':>14}")
    print(header)
    print("-" * len(header))

    rows = []
    for enc, base, algorithm in configs:
        idx = BitmapIndex(data, base, enc)
        times, scans = [], 0
        for r in range(args.repeat):
            t, scans = run(idx, data, queries, check=(r == 0), algorithm=("opt" if algorithm == "standard" else algorithm))
            times.append(t)
        median_time = statistics.median(times)
        rows.append((enc + "/" + algorithm, base, idx.num_bitmaps(), idx.size_bytes() / (1024**2),
                     scans / len(queries), median_time, median_time / len(queries) * 1e3))
        print(f"{(enc + '/' + algorithm):<20} {str(base):<14} {rows[-1][2]:>8} {rows[-1][3]:>9.2f} "
              f"{rows[-1][4]:>10.2f} {rows[-1][5]:>9.3f} {rows[-1][6]:>14.4f}")
        # scans counter accumulates over repeats; divide accordingly
    print("\n(all results verified against a plain NumPy scan)")

    fastest = min(rows, key=lambda r: r[5])
    smallest = min(rows, key=lambda r: r[2])
    print(f"Fastest : {fastest[0]} {fastest[1]}")
    print(f"Smallest: {smallest[0]} {smallest[1]} ({smallest[2]} bitmaps)")

    # per-operator breakdown
    print("\nAvg time per query (ms) by operator")
    print(f"{'index':<28}" + "".join(f"{op:>9}" for op in OPS))
    op_times = {}   # (encoding, base-string) -> [ms per op, in OPS order]
    for enc, base, algorithm in configs:
        idx = BitmapIndex(data, base, enc)
        line = f"{enc + ' ' + str(base):<28}"
        times = []
        for op in OPS:
            qs = [(o, v) for o, v in queries if o == op]
            t, _ = run(idx, data, qs, check=False, algorithm=("opt" if algorithm == "standard" else algorithm))
            ms = t / len(qs) * 1e3
            times.append(ms)
            line += f"{ms:>9.3f}"
        op_times[(enc + "/" + algorithm, str(base))] = times
        print(line)

    plot_operator_times(op_times, N, C, out=os.path.join(args.out, "bitmap_operator_times.png"))

    with open(os.path.join(args.out, "benchmark_summary.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["encoding_algorithm", "base", "bitmap_count", "payload_size_MiB", "avg_bitmap_array_accesses_per_query", "median_total_seconds", "median_ms_per_query", "repetitions"])
        for row in rows:
            w.writerow([row[0], str(row[1]), row[2], row[3], row[4], row[5], row[6], args.repeat])
    with open(os.path.join(args.out, "run_metadata.json"), "w", encoding="utf-8") as f:
        json.dump({"N": N, "C": C, "seed": 42, "queries": len(queries), "repetitions": args.repeat, "aggregation": "median", "data": "synthetic uniform integers", "timing_note": "correctness checked on first repetition; bitmap-array access count is not physical I/O"}, f, indent=2)
    print(f"CSV saved to {os.path.join(args.out, 'benchmark_summary.csv')}")


if __name__ == "__main__":
    main()
