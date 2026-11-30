"""
Analyze the ClickHouse JOB bitmap benchmark results.

Input:
  results/query_times_clickhouse.csv

Outputs:
  results/graphs/*.png
  results/graphs/*_summary.csv

The storage and construction figures are historical values documented in README.md.
They are kept separate from query timings and should be updated after new measurements.
"""
from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

PROJECT_DIR = Path(__file__).resolve().parents[1]
INPUT_FILE = PROJECT_DIR / "results" / "query_times_clickhouse.csv"
OUTPUT_DIR = PROJECT_DIR / "results" / "graphs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

METHOD_LABELS = {
    "normal_sql": "Original SQL",
    "single_bitmap": "Single (140)",
    "two_component_bitmap": "Two (12,12)",
    "three_component_bitmap": "Three (4,6,6)",
}
CATEGORY_LABELS = {
    "equality_2012": "Equality (2012)",
    "short_range_2010_2012": "Short range (2010–2012)",
    "wide_range_1990_2000": "Wide range (1990–2000)",
}

if not INPUT_FILE.exists():
    raise FileNotFoundError(
        f"Missing {INPUT_FILE}. Run scripts/benchmark_clickhouse.py first "
        "or place the recorded query_times_clickhouse.csv in results/."
    )

df = pd.read_csv(INPUT_FILE)
required = {"category", "method", "run", "result_count", "execution_time_ms"}
missing = required - set(df.columns)
if missing:
    raise ValueError(f"Input CSV is missing required columns: {sorted(missing)}")

summary = (
    df.groupby(["category", "method"])["execution_time_ms"]
      .agg(median_ms="median", mean_ms="mean", min_ms="min",
           max_ms="max", std_ms="std")
      .reset_index()
)
summary.to_csv(OUTPUT_DIR / "query_performance_summary.csv", index=False)

for category, category_label in CATEGORY_LABELS.items():
    subset = summary[summary["category"] == category].copy()
    subset["method_label"] = subset["method"].map(METHOD_LABELS)
    subset = subset.set_index("method_label").reindex(
        ["Original SQL", "Single (140)", "Two (12,12)", "Three (4,6,6)"]
    )
    ax = subset["median_ms"].plot(kind="bar", figsize=(9, 5), rot=0)
    ax.set_title(f"Median Query Execution Time — {category_label}")
    ax.set_xlabel("Method")
    ax.set_ylabel("Median execution time (ms)")
    ax.grid(axis="y", alpha=0.3)
    plt.tight_layout()
    plt.savefig(OUTPUT_DIR / f"query_performance_{category}.png", dpi=200)
    plt.close()

# Historical project measurements from the recorded README.
storage = pd.DataFrame({
    "configuration": ["Single (140)", "Two (12,12)", "Three (4,6,6)"],
    "equality_mib": [3.92, 3.99, 3.22],
    "range_mib": [15.64, 4.02, 3.03],
})
construction = pd.DataFrame({
    "configuration": ["Single (140)", "Two (12,12)", "Three (4,6,6)"],
    "equality_ms": [119, 189, 251],
    "range_ms": [1147, 202, 183],
})

ax = storage.set_index("configuration").plot(
    y=["equality_mib", "range_mib"], kind="bar", figsize=(9, 5), rot=0
)
ax.set_title("Bitmap Index Storage by Configuration (Recorded Measurements)")
ax.set_xlabel("Configuration")
ax.set_ylabel("Disk size (MiB)")
ax.legend(["Equality index", "Range index"])
ax.grid(axis="y", alpha=0.3)
plt.tight_layout()
plt.savefig(OUTPUT_DIR / "bitmap_storage_comparison.png", dpi=200)
plt.close()

ax = construction.set_index("configuration").plot(
    y=["equality_ms", "range_ms"], kind="bar", figsize=(9, 5), rot=0
)
ax.set_title("Bitmap Index Construction Time (Recorded Measurements)")
ax.set_xlabel("Configuration")
ax.set_ylabel("INSERT duration (ms)")
ax.legend(["Equality index", "Range index"])
ax.grid(axis="y", alpha=0.3)
plt.tight_layout()
plt.savefig(OUTPUT_DIR / "bitmap_construction_time.png", dpi=200)
plt.close()

storage.to_csv(OUTPUT_DIR / "storage_summary.csv", index=False)
construction.to_csv(OUTPUT_DIR / "construction_summary.csv", index=False)

print("Analysis complete.")
print(f"Query summary: {OUTPUT_DIR / 'query_performance_summary.csv'}")
print(f"Graphs saved in: {OUTPUT_DIR}")
