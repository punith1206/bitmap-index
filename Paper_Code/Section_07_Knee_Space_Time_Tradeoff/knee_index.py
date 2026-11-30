"""
Section 7 of Chan & Ioannidis (SIGMOD'98): the "knee" of the space-time tradeoff.

What this script does
  1. Implements the paper's cost model for RANGE-ENCODED bitmap indexes
        Space(I) = sum_i (b_i - 1)                                   (Eq. 3)
        Time(I)  = 2 * ( n - sum_i 1/b_i + (1/3) * (1/b_1 - 1) )     (Eq. 4)
     where I has base <b_n, ..., b_1> (n components).
  2. Enumerates the candidate indexes for attribute cardinality C.
  3. Finds the "optimal" set S (Pareto frontier: no other index is both smaller and faster).
  4. Finds the knee TWO ways:
        (a) from the definition (LG / RG gradients, page 360-361)
        (b) from the closed form of Theorem 7.1
     and checks they agree.
  5. Recreates Figure 10 (three tradeoff curves) and Figure 11 (space-optimal curve
     labelled with the number of components) for C = 1000, plus a bonus plot that
     shows WHY the knee is the knee.

Run:   python knee_index.py                 (C = 1000, like the paper's figures)
       python knee_index.py --C 100
       python knee_index.py --verify        (checks Theorem 7.1 vs the definition for many C)
"""
import argparse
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
# 1. Cost model (Eq. 3 and Eq. 4 of the paper, range-encoded index)
# --------------------------------------------------------------------------
# A base is a tuple written the way the paper writes it: <b_n, ..., b_1>.
# So base[-1] is b_1 (the least-significant "digit").

def space(base):
    """Number of bitmaps stored."""
    return sum(b - 1 for b in base)


def time_cost(base):
    """Expected number of bitmap scans for a random selection query."""
    n = len(base)
    b1 = base[-1]
    return 2 * (n - sum(1 / b for b in base) + (1 / 3) * (1 / b1 - 1))


# --------------------------------------------------------------------------
# 2. Enumerate candidate indexes
# --------------------------------------------------------------------------
# A base is "well-defined" if every b_i >= 2 and prod(b_i) >= C.
# Shrinking any b_i by 1 lowers BOTH Space and Time (Time falls too, because the
# -sum(1/b_i) term gets more negative), so an index whose base can be shrunk while
# still covering C values can never be optimal. We therefore only keep "minimal"
# bases. This keeps the search small without losing any optimal index.
#
# Time is smallest when b_1 is the LARGEST base in the set (b_1 appears in the
# extra (1/3)(1/b_1 - 1) term), so we write each base in ascending order,
# e.g. <2, 10, 50>, exactly like the paper's example.

def enumerate_minimal_bases(C):
    found = []

    def rec(prefix, prod, prev):
        need = -(-C // prod)                    # ceil(C / prod)
        if 2 <= need <= prev:                   # close the base with this last digit
            found.append(prefix + [need])
        for x in range(2, min(prev, (C - 1) // prod) + 1):
            rec(prefix + [x], prod * x, x)

    rec([], 1, C)

    minimal = []
    for seq in found:
        prod = math.prod(seq)
        ok = all(b == 2 or (prod // b) * (b - 1) < C for b in seq)
        if ok:
            minimal.append(tuple(sorted(seq)))  # ascending => b_1 is the largest
    return sorted(set(minimal))


# --------------------------------------------------------------------------
# 3. Special indexes from Section 6 (Theorem 6.1)
# --------------------------------------------------------------------------
def n_component_space_optimal_space(C, n):
    """Theorem 6.1(1): n(b-2) + r, with b = ceil(C^(1/n))."""
    b = ceil_nth_root(C, n)
    r = next(r for r in range(1, n + 1) if b ** r * (b - 1) ** (n - r) >= C)
    return n * (b - 2) + r


def n_component_time_optimal_base(C, n):
    """Theorem 6.1(3): <2, ..., 2, ceil(C / 2^(n-1))>."""
    return tuple([2] * (n - 1) + [math.ceil(C / 2 ** (n - 1))])


# --------------------------------------------------------------------------
# 4. The optimal set S (Pareto frontier)
# --------------------------------------------------------------------------
def pareto_frontier(bases):
    pts = sorted(((space(b), time_cost(b), b) for b in bases), key=lambda t: (t[0], t[1]))
    frontier, best_time = [], float("inf")
    for s, t, b in pts:
        if t < best_time - 1e-12:
            frontier.append((s, t, b))
            best_time = t
    return frontier


# --------------------------------------------------------------------------
# 5. Knee: (a) from the definition, (b) from Theorem 7.1
# --------------------------------------------------------------------------
def knee_from_definition(frontier):
    """
    S = {I_1..I_p} sorted by space.  For 1 < j < p
        RG_j = (Time(I_j)   - Time(I_j+1)) / (Space(I_j+1) - Space(I_j))   * F
        LG_j = (Time(I_j-1) - Time(I_j))   / (Space(I_j)   - Space(I_j-1)) * F
        F    = Space(I_p) / Time(I_1)
    knee = the I_j with LG_j > 1 and RG_j < 1 that has the largest LG_j / RG_j.
    Returns (knee_index_in_frontier, list of (j, LG, RG) for plotting).
    """
    p = len(frontier)
    F = frontier[-1][0] / frontier[0][1]
    scores, best, best_ratio = [], None, -1.0
    for j in range(1, p - 1):
        s0, t0, _ = frontier[j - 1]
        s1, t1, _ = frontier[j]
        s2, t2, _ = frontier[j + 1]
        LG = (t0 - t1) / (s1 - s0) * F
        RG = (t1 - t2) / (s2 - s1) * F
        scores.append((j, LG, RG))
        if LG > 1 and RG < 1 and LG / RG > best_ratio:
            best, best_ratio = j, LG / RG
    return best, scores


def knee_from_theorem_7_1(C):
    """Theorem 7.1: base <b2 - delta, b1 + delta>."""
    b1 = math.ceil(math.sqrt(C))
    b2 = math.ceil(C / b1)
    delta = max(0, math.floor((b2 - b1 + math.sqrt((b2 + b1) ** 2 - 4 * C)) / 2))
    return (b2 - delta, b1 + delta)


# --------------------------------------------------------------------------
# 6. Everything for one value of C
# --------------------------------------------------------------------------
def analyse(C):
    bases = enumerate_minimal_bases(C)
    max_n = math.ceil(math.log2(C))

    # space-optimal and time-optimal index for every number of components n
    space_opt, time_opt = [], []
    for n in range(1, max_n + 1):
        same_n = [b for b in bases if len(b) == n]
        if not same_n:
            continue
        s_min = min(space(b) for b in same_n)
        best = min((b for b in same_n if space(b) == s_min), key=time_cost)  # most time-efficient
        assert s_min == n_component_space_optimal_space(C, n), "Theorem 6.1(1) mismatch"
        space_opt.append((n, space(best), time_cost(best), best))

        tb = n_component_time_optimal_base(C, n)
        assert abs(time_cost(tb) - min(time_cost(b) for b in same_n)) < 1e-9, "Theorem 6.1(3) mismatch"
        time_opt.append((n, space(tb), time_cost(tb), tb))

    frontier = pareto_frontier(bases)
    k_idx, scores = knee_from_definition(frontier)
    if k_idx is None:
        raise ValueError(f"No point satisfies the paper knee criteria for C={C}; inspect gradient scores")
    knee_def = frontier[k_idx]
    knee_thm = knee_from_theorem_7_1(C)
    return dict(C=C, bases=bases, space_opt=space_opt, time_opt=time_opt,
                frontier=frontier, knee_def=knee_def, knee_thm=knee_thm, scores=scores)


# --------------------------------------------------------------------------
# 7. Plots
# --------------------------------------------------------------------------
BLUE, ORANGE, GREEN, RED = "#2a6fdb", "#e8833a", "#2e9e6b", "#d6336c"


def style(ax, C, title):
    ax.set_xlabel("Space (number of bitmaps)")
    ax.set_ylabel("Time (expected number of bitmap scans)")
    ax.set_title(title, fontsize=11)
    ax.set_ylim(0, 10)
    ax.set_xlim(0, C)
    ax.grid(alpha=0.25)


def plot_fig10(res, path):
    C = res["C"]
    fig, ax = plt.subplots(figsize=(7.5, 5))
    fs, ft = [p[0] for p in res["frontier"]], [p[1] for p in res["frontier"]]
    ax.plot(fs, ft, "-", color="#888888", lw=1, marker="s", ms=3, label="All indexes (optimal set S)")
    ax.plot([p[1] for p in res["time_opt"]], [p[2] for p in res["time_opt"]], "--", color=ORANGE,
            marker="o", ms=5, mfc="white", label="Time-optimal index (per no. of components)")
    ax.plot([p[1] for p in res["space_opt"]], [p[2] for p in res["space_opt"]], "-", color=BLUE,
            marker="o", ms=5, label="Space-optimal index (per no. of components)")
    ks, kt, kb = res["knee_def"]
    ax.plot(ks, kt, "*", color=RED, ms=16, zorder=5, label=f"Knee  base <{', '.join(map(str, kb))}>")
    ax.annotate(f"knee\nspace={ks}, time={kt:.2f}", (ks, kt), xytext=(ks + 120, kt + 2.2),
                arrowprops=dict(arrowstyle="->", color=RED), color=RED, fontsize=9)
    style(ax, C, f"Figure 10 : space-time tradeoff of bitmap indexes, C = {C}")
    ax.legend(fontsize=8, loc="upper right")
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_fig11(res, path):
    C = res["C"]
    fig, ax = plt.subplots(figsize=(7.5, 5))
    so = res["space_opt"]
    ax.plot([p[1] for p in so], [p[2] for p in so], "-", color=BLUE, marker="o", ms=4)
    for n, s, t, b in so:
        ax.annotate(str(n), (s, t), xytext=(5, 4), textcoords="offset points", fontsize=10)
    ks, kt, kb = res["knee_def"]
    ax.plot(ks, kt, "o", ms=16, mfc="none", mec=RED, mew=2, label=f"Knee = 2-component index <{', '.join(map(str, kb))}>")
    style(ax, C, f"Figure 11 (recreated): space-optimal indexes, labelled by no. of components, C = {C}")
    ax.legend(fontsize=9, loc="upper right")
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def plot_knee_scores(res, path):
    """Bonus: shows how the knee is chosen. For every point of S we plot its left gradient (LG)
    and right gradient (RG). The knee has LG > 1 (steep on the left) and RG < 1 (flat on the right),
    and the biggest LG/RG."""
    C = res["C"]
    frontier = res["frontier"]
    xs = [frontier[j][0] for j, _, _ in res["scores"]]
    LG = [lg for _, lg, _ in res["scores"]]
    RG = [rg for _, _, rg in res["scores"]]
    ks = res["knee_def"][0]
    fig, ax = plt.subplots(figsize=(7.5, 5))
    ax.plot(xs, LG, "-o", ms=3, color=BLUE, label="LG (slope of segment to the left)")
    ax.plot(xs, RG, "-o", ms=3, color=ORANGE, label="RG (slope of segment to the right)")
    ax.axhline(1, color="#888888", ls=":", lw=1)
    ax.axvline(ks, color=RED, ls="--", lw=1.2, label=f"knee (space = {ks})")
    ax.set_yscale("log")
    ax.set_xscale("log")
    ax.set_xlabel("Space (number of bitmaps), log scale")
    ax.set_ylabel("Normalised gradient (log scale)")
    ax.set_title("Bonus: why this point is the knee (LG > 1 and RG < 1, largest LG/RG)", fontsize=11)
    ax.grid(alpha=0.25, which="both")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


# --------------------------------------------------------------------------
# 8. Main
# --------------------------------------------------------------------------
def report(res):
    C = res["C"]
    print(f"\n=== C = {C} ===  (candidate minimal bases: {len(res['bases'])}, optimal set S: {len(res['frontier'])} points)")
    print("\nn  | space-optimal base            space  time  | time-optimal base         space  time")
    print("---+----------------------------------------------+------------------------------------")
    for (n, s1, t1, b1), (_, s2, t2, b2) in zip(res["space_opt"], res["time_opt"]):
        sb = "<" + ",".join(map(str, b1)) + ">"
        tb = "<" + ",".join(map(str, b2)) + ">"
        print(f"{n:<2} | {sb:<28} {s1:>5} {t1:>6.2f} | {tb:<24} {s2:>5} {t2:>6.2f}")
    ks, kt, kb = res["knee_def"]
    tb = res["knee_thm"]
    print(f"\nKnee from the DEFINITION (LG/RG): base <{', '.join(map(str, kb))}>  space={ks}  time={kt:.3f}")
    print(f"Knee from THEOREM 7.1           : base <{', '.join(map(str, tb))}>  space={space(tb)}  time={time_cost(tb):.3f}")
    same = abs(space(tb) - ks) == 0 and abs(time_cost(tb) - kt) < 1e-9
    print("Both knees match." if same else "Knees DIFFER (see note in README).")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--C", type=int, default=1000, help="attribute cardinality (paper uses 1000)")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "output"))
    ap.add_argument("--verify", action="store_true", help="check Theorem 7.1 against the definition for several C")
    args = ap.parse_args()

    if args.verify:
        print("C     definition-knee            theorem-7.1-knee           match?")
        for C in [20, 50, 100, 200, 500, 1000, 1500, 2000]:
            r = analyse(C)
            ks, kt, kb = r["knee_def"]
            tb = r["knee_thm"]
            ok = space(tb) == ks and abs(time_cost(tb) - kt) < 1e-9
            print(f"{C:<5} <{','.join(map(str, kb)):<10}> sp={ks:<4} t={kt:.3f}   <{','.join(map(str, tb)):<10}> sp={space(tb):<4} t={time_cost(tb):.3f}   {'YES' if ok else 'NO'}")
        return

    os.makedirs(args.out, exist_ok=True)
    res = analyse(args.C)
    report(res)
    plot_fig10(res, os.path.join(args.out, f"fig10_tradeoff_C{args.C}.png"))
    plot_fig11(res, os.path.join(args.out, f"fig11_space_optimal_C{args.C}.png"))
    plot_knee_scores(res, os.path.join(args.out, f"fig12_knee_scores_C{args.C}.png"))
    print(f"\nPlots saved in {args.out}")


if __name__ == "__main__":
    main()