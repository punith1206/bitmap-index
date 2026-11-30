import base64
import csv
import json
import random
import statistics
import urllib.parse
import urllib.request
from getpass import getpass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results"
OUT.mkdir(exist_ok=True)
HOST = "http://localhost:8123/"
USER = "adbms"
PASSWORD = getpass("ClickHouse password: ")
WARMUPS = 3
REPETITIONS = 20
rng = random.Random(42)

# Query definitions mirror the project benchmark. The multi-component
# range predicates should be checked against direct SQL using 03_correctness_checks.sql.
queries = {
    "equality_2012": {
        "normal_sql": "SELECT count() FROM title WHERE production_year=2012",
        "single_bitmap": "SELECT groupBitmapMerge(bitmap) FROM bitmap_year_eq WHERE value=132",
        "two_component_bitmap": """
            SELECT bitmapCardinality(bitmapAnd(
                (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_multi_eq WHERE component=0 AND value=11),
                (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_multi_eq WHERE component=1 AND value=0)
            ))
        """,
        "three_component_bitmap": """
            SELECT bitmapCardinality(bitmapAnd(bitmapAnd(
                (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=0 AND value=3),
                (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=1 AND value=4)),
                (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=2 AND value=0)))
        """
    },
    "short_range_2010_2012": {
        "normal_sql": "SELECT count() FROM title WHERE production_year BETWEEN 2010 AND 2012",
        "single_bitmap": """
            SELECT bitmapCardinality(bitmapAndnot(
                (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_range WHERE value=132),
                (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_range WHERE value=129)))
        """,
        "two_component_bitmap": """
            SELECT bitmapCardinality(bitmapOr(
                bitmapAnd(
                    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_multi_eq WHERE component=0 AND value=10),
                    bitmapAndnot(
                        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_multi_range WHERE component=1 AND value=11),
                        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_multi_range WHERE component=1 AND value=9))),
                bitmapAnd(
                    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_multi_eq WHERE component=0 AND value=11),
                    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_multi_eq WHERE component=1 AND value=0))))
        """,
        "three_component_bitmap": """
            SELECT bitmapCardinality(bitmapOr(
                bitmapAnd(bitmapAnd(
                    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=0 AND value=3),
                    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=1 AND value=3)),
                    bitmapAndnot(
                        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_range WHERE component=2 AND value=5),
                        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_range WHERE component=2 AND value=3))),
                bitmapAnd(bitmapAnd(
                    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=0 AND value=3),
                    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=1 AND value=4)),
                    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=2 AND value=0))))
        """
    },
    "wide_range_1990_2000": {
        "normal_sql": "SELECT count() FROM title WHERE production_year BETWEEN 1990 AND 2000",
        "single_bitmap": """
            SELECT bitmapCardinality(bitmapAndnot(
                (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_range WHERE value=120),
                (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_range WHERE value=109)))
        """,
        "two_component_bitmap": """
            SELECT bitmapCardinality(bitmapOr(
                bitmapAnd(
                    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_multi_eq WHERE component=0 AND value=9),
                    bitmapAndnot(
                        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_multi_range WHERE component=1 AND value=11),
                        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_multi_range WHERE component=1 AND value=1))),
                bitmapAnd(
                    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_multi_eq WHERE component=0 AND value=10),
                    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_multi_eq WHERE component=1 AND value=0))))
        """,
        "three_component_bitmap": """
            SELECT bitmapCardinality(bitmapOr(
                bitmapOr(
                    bitmapAnd(bitmapAnd(
                        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=0 AND value=3),
                        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=1 AND value=0)),
                        bitmapAndnot(
                            (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_range WHERE component=2 AND value=5),
                            (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_range WHERE component=2 AND value=1))),
                    bitmapAnd(
                        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=0 AND value=3),
                        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=1 AND value=1))),
                bitmapAnd(bitmapAnd(
                    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=0 AND value=3),
                    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=1 AND value=2)),
                    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_range WHERE component=2 AND value=0))))
        """
    }
}

def execute(sql):
    params = urllib.parse.urlencode({
        "database": "adbms",
        "default_format": "JSON",
        "use_query_cache": "0"
    })
    token = base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
    req = urllib.request.Request(
        HOST + "?" + params,
        data=sql.encode(),
        headers={"Authorization": f"Basic {token}", "Content-Type": "text/plain"},
        method="POST"
    )
    with urllib.request.urlopen(req, timeout=180) as response:
        result = json.loads(response.read().decode())
    count = int(next(iter(result["data"][0].values())))
    elapsed = float(result["statistics"]["elapsed"]) * 1000
    return count, elapsed

def main():
    raw, summary = [], []
    for category, methods in queries.items():
        print(f"\\n{category}")
        for _ in range(WARMUPS):
            for sql in methods.values():
                execute(sql)
        category_rows = []
        for run in range(1, REPETITIONS + 1):
            names = list(methods)
            rng.shuffle(names)
            for method in names:
                count, ms = execute(methods[method])
                row = {"category": category, "method": method, "run": run,
                       "result_count": count, "execution_time_ms": round(ms, 3)}
                raw.append(row)
                category_rows.append(row)
                print(f"{run:02d} {method:22s} {count:,} rows {ms:.3f} ms")
        counts = {r["result_count"] for r in category_rows}
        if len(counts) != 1:
            raise RuntimeError(f"Counts differ for {category}: {counts}")
        expected = next(iter(counts))
        for method in methods:
            values = [r["execution_time_ms"] for r in category_rows if r["method"] == method]
            summary.append({
                "category": category, "method": method,
                "median_ms": round(statistics.median(values), 3),
                "mean_ms": round(statistics.mean(values), 3),
                "min_ms": min(values), "max_ms": max(values),
                "result_count": expected
            })
        print(f"All methods agree: {expected:,} rows")
    for path, rows, fields in [
        (OUT / "query_times_clickhouse.csv", raw,
         ["category", "method", "run", "result_count", "execution_time_ms"]),
        (OUT / "query_summary_clickhouse.csv", summary,
         ["category", "method", "median_ms", "mean_ms", "min_ms", "max_ms", "result_count"])
    ]:
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        print("Saved:", path)

if __name__ == "__main__":
    main()
