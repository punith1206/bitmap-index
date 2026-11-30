"""
Bitmap Index Design and Evaluation
Based on Chan & Ioannidis, SIGMOD 1998, Sections 3, 4 and 5.

One-file experimental reproduction:
  PART 3: RangeEval vs RangeEval-Opt (Figure 8 style)
  PART 4: Space/time cost model and space-time plots
  PART 5: Equality encoding vs range encoding

Run:
    python bitmap_paper_experiments.py
    python bitmap_paper_experiments.py --n 100000 --cardinalities 50 100 1000
    python bitmap_paper_experiments.py --n 200000 --cardinalities 100 --skip-correctness

Requirements:
    pip install numpy matplotlib

Important:
- Figure 8 in the paper uses C=100 and uniform-base range indexes,
  varying base b from 2 through C.
- This program reproduces the same experiment structure and metrics.
- Exact curves need not numerically match the 1998 paper because data size,
  hardware, bitmap representation, and implementation language differ.
- The paper's Section 4 time metric is expected bitmap scans, not wall-clock time.
"""

import argparse
import csv
import math
import os
import time
from dataclasses import dataclass

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OPS = ["<", "<=", ">", ">=", "=", "!="]


# ================================================================
# COMMON BITMAP INDEX IMPLEMENTATION
# ================================================================

@dataclass
class Counts:
    scans: int = 0
    ands: int = 0
    ors: int = 0
    xors: int = 0
    nots: int = 0

    @property
    def logical_ops(self):
        return self.ands + self.ors + self.xors + self.nots


class BitmapIndex:
    """
    base is written in paper order <b_n,...,b_1>.
    Internally digits are stored least-significant component first.
    For range encoding, component bitmap j represents digit <= j.
    The final (all-ones) bitmap is implicit and is not stored.
    """

    def __init__(self, data, base, encoding):
        if encoding not in ("equality", "range"):
            raise ValueError("encoding must be 'equality' or 'range'")
        if not base or any(int(x) < 2 for x in base):
            raise ValueError("Every component base must be >= 2")

        self.data = np.asarray(data, dtype=np.int64)
        self.base_paper = list(map(int, base))
        self.b = list(reversed(self.base_paper))
        self.n = len(self.b)
        self.N = len(self.data)
        self.encoding = encoding
        self.counts = Counts()

        if int(np.prod(self.b, dtype=object)) < int(self.data.max()) + 1:
            raise ValueError("Base product does not cover the data values")

        rest = self.data.copy()
        self.digits = []
        for bi in self.b:
            self.digits.append(rest % bi)
            rest //= bi

        self.maps = []
        for i, bi in enumerate(self.b):
            if encoding == "equality":
                component = [np.packbits(self.digits[i] == j)
                             for j in range(bi)]
            else:
                component = [np.packbits(self.digits[i] <= j)
                             for j in range(bi - 1)]
            self.maps.append(component)

        self.ones = np.packbits(np.ones(self.N, dtype=bool))
        self.zeros = np.zeros_like(self.ones)

    def num_bitmaps(self):
        return sum(len(component) for component in self.maps)

    def size_bytes(self):
        # Exact payload bytes for the packed bitmap arrays; excludes Python overhead.
        return self.num_bitmaps() * ((self.N + 7) // 8)

    def reset_counts(self):
        self.counts = Counts()

    def get(self, i, j):
        if j < 0 or j >= len(self.maps[i]):
            raise IndexError(f"Bitmap ({i},{j}) does not exist")
        self.counts.scans += 1
        return self.maps[i][j]

    def AND(self, a, b):
        self.counts.ands += 1
        return np.bitwise_and(a, b)

    def OR(self, a, b):
        self.counts.ors += 1
        return np.bitwise_or(a, b)

    def XOR(self, a, b):
        self.counts.xors += 1
        return np.bitwise_xor(a, b)

    def NOT(self, a):
        self.counts.nots += 1
        return np.bitwise_and(np.bitwise_not(a), self.ones)

    def digits_of(self, value):
        if value < 0:
            raise ValueError("Query value must be nonnegative")
        d = []
        for bi in self.b:
            d.append(value % bi)
            value //= bi
        if value:
            raise ValueError("Query value is outside the index base")
        return d

    def query(self, op, value, algorithm="opt"):
        if self.encoding == "equality":
            return self._equality_query(op, value)
        if algorithm == "legacy":
            return self._range_eval(op, value)
        return self._range_eval_opt(op, value)

    # ---------------- Equality encoding query algorithm ----------------

    def _equality_query(self, op, value):
        d = self.digits_of(value)
        eq = self.ones.copy()
        lt = self.zeros.copy()

        # Compare mixed-radix digits from most significant to least significant.
        for i in range(self.n - 1, -1, -1):
            if op in ("<", "<=", ">", ">=") and d[i] > 0:
                part = self.zeros.copy()
                for j in range(d[i]):
                    part = self.OR(part, self.get(i, j))
                lt = self.OR(lt, self.AND(eq, part))
            eq = self.AND(eq, self.get(i, d[i]))

        if op == "=":
            return eq
        if op == "!=":
            return self.NOT(eq)
        if op == "<":
            return lt
        if op == "<=":
            return self.OR(lt, eq)
        if op == ">":
            return self.NOT(self.OR(lt, eq))
        if op == ">=":
            return self.NOT(lt)
        raise ValueError("Unknown operator")

    # ---------------- RangeEval: original two-intermediate approach -----

    def _range_eval(self, op, value):
        """
        RangeEval-style evaluation.

        It builds the equality prefix bitmap EQ and, for range predicates,
        the relevant LT or GT bitmap. This is the original strategy described
        in Section 3: a range predicate needs EQ plus LT/GT, unlike Opt.
        """
        d = self.digits_of(value)
        eq = self.ones.copy()
        lt = self.zeros.copy()
        gt = self.zeros.copy()

        need_lt = op in ("<", "<=")
        need_gt = op in (">", ">=")

        for i in range(self.n - 1, -1, -1):
            digit = d[i]
            bi = self.b[i]

            # Values with this prefix and a smaller digit.
            if need_lt and digit > 0:
                # In range encoding, digit < d means bitmap d-1.
                smaller = self.get(i, digit - 1)
                lt = self.OR(lt, self.AND(eq, smaller))

            # Values with this prefix and a greater digit.
            if need_gt and digit < bi - 1:
                # digit > d means NOT(bitmap d), since bitmap d means <= d.
                greater = self.NOT(self.get(i, digit))
                gt = self.OR(gt, self.AND(eq, greater))

            # Update equality prefix: digit == d.
            if digit == 0:
                digit_eq = self.get(i, 0)
            elif digit == bi - 1:
                digit_eq = self.NOT(self.get(i, bi - 2))
            else:
                digit_eq = self.XOR(self.get(i, digit),
                                    self.get(i, digit - 1))
            eq = self.AND(eq, digit_eq)

        if op == "=":
            return eq
        if op == "!=":
            return self.NOT(eq)
        if op == "<":
            return lt
        if op == "<=":
            return self.OR(lt, eq)
        if op == ">":
            return gt
        if op == ">=":
            return self.OR(gt, eq)
        raise ValueError("Unknown operator")

    # ---------------- RangeEval-Opt: Figure 6 strategy ------------------

    def _range_eval_opt(self, op, value):
        # Convert < and >= into <= predicates at value-1.
        complement_result = op in (">", ">=", "!=")
        if op in ("<", ">="):
            value -= 1
            if value < 0:
                return self.zeros.copy() if op == "<" else self.ones.copy()

        d = self.digits_of(value)
        B = self.ones.copy()

        if op in ("<", "<=", ">", ">="):
            # Build A <= value using the optimized range algorithm.
            if d[0] < self.b[0] - 1:
                B = self.get(0, d[0]).copy()

            for i in range(1, self.n):
                if d[i] != self.b[i] - 1:
                    B = self.AND(B, self.get(i, d[i]))
                if d[i] != 0:
                    B = self.OR(B, self.get(i, d[i] - 1))
        else:
            # Equality: intersect the equality bitmap for every component.
            for i in range(self.n):
                bi = self.b[i]
                if d[i] == 0:
                    B = self.AND(B, self.get(i, 0))
                elif d[i] == bi - 1:
                    B = self.AND(B, self.NOT(self.get(i, bi - 2)))
                else:
                    x = self.XOR(self.get(i, d[i]),
                                 self.get(i, d[i] - 1))
                    B = self.AND(B, x)

        if complement_result:
            return self.NOT(B)
        return B


def truth_bitmap(data, op, value):
    mask = {
        "<": data < value,
        "<=": data <= value,
        ">": data > value,
        ">=": data >= value,
        "=": data == value,
        "!=": data != value,
    }[op]
    return np.packbits(mask)


def make_queries(C):
    # Paper's query space: all six operators x every predicate value 0..C-1.
    return [(op, v) for op in OPS for v in range(C)]


def evaluate(index, queries, data, check=True, algorithm="opt"):
    index.reset_counts()
    if check:
        for op, value in queries:
            result = index.query(op, value, algorithm=algorithm)
            expected = truth_bitmap(data, op, value)
            if not np.array_equal(result, expected):
                raise AssertionError(
                    f"Wrong result: {index.encoding}, base={index.base_paper}, "
                    f"op={op}, value={value}"
                )
    index.reset_counts()
    start = time.perf_counter()
    for op, value in queries:
        index.query(op, value, algorithm=algorithm)
    elapsed = time.perf_counter() - start
    c = index.counts
    return {
        "seconds": elapsed,
        "avg_ms": elapsed / len(queries) * 1000,
        "avg_scans": c.scans / len(queries),
        "avg_bitmap_ops": c.logical_ops / len(queries),
        "avg_and": c.ands / len(queries),
        "avg_or": c.ors / len(queries),
        "avg_xor": c.xors / len(queries),
        "avg_not": c.nots / len(queries),
        "total_scans": c.scans,
        "total_bitmap_ops": c.logical_ops,
    }


# ================================================================
# PART 3: RANGE EVAL vs RANGE EVAL-OPT (PAPER FIGURE 8 STYLE)
# ================================================================

def part3(data, C, outdir, check=True):
    print("\n" + "=" * 76)
    print(f"PART 3 — RangeEval vs RangeEval-Opt (C={C})")
    print("=" * 76)
    queries = make_queries(C)
    rows = []

    # Paper Figure 8: uniform-base range indexes, base b = 2,...,C.
    for b in range(2, C + 1):
        # Uniform base <b,...,b>; only retain configurations covering C.
        n = math.ceil(math.log(C, b)) if b > 1 else 1
        base = [b] * n
        while math.prod(base) < C:
            base.insert(0, b)
        # Paper's Figure 8 is specifically the uniform-base family.
        idx_legacy = BitmapIndex(data, base, "range")
        legacy = evaluate(idx_legacy, queries, data, check=check, algorithm="legacy")

        idx_opt = BitmapIndex(data, base, "range")
        opt = evaluate(idx_opt, queries, data, check=check, algorithm="opt")

        rows.append({
            "C": C, "base_number": b, "components": n,
            "base": str(base),
            "legacy_scans": legacy["avg_scans"],
            "opt_scans": opt["avg_scans"],
            "legacy_ops": legacy["avg_bitmap_ops"],
            "opt_ops": opt["avg_bitmap_ops"],
            "legacy_ms": legacy["avg_ms"],
            "opt_ms": opt["avg_ms"],
        })

    path = os.path.join(outdir, f"part3_rangeeval_C{C}.csv")
    write_csv(path, rows)

    # Figure 8-style: two side-by-side plots against base number.
    x = [r["base_number"] for r in rows]
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    axes[0].plot(x, [r["legacy_scans"] for r in rows],
                 label="RangeEval", marker="o", markersize=3,
                 linestyle="--", linewidth=2.0, alpha=0.9)
    axes[0].plot(x, [r["opt_scans"] for r in rows],
                 label="RangeEval-Opt", marker="s", markersize=3,
                 linestyle="-", linewidth=1.8, alpha=0.9)
    axes[0].set_title("(a) Average Number of Bitmap Scans")
    axes[0].set_xlabel("Base number")
    axes[0].set_ylabel("Average scans per query")
    axes[0].grid(True, alpha=0.3)
    axes[0].legend()

    axes[1].plot(x, [r["legacy_ops"] for r in rows],
                 label="RangeEval", marker="o", markersize=3,
                 linestyle="--", linewidth=2.0, alpha=0.9)
    axes[1].plot(x, [r["opt_ops"] for r in rows],
                 label="RangeEval-Opt", marker="s", markersize=3,
                 linestyle="-", linewidth=1.8, alpha=0.9)
    axes[1].set_title("(b) Average Number of Bitmap Operations")
    axes[1].set_xlabel("Base number")
    axes[1].set_ylabel("Average logical operations per query")
    axes[1].grid(True, alpha=0.3)
    axes[1].legend()

    fig.suptitle(f"RangeEval vs RangeEval-Opt (C={C}, {len(queries)} queries)")
    fig.tight_layout()
    png = os.path.join(outdir, f"part3_figure8_style_C{C}.png")
    fig.savefig(png, dpi=180)
    plt.close(fig)

    # Paper claims and measured comparison for range predicates only.
    range_ops = ("<", "<=", ">", ">=")
    range_queries = [(op, v) for op in range_ops for v in range(C)]
    summary = []
    for algorithm in ("legacy", "opt"):
        idx = BitmapIndex(data, [C], "range")
        idx.reset_counts()
        start = time.perf_counter()
        for op, v in range_queries:
            idx.query(op, v, algorithm=algorithm)
        elapsed = time.perf_counter() - start
        summary.append((algorithm, idx.counts.scans / len(range_queries),
                        idx.counts.logical_ops / len(range_queries),
                        elapsed / len(range_queries) * 1000))

    print("Range-predicate-only comparison, single-component base [C]:")
    for name, scans, ops, ms in summary:
        print(f"  {name:8s}: scans/query={scans:.4f}, "
              f"bitmap-ops/query={ops:.4f}, wall-ms/query={ms:.5f}")
    if summary[1][2] > 0:
        reduction = 100 * (1 - summary[1][2] / summary[0][2])
        print(f"  Measured bitmap-operation reduction: {reduction:.2f}%")
    print(f"Saved: {png}")
    print(f"Saved: {path}")
    return rows


# ================================================================
# PART 4: SPACE-TIME COST MODEL
# ================================================================

def make_decompositions(C):
    """Representative decompositions for comparing component counts."""
    configs = []
    configs.append([C])

    # Two components, approximately balanced.
    b1 = math.ceil(math.sqrt(C))
    configs.append([math.ceil(C / b1), b1])

    # Three components, approximately balanced.
    b = math.ceil(C ** (1 / 3))
    configs.append([math.ceil(C / (b * b)), b, b])

    # Binary decomposition: many small components.
    binary = [2] * math.ceil(math.log2(C))
    configs.append(binary)

    # Remove duplicate bases while preserving order.
    unique = []
    for x in configs:
        if x not in unique and math.prod(x) >= C:
            unique.append(x)
    return unique


def part4(data, C, outdir, check=True):
    print("\n" + "=" * 76)
    print(f"PART 4 — Space-time cost model (C={C})")
    print("=" * 76)
    queries = make_queries(C)
    rows = []

    for encoding in ("equality", "range"):
        for base in make_decompositions(C):
            idx = BitmapIndex(data, base, encoding)
            result = evaluate(idx, queries, data, check=check)
            rows.append({
                "C": C, "encoding": encoding, "base": str(base),
                "components": len(base),
                "number_of_bitmaps": idx.num_bitmaps(),
                "bitmap_payload_bytes": idx.size_bytes(),
                "bitmap_payload_MB": idx.size_bytes() / 1_000_000,
                "expected_scans_per_query": result["avg_scans"],
                "avg_bitmap_operations_per_query": result["avg_bitmap_ops"],
                "wall_time_ms_per_query": result["avg_ms"],
            })

    path = os.path.join(outdir, f"part4_cost_model_C{C}.csv")
    write_csv(path, rows)

    # The paper's theoretical space-time graph: x = space, y = expected scans.
    fig, ax = plt.subplots(figsize=(8, 6))
    for encoding, marker in (("equality", "o"), ("range", "s")):
        subset = [r for r in rows if r["encoding"] == encoding]
        ax.plot([r["number_of_bitmaps"] for r in subset],
                [r["expected_scans_per_query"] for r in subset],
                marker=marker, label=encoding.capitalize() + " encoding")
        for r in subset:
            ax.annotate(f'{r["components"]} comp.',
                        (r["number_of_bitmaps"], r["expected_scans_per_query"]),
                        fontsize=7, xytext=(4, 4), textcoords="offset points")
    ax.set_xlabel("Space: number of stored bitmaps")
    ax.set_ylabel("Time metric: expected bitmap scans/query")
    ax.set_title(f"Space-Time Tradeoff (C={C})")
    ax.grid(True, alpha=0.3)
    ax.legend()
    fig.tight_layout()
    png = os.path.join(outdir, f"part4_space_time_C{C}.png")
    fig.savefig(png, dpi=180)
    plt.close(fig)

    print(f"{'encoding':10s} {'base':18s} {'bitmaps':>9s} "
          f"{'MB':>9s} {'scans/query':>13s} {'ops/query':>12s}")
    for r in rows:
        print(f"{r['encoding']:10s} {r['base']:18s} "
              f"{r['number_of_bitmaps']:9d} "
              f"{r['bitmap_payload_MB']:9.3f} "
              f"{r['expected_scans_per_query']:13.4f} "
              f"{r['avg_bitmap_operations_per_query']:12.4f}")

    print(f"Saved: {png}")
    print(f"Saved: {path}")
    return rows


# ================================================================
# PART 5: EQUALITY ENCODING vs RANGE ENCODING
# ================================================================

def part5(data, C, outdir, check=True):
    print("\n" + "=" * 76)
    print(f"PART 5 — Equality encoding vs Range encoding (C={C})")
    print("=" * 76)

    # Use the same representative bases for both encodings.
    bases = make_decompositions(C)
    rows = []
    for base in bases:
        for encoding in ("equality", "range"):
            idx = BitmapIndex(data, base, encoding)
            all_result = evaluate(idx, make_queries(C), data, check=check)

            per_op = {}
            for op in OPS:
                qs = [(op, v) for v in range(C)]
                op_result = evaluate(idx, qs, data, check=check)
                per_op[op] = op_result["avg_ms"]

            rows.append({
                "C": C, "base": str(base), "components": len(base),
                "encoding": encoding,
                "number_of_bitmaps": idx.num_bitmaps(),
                "bitmap_payload_bytes": idx.size_bytes(),
                "avg_scans_all_queries": all_result["avg_scans"],
                "avg_bitmap_ops_all_queries": all_result["avg_bitmap_ops"],
                "avg_ms_all_queries": all_result["avg_ms"],
                **{f"ms_{op}": per_op[op] for op in OPS},
            })

    path = os.path.join(outdir, f"part5_encoding_comparison_C{C}.csv")
    write_csv(path, rows)

    # Plot per-operator wall-clock time, grouped by encoding and decomposition.
    labels = [f"{r['encoding']}\n{r['base']}" for r in rows]
    fig, ax = plt.subplots(figsize=(max(10, len(rows) * 0.8), 6))
    x = np.arange(len(rows))
    width = 0.12
    for k, op in enumerate(OPS):
        vals = [r[f"ms_{op}"] for r in rows]
        ax.bar(x + (k - 2.5) * width, vals, width, label=op)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=35, ha="right", fontsize=8)
    ax.set_ylabel("Average query time (ms)")
    ax.set_title(f"Equality vs Range Encoding by Predicate (C={C})")
    ax.grid(axis="y", alpha=0.3)
    ax.legend(title="Operator")
    fig.tight_layout()
    png = os.path.join(outdir, f"part5_operator_comparison_C{C}.png")
    fig.savefig(png, dpi=180)
    plt.close(fig)

    print("Summary across all six predicate operators:")
    print(f"{'encoding':10s} {'base':18s} {'bitmaps':>9s} "
          f"{'scans':>10s} {'ops':>10s} {'ms/query':>12s}")
    for r in rows:
        print(f"{r['encoding']:10s} {r['base']:18s} "
              f"{r['number_of_bitmaps']:9d} "
              f"{r['avg_scans_all_queries']:10.4f} "
              f"{r['avg_bitmap_ops_all_queries']:10.4f} "
              f"{r['avg_ms_all_queries']:12.5f}")

    # Explicitly answer the project comparison questions from measurements.
    fastest = min(rows, key=lambda r: r["avg_ms_all_queries"])
    smallest = min(rows, key=lambda r: r["number_of_bitmaps"])
    print("\nAnswers from this run:")
    print(f"  Fastest measured configuration: {fastest['encoding']} "
          f"base={fastest['base']} ({fastest['avg_ms_all_queries']:.5f} ms/query)")
    print(f"  Smallest configuration: {smallest['encoding']} "
          f"base={smallest['base']} ({smallest['number_of_bitmaps']} bitmaps)")

    for op in OPS:
        best = min(rows, key=lambda r: r[f"ms_{op}"])
        print(f"  Fastest for {op:2s}: {best['encoding']} base={best['base']} "
              f"({best[f'ms_{op}']:.5f} ms/query)")

    print(f"Saved: {png}")
    print(f"Saved: {path}")
    return rows


# ================================================================
# UTILITIES / MAIN
# ================================================================

def write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(
        description="Reproduce experiments related to paper Sections 3, 4 and 5")
    parser.add_argument("--n", type=int, default=100_000,
                        help="number of records (arbitrary positive N; bitmaps are padded as needed)")
    parser.add_argument("--cardinalities", type=int, nargs="+",
                        default=[100], help="e.g. 50 100 1000")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", default="bitmap_paper_results")
    parser.add_argument("--skip-correctness", action="store_true",
                        help="skip NumPy result verification for faster runs")
    args = parser.parse_args()

    N = args.n
    if N < 1:
        raise ValueError("N must be positive")
    os.makedirs(args.out, exist_ok=True)
    rng = np.random.default_rng(args.seed)

    print("BITMAP INDEX PAPER EXPERIMENTS")
    print(f"Records N={N:,}; cardinalities={args.cardinalities}; seed={args.seed}")
    print(f"Results folder: {os.path.abspath(args.out)}")
    print("Data values are generated uniformly from 0 through C-1.")

    all_rows = []
    for C in args.cardinalities:
        if C < 2:
            raise ValueError("Each cardinality must be >= 2")
        data = rng.integers(0, C, size=N, dtype=np.int64)
        check = not args.skip_correctness

        # Separate parts, all in this same Python file.
        p3 = part3(data, C, args.out, check=check)
        p4 = part4(data, C, args.out, check=check)
        p5 = part5(data, C, args.out, check=check)
        all_rows.extend(p4)
        all_rows.extend(p5)

    print("\n" + "=" * 76)
    print("EXPERIMENTS COMPLETED")
    print("=" * 76)
    print("The output folder contains CSV tables and PNG graphs.")
    print("Use C=100 for the closest reproduction of the paper's Figure 8 setup.")
    print("Use --cardinalities 50 100 1000 to test all three cardinalities")
    print("reported in the paper's Section 3.2.")
    print("\nReminder: compare trends and measured metrics, not exact milliseconds.")
    print("The original paper's hardware and implementation environment differ.")


if __name__ == "__main__":
    main()
