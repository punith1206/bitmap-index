"""
Section 10: Effect of Buffering on Space-Time Tradeoff
Chan & Ioannidis, "Bitmap Index Design and Evaluation"

Implements:
- Theorem 10.1: priority-based bitmap buffer assignment
- Equation (5): expected number of bitmap scans
- Figure 17: Pareto space-time frontiers for m buffered bitmaps
- Theorem 10.2: construction of the time-optimal index
- Approximate knee characterization printed and marked on the plot

Important:
The candidate generator below enumerates nondecreasing base lists whose
product first reaches C. This is a useful bounded candidate family, but it
is NOT a proof that every possible index has been enumerated. The plotted
frontier should therefore be described as the frontier among generated
candidates, not a mathematically exhaustive global frontier.
"""

import math
import argparse
import csv
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

C = 1000
M_VALUES = list(range(7))       # m = 0, 1, ..., 6
MAX_SPACE = 200                 # Figure 17 horizontal range
MAX_COMPONENTS = 8


def enumerate_indexes(C, max_space=MAX_SPACE,
                      max_components=MAX_COMPONENTS):
    """
    Generate a practical candidate family of nondecreasing base lists.
    Each list stops at the first component that makes product >= C.

    This keeps the search tractable. It does not enumerate every possible
    redundant decomposition with extra components after cardinality coverage;
    therefore the resulting Pareto frontier is for this candidate family,
    not a proof of the global frontier over all conceivable indexes.
    """
    indexes = set()

    def dfs(bases, product, used_space):
        if product >= C:
            indexes.add(tuple(bases))
            return

        if len(bases) >= max_components:
            return

        min_base = bases[-1] if bases else 2
        remaining = max_space - used_space
        # A base larger than ceil(C/product) is unnecessary at this
        # final step: it would only increase space without adding coverage.
        max_base = min(remaining + 1, math.ceil(C / product))
        for b in range(min_base, max_base + 1):
            new_space = used_space + (b - 1)
            if new_space > max_space:
                break
            dfs(bases + [b], min(C, product * b), new_space)

    dfs([], 1, 0)
    return [list(x) for x in sorted(indexes,
                                    key=lambda x: (sum(v - 1 for v in x),
                                                   len(x), x))]


def buffer_assignment(bases, m):
    """
    Theorem 10.1 priority policy.
    bases are ordered b1 <= b2 <= ... <= bn.
    Returns f=[f1,...,fn], where fi is the number of useful bitmaps
    buffered from component i. Each component has bi-1 useful bitmaps.
    """
    if not bases:
        if m == 0:
            return []
        raise ValueError("Cannot buffer bitmaps from an empty index.")

    capacity = sum(b - 1 for b in bases)
    if not 0 <= m <= capacity:
        raise ValueError(f"m={m} exceeds index bufferable capacity {capacity}")

    b1 = bases[0]
    # Paper: X = { i : 1 < i <= n and bi <= (3/2)b1 }.
    X = [i for i in range(1, len(bases))
         if bases[i] <= 1.5 * b1]
    X_prime = [i for i in range(len(bases)) if i not in X]

    # Within each set, smaller bases have higher priority.
    # Python's stable sort preserves component order for equal bases.
    priority = (sorted(X, key=lambda i: bases[i]) +
                sorted(X_prime, key=lambda i: bases[i]))

    f = [0] * len(bases)
    left = m
    for i in priority:
        take = min(bases[i] - 1, left)
        f[i] = take
        left -= take
        if left == 0:
            break

    assert sum(f) == m
    assert all(0 <= f[i] < bases[i] for i in range(len(bases)))
    return f


def expected_scans(bases, f):
    """Equation (5) from the paper."""
    if len(bases) != len(f) or not bases:
        raise ValueError("bases and f must have the same nonzero length")
    n = len(bases)
    if any(not (0 <= f[i] < bases[i]) for i in range(n)):
        raise ValueError("Each fi must satisfy 0 <= fi < bi")
    if sum(f) < 0:
        raise ValueError("Invalid buffer assignment")

    summation = sum((1 + f[i]) / bases[i] for i in range(n))
    return 2 * (
        n - summation
        + (1 / 3) * ((1 + f[0]) / bases[0] - 1)
    )


def space(bases):
    """Number of stored range-encoded bitmaps: sum_i (bi - 1)."""
    return sum(b - 1 for b in bases)


def pareto_frontier(points):
    """Keep points not dominated in both space and expected scan count."""
    points = sorted(points, key=lambda p: (p[0], p[1]))
    frontier = []
    best_time = float("inf")
    for s, t, bases in points:
        if t < best_time - 1e-12:
            frontier.append((s, t, bases))
            best_time = t
    return frontier


def theorem_10_2_index(C, m):
    """
    Theorem 10.2:
    For m > 0, the time-optimal index has m components:
    <2,...,2, ceil(C / 2^(m-1))>, with m-1 twos.
    """
    if m <= 0:
        raise ValueError("Theorem 10.2 applies when m > 0")
    return [2] * (m - 1) + [math.ceil(C / (2 ** (m - 1)))]


def approximate_knee(C, m):
    """
    Approximate knee characterization printed below Figure 17.

    Uses:
      C' = ceil(C / 2^m)
      b1 = ceil(sqrt(C'))
      b2 = ceil(C' / b1)
      delta = max(0, floor((b2-b1 + sqrt((b2+b1)^2 - 4C')) / 2))

    The paper's bracket notation is rendered here as ceiling for C', b1,
    b2 and floor for delta.
    """
    C_prime = math.ceil(C / (2 ** m))
    b1 = math.ceil(math.sqrt(C_prime))
    b2 = math.ceil(C_prime / b1)

    discriminant = (b2 + b1) ** 2 - 4 * C_prime
    # Guard against tiny negative floating-point error.
    discriminant = max(0.0, float(discriminant))
    delta = max(
        0,
        math.floor((b2 - b1 + math.sqrt(discriminant)) / 2)
    )

    # Paper's displayed order: m twos, then b2-delta, b1+delta.
    pair = [b2 - delta, b1 + delta]
    # Keep the conventional nondecreasing base order.
    pair.sort()
    bases = [2] * m + pair
    return bases, C_prime, b1, b2, delta


def main():
    ap = argparse.ArgumentParser(description="Section 10 buffering experiment (Figure 17)")
    ap.add_argument("--C", type=int, default=C)
    ap.add_argument("--max-space", type=int, default=MAX_SPACE)
    ap.add_argument("--max-components", type=int, default=MAX_COMPONENTS)
    ap.add_argument("--out", default="results")
    args = ap.parse_args()
    if args.C < 2 or args.max_space < 1 or args.max_components < 1:
        ap.error("C >= 2, max-space >= 1 and max-components >= 1 are required")
    c_value = args.C
    os.makedirs(args.out, exist_ok=True)
    indexes = enumerate_indexes(c_value, args.max_space, args.max_components)
    print(f"Generated {len(indexes)} candidate indexes "
          f"(space <= {args.max_space}, components <= {args.max_components}).")
    print("Note: this is a bounded candidate family, not a proof of "
          "exhaustive enumeration of every possible index.")

    results = {}
    for m in M_VALUES:
        points = []
        for bases in indexes:
            s = space(bases)
            if m > s:
                continue
            f = buffer_assignment(bases, m)
            t = expected_scans(bases, f)
            points.append((s, t, bases))
        results[m] = pareto_frontier(points)

    # Sanity check from the paper discussion: 10 binary components, m=0.
    check = expected_scans([2] * 10, [0] * 10)
    print(f"\nSanity check <2,...,2> (10 components), m=0: {check:.3f}")

    # Verify buffer assignment constraints for every plotted candidate.
    for m in M_VALUES:
        for bases in indexes:
            if m <= space(bases):
                f = buffer_assignment(bases, m)
                assert sum(f) == m
                assert all(0 <= f[i] < bases[i] for i in range(len(bases)))

    # Theorem 10.2 results.
    print("\nTheorem 10.2 candidate indexes:")
    print("m | bases | space (# bitmaps) | expected scans")
    for m in range(1, max(M_VALUES) + 1):
        bases = theorem_10_2_index(c_value, m)
        f = buffer_assignment(bases, m)
        print(f"{m} | {bases} | {space(bases)} | "
              f"{expected_scans(bases, f):.4f}")

    # Approximate knee results.
    knees = {}
    print("\nApproximate knee characterization:")
    print("m | bases | space (# bitmaps) | expected scans")
    for m in M_VALUES:
        bases, C_prime, b1, b2, delta = approximate_knee(c_value, m)
        # A valid assignment requires m <= available bitmap count.
        if m <= space(bases):
            f = buffer_assignment(bases, m)
            t = expected_scans(bases, f)
            knees[m] = (space(bases), t, bases)
            print(f"{m} | {bases} | {space(bases)} | {t:.4f} "
                  f"(C'={C_prime}, b1={b1}, b2={b2}, delta={delta})")
        else:
            print(f"{m} | {bases} | invalid buffer capacity for m={m}")

    # Figure 17 recreation.
    fig, ax = plt.subplots(figsize=(9, 6))
    for m in M_VALUES:
        frontier = results[m]
        xs = [p[0] for p in frontier]
        ys = [p[1] for p in frontier]
        ax.plot(xs, ys, marker="o", markersize=3, linewidth=1.2,
                label=f"m={m}")

        # Mark approximate knee if it lies within the displayed axes.
        if m in knees:
            ks, kt, _ = knees[m]
            ax.scatter([ks], [kt], marker="*", s=95,
                       edgecolors="black", linewidths=0.5, zorder=5)

    ax.set_xlim(0, args.max_space)
    ax.set_ylim(bottom=0)
    ax.set_xlabel("Space (Number of Bitmaps)")
    ax.set_ylabel("Expected Number of Bitmap Scans")
    ax.set_title(f"Figure 17 recreation: Space-Time Tradeoff, C={c_value}")
    ax.grid(alpha=0.3)
    ax.legend(title="Number of buffered bitmaps")
    ax.text(
        0.99, 0.02,
        "Stars = approximate knee estimates",
        transform=ax.transAxes, ha="right", va="bottom", fontsize=8
    )
    plt.tight_layout()
    fig_path = os.path.join(args.out, "figure17.png")
    fig.savefig(fig_path, dpi=180, bbox_inches="tight")
    plt.close(fig)

    # Machine-readable candidate, frontier, and theoretical-knee results.
    csv_path = os.path.join(args.out, "section10_results.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["record_type", "m", "bases", "buffer_assignment_f", "space_bitmaps", "expected_scans", "is_frontier", "is_approx_knee", "nearest_frontier_space", "nearest_frontier_scans"])
        for m in M_VALUES:
            frontier = results[m]
            frontier_bases = {tuple(p[2]) for p in frontier}
            knee = knees.get(m)
            for bases in indexes:
                if m > space(bases):
                    continue
                f_assign = buffer_assignment(bases, m)
                scans = expected_scans(bases, f_assign)
                nearest = min(frontier, key=lambda p: abs(p[0]-space(bases)) + abs(p[1]-scans)) if frontier else None
                writer.writerow(["candidate", m, repr(bases), repr(f_assign), space(bases), scans,
                                 tuple(bases) in frontier_bases, bool(knee and tuple(knee[2]) == tuple(bases)),
                                 nearest[0] if nearest else "", nearest[1] if nearest else ""])
            for bases in [theorem_10_2_index(c_value, m)] if m > 0 else []:
                f_assign = buffer_assignment(bases, m)
                writer.writerow(["theorem_10_2", m, repr(bases), repr(f_assign), space(bases), expected_scans(bases, f_assign), False, False, "", ""])
            if knee:
                bases = knee[2]
                writer.writerow(["approximate_knee", m, repr(bases), repr(buffer_assignment(bases, m)), knee[0], knee[1], tuple(bases) in frontier_bases, True, "", ""])
    print(f"\nSaved figure: {fig_path}")
    print(f"Saved CSV: {csv_path}")

    # Print a few frontier points for m=2, including their base lists.
    if 2 in results:
        print("\nFirst 10 Pareto-frontier points for m=2:")
        for s, t, bases in results[2][:10]:
            print(f"space={s:4d}, scans={t:.4f}, bases={bases}")


if __name__ == "__main__":
    main()
