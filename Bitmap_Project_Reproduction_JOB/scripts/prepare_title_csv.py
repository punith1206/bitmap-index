from pathlib import Path
import csv

PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT / "data" / "job-data" / "title.csv"
OUTPUT = PROJECT / "data" / "title_clickhouse.csv"
NULLABLE = {2, 4, 5, 6, 7, 8, 9, 10, 11}

def main():
    if not SOURCE.exists():
        raise FileNotFoundError("Run py .\\scripts\\download_job.py first.")
    count = 0
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with SOURCE.open("r", encoding="latin-1", newline="") as src, \
         OUTPUT.open("w", encoding="utf-8", newline="") as dst:
        reader = csv.reader(src, delimiter=",", quotechar='"',
                            escapechar="\\", doublequote=True, strict=False)
        writer = csv.writer(dst, delimiter=",", quotechar='"',
                            doublequote=True,
                            quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
        for line_no, row in enumerate(reader, start=1):
            if not row:
                continue
            if len(row) == 11 and row[0] == "2522636":
                row.insert(2, "")

            if len(row) != 12:
                raise ValueError(
                    f"Row {line_no}: expected 12 columns, got {len(row)}. "
                    "Inspect source delimiter/quoting."
                )
            output_row = []
            for i, value in enumerate(row):
                value = value.strip()
                output_row.append(r"\N" if i in NULLABLE and value == "" else value)
            writer.writerow(output_row)
            count += 1
    print(f"Prepared {count:,} records: {OUTPUT}")
    if count != 2_528_312:
        print("WARNING: expected 2,528,312 records based on the project run.")

if __name__ == "__main__":
    main()
