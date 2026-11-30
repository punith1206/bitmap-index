"""
Section 8 of Chan & Ioannidis (SIGMOD'98): the time-optimal bitmap index UNDER A SPACE CONSTRAINT.

Question answered here (point B of the paper's Figure 2):
    "I can afford at most M bitmaps. Which range-encoded index is the fastest?"

What this script does
  1. Cost model from the paper (range-encoded index, base <b_n,...,b_1>):
        Space(I) = sum (b_i - 1)                                   (Eq. 3)
        Time(I)  = 2 * ( n - sum 1/b_i + (1/3) * (1/b_1 - 1) )     (Eq. 4)
  2. Algorithm TimeOptAlg      - exact answer (Section 8.1)
  3. Algorithms FindSmallestN + RefineIndex + TimeOptHeur - fast heuristic (Section 8.2)
  4. Checks the paper's worked example:  <21,21,22> --RefineIndex--> <2,10,50>, C = 1000
  5. Recreates:  Figure 13 (a) and (b)   - how n and n' bound the search
                 Figure 14               - size of the candidate set I as a function of M
                 Table 2                 - how often the heuristic is optimal
     plus a bonus plot: optimal vs heuristic Time for every M.

Run:   python time_opt_under_space.py            (C = 1000, like the paper's figures)
       python time_opt_under_space.py --M 100    (also print what each algorithm picks for M = 100)
"""
import argparse
import bisect
import math
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def ceil_nth_root(value, n):
    """Exact integer ceil(value ** (1/n)); avoids floating-point boundary errors."""
    lo, hi = 1, 1
    while hi ** n < value:
        hi *= 2
    while lo < hi:
        mid = (lo + hi) // 2
        if mid ** n >= value:
            hi = mid
        else:
            lo = mid + 1
    return lo


# --------------------------------------------------------------------------
# 1. Cost model.  A base is written like the paper: <b_n, ..., b_1>, so base[-1] is b_1.
# --------------------------------------------------------------------------
def space(base):
    return sum(b - 1 for b in base)


def time_cost(base):
    n = len(base)
    return 2 * (n - sum(1 / b for b in base) + (1 / 3) * (1 / base[-1] - 1))


def fmt(base):
    return "<" + ",".join(map(str, base)) + ">"


# --------------------------------------------------------------------------
# 2. Helpers from Section 6 (Theorem 6.1) and a candidate generator
# --------------------------------------------------------------------------
def max_components(C):
    return (C - 1).bit_length()                      # = ceil(log2 C)


def space_optimal_space(C, n):
    """Theorem 6.1(1): smallest possible Space of an n-component index."""
    b = ceil_nth_root(C, n)
    r = next(r for r in range(1, n + 1) if b ** r * (b - 1) ** (n - r) >= C)
    return n * (b - 2) + r


def time_optimal_base(C, n):
    """Theorem 6.1(3): fastest n-component index = <2,...,2, ceil(C / 2^(n-1))>."""
    return tuple([2] * (n - 1) + [math.ceil(C / 2 ** (n - 1))])


def enumerate_minimal_bases(C):
    """
    All "minimal" well-defined bases (b_i >= 2, prod >= C, and no b_i can be lowered by 1).
    Lowering any b_i lowers BOTH Space and Time, so a non-minimal index is never optimal.
    Written in ascending order, so b_1 (the last) is the largest, which is the best choice for Time.
    """
    found = []

    def rec(prefix, prod, prev):
        need = -(-C // prod)
        if 2 <= need <= prev:
            found.append(prefix + [need])
        for x in range(2, min(prev, (C - 1) // prod) + 1):
            rec(prefix + [x], prod * x, x)

    rec([], 1, C)
    out = set()
    for seq in found:
        prod = math.prod(seq)
        if all(b == 2 or (prod // b) * (b - 1) < C for b in seq):
            out.add(tuple(sorted(seq)))
    return sorted(out)


class Problem:
    """Pre-computes everything for one attribute cardinality C."""

    def __init__(self, C):
        self.C = C
        self.max_n = max_components(C)
        self.bases = enumerate_minimal_bases(C)
        pts = sorted(((space(b), time_cost(b), b) for b in self.bases), key=lambda t: (t[0], t[1]))
        self.spaces = [p[0] for p in pts]
        self.best_prefix, best = [], None                 # best index with Space <= given space
        for s, t, b in pts:
            if best is None or t < best[0] - 1e-12:
                best = (t, b)
            self.best_prefix.append(best)

    def brute_force(self, M):
        """Ground truth: the fastest index with Space <= M, found by looking at every candidate."""
        i = bisect.bisect_right(self.spaces, M) - 1
        if i < 0:
            raise ValueError(f"No candidate index fits space budget M={M} for C={self.C}")
        t, b = self.best_prefix[i]
        return b


# --------------------------------------------------------------------------
# 3. Algorithm TimeOptAlg  (Figure 12, left)   -- the exact answer
# --------------------------------------------------------------------------
def time_opt_alg(prob, M):
    C = prob.C
    # 1) n = smallest number of components whose SPACE-optimal index fits in M
    feasible = [k for k in range(1, prob.max_n + 1) if space_optimal_space(C, k) <= M]
    if not feasible:
        raise ValueError(f"Space budget M={M} is too small for C={C}")
    n = feasible[0]
    # 2) if the n-component TIME-optimal index already fits, it is the answer
    if space(time_optimal_base(C, n)) <= M:
        return time_optimal_base(C, n), n, n
    # 3) n' = smallest n' >= n whose TIME-optimal index fits in M
    n2 = next(k for k in range(n, prob.max_n + 1) if space(time_optimal_base(C, k)) <= M)
    # 4) candidates: every k-component index (n <= k < n') with Space <= M, plus I_n'^time
    cands = [b for b in prob.bases if n <= len(b) < n2 and space(b) <= M] + [time_optimal_base(C, n2)]
    # 5) pick the fastest
    return min(cands, key=time_cost), n, n2


# --------------------------------------------------------------------------
# 4. Heuristic:  FindSmallestN, RefineIndex, TimeOptHeur  (Figures 12 and 15)
# --------------------------------------------------------------------------
def find_smallest_n(M, C):
    """Smallest n for which an n-component index of Space exactly M can cover C values."""
    n = 0
    while True:
        n += 1
        b = (M + n) // n
        r = (M + n) % n                       # r components get base b+1
        if (b + 1) ** r * b ** (n - r) >= C:
            break
    return n, tuple([b] * (n - r) + [b + 1] * r)


def refine_index(base, C):
    """Repeatedly move 'weight' from the smallest base to the next smallest (Theorem 8.1)."""
    n = len(base)
    seq = list(base)
    prod = math.prod(base)
    new_base = []                             # b'_n, b'_{n-1}, ..., b'_2
    for _ in range(n, 1, -1):
        bp = min(seq)
        seq.remove(bp)
        if bp > 2:
            bq = min(seq)
            disc = (bp + bq) ** 2 - 4 * bp * bq * C / prod
            delta = math.floor((bp - bq + math.sqrt(max(disc, 0))) / 2)
            if 0 < delta <= bp - 2:
                prod = (prod // (bp * bq)) * (bp - delta) * (bq + delta) if prod % (bp * bq) == 0 else round(prod * (bp - delta) * (bq + delta) / (bp * bq))
                bp -= delta
                seq.remove(bq)
                seq.append(bq + delta)
        new_base.append(bp)
    b1 = math.ceil(C / math.prod(new_base)) if new_base else C
    return tuple(new_base + [b1])


def time_opt_heur(C, M):
    n, seed = find_smallest_n(M, C)
    if space(time_optimal_base(C, n)) <= M:
        return time_optimal_base(C, n), n
    return refine_index(seed, C), n


# --------------------------------------------------------------------------
# 5. Size of the candidate set I (Figure 14)
# --------------------------------------------------------------------------
def count_k_component(C, k, smax):
    """cum[s] = number of k-component indexes (b_i >= 2, prod >= C, any order ignored) with Space <= s."""
    diff = [0] * (smax + 2)

    def rec(depth, prod, s, prev):
        if depth == k - 1:                                  # last component: count a whole range at once
            lo = max(prev, 2, -(-C // prod))
            hi = smax - s + 1
            if lo <= hi:
                diff[s + lo - 1] += 1
                diff[s + hi] -= 1
            return
        x = prev
        while s + (k - depth) * (x - 1) <= smax:
            rec(depth + 1, prod * x, s + x - 1, x)
            x += 1

    rec(0, 1, 0, 2)
    cum, run, tot = [0] * (smax + 1), 0, 0
    for s in range(smax + 1):
        run += diff[s]
        tot += run
        cum[s] = tot
    return cum


def candidate_set_sizes(prob):
    """Approximate |I|: minimal candidate bases with Space <= M and at least n components."""
    C = prob.C
    info = [(space(b), len(b)) for b in prob.bases]
    sizes = {}
    for M in range(prob.max_n, C):
        feasible = [k for k in range(1, prob.max_n + 1) if space_optimal_space(C, k) <= M]
        if not feasible:
            continue
        n = feasible[0]
        sizes[M] = sum(1 for s, L in info if s <= M and L >= n) + 1   # +1 for I_n^time
    return sizes


# --------------------------------------------------------------------------
# 6. Experiments
# --------------------------------------------------------------------------
def run_table2(Cs):
    rows = []
    for C in Cs:
        prob = Problem(C)
        Ms = list(range(prob.max_n, C))
        opt_ok = same = 0
        worst = 0.0
        violations = 0
        for M in Ms:
            truth = prob.brute_force(M)
            b_alg, _, _ = time_opt_alg(prob, M)
            b_heur, _ = time_opt_heur(C, M)
            if abs(time_cost(b_alg) - time_cost(truth)) < 1e-9:
                opt_ok += 1
            if space(b_heur) > M:
                violations += 1
            d = time_cost(b_heur) - time_cost(truth)
            if d < 1e-9:
                same += 1
            worst = max(worst, d)
        rows.append((C, len(Ms), opt_ok, 100.0 * same / len(Ms), worst, violations))
    return rows


# --------------------------------------------------------------------------
# 7. Plots
# --------------------------------------------------------------------------
BLUE, ORANGE, RED, GREY = "#2a6fdb", "#e8833a", "#d6336c", "#777777"


def plot_fig13(prob, Ms, path):
    C = prob.C
    fig, axes = plt.subplots(1, len(Ms), figsize=(6.2 * len(Ms), 5), squeeze=False)
    # one point per n for the two families
    so, to = [], []
    for n in range(1, prob.max_n + 1):
        s = space_optimal_space(C, n)
        t = min(time_cost(b) for b in prob.bases if len(b) == n and space(b) == s)
        so.append((n, s, t))
        tb = time_optimal_base(C, n)
        to.append((n, space(tb), time_cost(tb)))
    for ax, (M, tag) in zip(axes[0], Ms):
        best, n, n2 = time_opt_alg(prob, M)
        ax.plot([p[1] for p in so], [p[2] for p in so], ":", color=BLUE, marker="s", mfc="white", label="Space-optimal indexes")
        ax.plot([p[1] for p in to], [p[2] for p in to], "-", color=ORANGE, marker="o", mfc="white", label="Time-optimal indexes")
        for (k, s, t) in so:
            ax.annotate(str(k), (s, t), xytext=(-12, 5), textcoords="offset points", color=BLUE, fontsize=9)
        for (k, s, t) in to:
            ax.annotate(str(k), (s, t), xytext=(5, -13), textcoords="offset points", color=ORANGE, fontsize=9)
        ax.axvline(M, color="black", ls="--", lw=1)
        ax.text(M, 0.25, f" M = {M}", fontsize=10)
        ax.axvspan(0, M, color="#2e9e6b", alpha=0.07)
        ax.plot(space(best), time_cost(best), "*", ms=17, color=RED, zorder=6,
                label=f"Answer of TimeOptAlg {fmt(best)}")
        ax.set_xlim(0, C)
        ax.set_ylim(0, 10)
        ax.set_xlabel("Space (number of bitmaps)")
        ax.set_ylabel("Time (expected number of bitmap scans)")
        ax.set_title(f"Figure 13{tag} (recreated), C = {C}, M = {M}:  n = {n}, n' = {n2}", fontsize=10)
        ax.grid(alpha=0.25)
        ax.legend(fontsize=8, loc="upper right")
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_fig14(prob, sizes, path):
    Ms = sorted(sizes)
    fig, ax = plt.subplots(figsize=(7.5, 5))
    ax.plot(Ms, [sizes[m] for m in Ms], color=BLUE, lw=2)
    ax.set_xlabel("Space constraint M (number of bitmaps)")
    ax.set_ylabel("Number of candidate indexes |I|")
    ax.set_title(f"Figure 14 (recreated): size of candidate set I, C = {prob.C}", fontsize=11)
    ax.set_xlim(0, prob.C)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_heur(prob, path):
    C = prob.C
    Ms = list(range(prob.max_n, C))
    opt, heu = [], []
    for M in Ms:
        opt.append(time_cost(prob.brute_force(M)))
        heu.append(time_cost(time_opt_heur(C, M)[0]))
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.5, 7), sharex=True, gridspec_kw=dict(height_ratios=[2, 1]))
    a1.plot(Ms, opt, color=BLUE, lw=2, label="Optimal (TimeOptAlg / brute force)")
    bad = [(m, h) for m, o, h in zip(Ms, opt, heu) if h - o > 1e-9]
    a1.plot([m for m, _ in bad], [h for _, h in bad], "o", color=RED, ms=3, label="Heuristic is NOT optimal here")
    a1.set_xscale("log")
    a1.set_ylabel("Time (expected bitmap scans)")
    a1.set_title(f"Bonus: fastest index for each space budget M, C = {C}", fontsize=11)
    a1.grid(alpha=0.25, which="both")
    a1.legend(fontsize=8)
    a2.plot(Ms, [h - o for o, h in zip(opt, heu)], color=RED, lw=1)
    a2.set_xlabel("Space constraint M (number of bitmaps, log scale)")
    a2.set_ylabel("Heuristic Time - optimal Time")
    a2.grid(alpha=0.25, which="both")
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


# --------------------------------------------------------------------------
# 8. Main
# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--C", type=int, default=1000)
    ap.add_argument("--M", type=int, default=None, help="show what both algorithms pick for this space budget")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "output"))
    ap.add_argument("--skip-table2", action="store_true")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    C = args.C
    prob = Problem(C)

    print(f"=== Worked example from the paper (C = 1000) ===")
    seed = (21, 21, 22)
    ref = refine_index(seed, 1000)
    print(f"RefineIndex {fmt(seed)} -> {fmt(ref)}")
    print(f"  Space: {space(seed)} -> {space(ref)}      (paper: 61 -> 59)")
    print(f"  Time : {time_cost(seed):.2f} -> {time_cost(ref):.2f}   (paper: 5.08 -> 4.10)")

    print(f"\n=== Some space budgets, C = {C} ===")
    print(" M    | n n' | TimeOptAlg (exact)         Time  | TimeOptHeur                Time  | brute force")
    print("------+------+----------------------------------+------------------------------+------------")
    shown = [args.M] if args.M else []
    shown += [10, 14, 20, 30, 62, 100, 150, 300, 600]
    for M in shown:
        if M < prob.max_n or M >= C:
            continue
        a, n, n2 = time_opt_alg(prob, M)
        h, _ = time_opt_heur(C, M)
        bf = prob.brute_force(M)
        ok = "ok" if abs(time_cost(a) - time_cost(bf)) < 1e-9 else "MISMATCH"
        print(f"{M:<5} | {n:<2} {n2:<2} | {fmt(a):<24} {time_cost(a):>6.2f} | {fmt(h):<24} {time_cost(h):>6.2f} | {ok}")

    if not args.skip_table2:
        print("\n=== Table 2 (recreated): how good is the heuristic? ===")
        print("Paper values:  C=50: 97.9% / 0.11   C=500: 98.8% / 0.21   C=1000: 98.8% / 0.25   C=2000: 99.1% / 0.28")
        print("  C   | M values tried | TimeOptAlg == optimal | heuristic optimal (%) | max Time gap | space violations")
        for C2, cnt, okc, pct, worst, viol in run_table2([50, 500, 1000, 2000]):
            print(f" {C2:<5}| {cnt:<14} | {okc:>5} of {cnt:<5}       | {pct:>8.1f}              | {worst:>8.2f}     | {viol}")

    print("\nDrawing plots ...")
    plot_fig13(prob, [(700, "(a)"), (100, "(b)")], os.path.join(args.out, f"fig13_bounds_C{C}.png"))
    sizes = candidate_set_sizes(prob)
    plot_fig14(prob, sizes, os.path.join(args.out, f"fig14_candidate_set_size_C{C}.png"))
    plot_heur(prob, os.path.join(args.out, f"fig15_heuristic_vs_optimal_C{C}.png"))
    print(f"Plots saved in {args.out}")


if __name__ == "__main__":
    main()