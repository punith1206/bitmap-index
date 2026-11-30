
import csv
import json
import random
import urllib.parse
import urllib.request
import base64
import statistics
from pathlib import Path
from getpass import getpass

# ==================================================
# CLICKHOUSE CONNECTION
# ==================================================

HOST = "http://localhost:8123/"
DATABASE = "adbms"
USERNAME = "adbms"

PASSWORD = getpass("ClickHouse password: ")

REPETITIONS = 20
WARMUP_RUNS = 3
RANDOM_SEED = 42

PROJECT_DIR = Path(__file__).resolve().parents[1]
OUTPUT_FILE = PROJECT_DIR / "results" / "query_times_all_configs.csv"
OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

# ==================================================
# HELPER: BITMAP AGGREGATE SUBQUERIES
# ==================================================

def eq(table, component, value):
    return f"""
        (SELECT groupBitmapMergeState(bitmap)
         FROM {table}
         WHERE component = {component} AND value = {value})
    """

def rng(table, component, threshold):
    return f"""
        (SELECT groupBitmapMergeState(bitmap)
         FROM {table}
         WHERE component = {component} AND value = {threshold})
    """

def single_range(table, low, high):
    return f"""
        bitmapAndnot(
            (SELECT groupBitmapMergeState(bitmap)
             FROM {table} WHERE value = {high}),
            (SELECT groupBitmapMergeState(bitmap)
             FROM {table} WHERE value = {low - 1})
        )
    """

# ==================================================
# QUERY DEFINITIONS
# ==================================================

# Equality: production_year = 2012
# Offset = 132
# Base 12,12: (11,0)
# Base 4,6,6: (3,4,0)

equality_queries = {
    "normal_sql": """
        SELECT count()
        FROM title
        WHERE production_year = 2012
    """,

    "single_bitmap": """
        SELECT groupBitmapMerge(bitmap)
        FROM bitmap_year_eq
        WHERE value = 132
    """,

    "two_component_bitmap": f"""
        SELECT bitmapCardinality(
            bitmapAnd(
                {eq('bitmap_year_multi_eq', 0, 11)},
                {eq('bitmap_year_multi_eq', 1, 0)}
            )
        )
    """,

    "three_component_bitmap": f"""
        SELECT bitmapCardinality(
            bitmapAnd(
                bitmapAnd(
                    {eq('bitmap_year_466_eq', 0, 3)},
                    {eq('bitmap_year_466_eq', 1, 4)}
                ),
                {eq('bitmap_year_466_eq', 2, 0)}
            )
        )
    """
}

# Range: production_year BETWEEN 2010 AND 2012
# Offsets: 130 to 132
#
# Base 12,12:
# (10,10) through (11,0)
#
# Base 4,6,6:
# (3,3,4) through (3,4,0)

short_range_queries = {
    "normal_sql": """
        SELECT count()
        FROM title
        WHERE production_year BETWEEN 2010 AND 2012
    """,

    "single_bitmap": f"""
        SELECT bitmapCardinality(
            {single_range('bitmap_year_range', 130, 132)}
        )
    """,

    "two_component_bitmap": f"""
        SELECT bitmapCardinality(
            bitmapOr(
                bitmapAnd(
                    {eq('bitmap_year_multi_eq', 0, 10)},
                    bitmapAndnot(
                        {rng('bitmap_year_multi_range', 1, 11)},
                        {rng('bitmap_year_multi_range', 1, 9)}
                    )
                ),
                bitmapAnd(
                    {eq('bitmap_year_multi_eq', 0, 11)},
                    {rng('bitmap_year_multi_range', 1, 0)}
                )
            )
        )
    """,

    "three_component_bitmap": f"""
        SELECT bitmapCardinality(
            bitmapOr(
                bitmapAnd(
                    bitmapAnd(
                        {eq('bitmap_year_466_eq', 0, 3)},
                        {eq('bitmap_year_466_eq', 1, 3)}
                    ),
                    bitmapAndnot(
                        {rng('bitmap_year_466_range', 2, 5)},
                        {rng('bitmap_year_466_range', 2, 3)}
                    )
                ),
                bitmapAnd(
                    bitmapAnd(
                        {eq('bitmap_year_466_eq', 0, 3)},
                        {eq('bitmap_year_466_eq', 1, 4)}
                    ),
                    {eq('bitmap_year_466_eq', 2, 0)}
                )
            )
        )
    """
}

# Range: production_year BETWEEN 1990 AND 2000
# Offsets: 110 to 120
#
# Base 12,12:
# (9,2) through (10,0)
#
# Base 4,6,6:
# (3,0,2) through (3,2,0)

wide_range_queries = {
    "normal_sql": """
        SELECT count()
        FROM title
        WHERE production_year BETWEEN 1990 AND 2000
    """,

    "single_bitmap": f"""
        SELECT bitmapCardinality(
            {single_range('bitmap_year_range', 110, 120)}
        )
    """,

    "two_component_bitmap": f"""
        SELECT bitmapCardinality(
            bitmapOr(
                bitmapAnd(
                    {eq('bitmap_year_multi_eq', 0, 9)},
                    bitmapAndnot(
                        {rng('bitmap_year_multi_range', 1, 11)},
                        {rng('bitmap_year_multi_range', 1, 1)}
                    )
                ),
                bitmapAnd(
                    {eq('bitmap_year_multi_eq', 0, 10)},
                    {rng('bitmap_year_multi_range', 1, 0)}
                )
            )
        )
    """,

    "three_component_bitmap": f"""
        SELECT bitmapCardinality(
            bitmapOr(
                bitmapOr(
                    bitmapAnd(
                        bitmapAnd(
                            {eq('bitmap_year_466_eq', 0, 3)},
                            {eq('bitmap_year_466_eq', 1, 0)}
                        ),
                        bitmapAndnot(
                            {rng('bitmap_year_466_range', 2, 5)},
                            {rng('bitmap_year_466_range', 2, 1)}
                        )
                    ),
                    bitmapAnd(
                        {eq('bitmap_year_466_eq', 0, 3)},
                        {eq('bitmap_year_466_eq', 1, 1)}
                    )
                ),
                bitmapAnd(
                    bitmapAnd(
                        {eq('bitmap_year_466_eq', 0, 3)},
                        {eq('bitmap_year_466_eq', 1, 2)}
                    ),
                    {rng('bitmap_year_466_range', 2, 0)}
                )
            )
        )
    """
}

BENCHMARKS = {
    "equality_2012": equality_queries,
    "short_range_2010_2012": short_range_queries,
    "wide_range_1990_2000": wide_range_queries
}

METHODS = [
    "normal_sql",
    "single_bitmap",
    "two_component_bitmap",
    "three_component_bitmap"
]

# ==================================================
# EXECUTE QUERY
# ==================================================

def execute_query(sql):

    params = urllib.parse.urlencode({
        "database": DATABASE,
        "default_format": "JSON",
        "use_query_cache": "0"
    })

    url = HOST + "?" + params

    credentials = base64.b64encode(
        f"{USERNAME}:{PASSWORD}".encode()
    ).decode()

    request = urllib.request.Request(
        url,
        data=sql.encode("utf-8"),
        headers={
            "Authorization": f"Basic {credentials}",
            "Content-Type": "text/plain; charset=utf-8"
        },
        method="POST"
    )

    with urllib.request.urlopen(request, timeout=120) as response:
        result = json.loads(response.read().decode("utf-8"))

    count = int(list(result["data"][0].values())[0])

    elapsed_ms = (
        float(result["statistics"]["elapsed"]) * 1000
    )

    return count, elapsed_ms

# ==================================================
# BENCHMARK EXECUTION
# ==================================================

def main():

    print("\n======================================")
    print("CLICKHOUSE BITMAP BENCHMARK")
    print("======================================")

    print(f"Warm-up runs: {WARMUP_RUNS}")
    print(f"Measured repetitions: {REPETITIONS}")
    print("Methods: 4")
    print("Query categories: 3")
    print("Timing: ClickHouse server statistics")

    results = []
    rng_generator = random.Random(RANDOM_SEED)

    for category, queries in BENCHMARKS.items():

        print(f"\n\n========== {category.upper()} ==========")

        # ------------------------------------------
        # Warm-up
        # ------------------------------------------

        print("\nWarm-up phase...")

        for _ in range(WARMUP_RUNS):

            methods = METHODS.copy()
            rng_generator.shuffle(methods)

            for method in methods:
                execute_query(queries[method])

        # ------------------------------------------
        # Measured executions
        # ------------------------------------------

        print("\nMeasurement phase...")

        category_results = []

        for run in range(1, REPETITIONS + 1):

            methods = METHODS.copy()
            rng_generator.shuffle(methods)

            for method in methods:

                count, elapsed_ms = execute_query(
                    queries[method]
                )

                row = {
                    "category": category,
                    "method": method,
                    "run": run,
                    "result_count": count,
                    "execution_time_ms": round(elapsed_ms, 3)
                }

                results.append(row)
                category_results.append(row)

                print(
                    f"Run {run:02d} | "
                    f"{method:25s} | "
                    f"Count: {count:9d} | "
                    f"Time: {elapsed_ms:.3f} ms"
                )

        # ------------------------------------------
        # Correctness validation
        # ------------------------------------------

        sql_counts = {
            row["result_count"]
            for row in category_results
            if row["method"] == "normal_sql"
        }

        print("\nCorrectness validation:")

        if len(sql_counts) != 1:
            raise RuntimeError(
                f"Inconsistent SQL results: {sql_counts}"
            )

        expected_count = next(iter(sql_counts))

        for method in METHODS:

            method_counts = {
                row["result_count"]
                for row in category_results
                if row["method"] == method
            }

            if method_counts != {expected_count}:

                raise RuntimeError(
                    f"Result mismatch in {category}, "
                    f"method={method}, "
                    f"expected={expected_count}, "
                    f"actual={method_counts}"
                )

            print(
                f"{method:25s} PASS "
                f"({expected_count:,} rows)"
            )

    # ==================================================
    # SAVE RAW RESULTS
    # ==================================================

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with open(
        OUTPUT_FILE,
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=[
                "category",
                "method",
                "run",
                "result_count",
                "execution_time_ms"
            ]
        )

        writer.writeheader()
        writer.writerows(results)

    # ==================================================
    # PRINT SUMMARY
    # ==================================================

    print("\n\n======================================")
    print("BENCHMARK SUMMARY")
    print("======================================")

    for category in BENCHMARKS:

        print(f"\n{category.upper()}")

        for method in METHODS:

            times = [
                row["execution_time_ms"]
                for row in results
                if row["category"] == category
                and row["method"] == method
            ]

            print(
                f"{method:25s} "
                f"Median: {statistics.median(times):8.3f} ms | "
                f"Mean: {statistics.mean(times):8.3f} ms | "
                f"Min: {min(times):8.3f} ms | "
                f"Max: {max(times):8.3f} ms"
            )

    print("\n======================================")
    print("BENCHMARK COMPLETED SUCCESSFULLY")
    print("======================================")

    print(f"Total measurements: {len(results)}")
    print(f"Expected measurements: 240")
    print(f"Results saved to: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
