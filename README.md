# Bitmap Index Project

This repository contains implementations and experiments on bitmap indexing techniques based on the paper *Bitmap Index Design and Evaluation* by Chan and Ioannidis (SIGMOD 1998).

The project is organized into two independent parts.

## 1. Paper Reproduction (`Paper_Code/`)

This folder contains Python implementations of experiments corresponding to different sections of the research paper.

The experiments cover:

- Range evaluation algorithms and bitmap operations.
- Bitmap evaluation cost models and encoding comparisons.
- Space-time trade-offs and knee identification.
- Time-optimal bitmap indexes under space constraints.
- Bitmap compression and storage.
- Bitmap buffering.

Each experiment has its own folder containing its Python implementation, results, and a README with instructions.

**Setup:**

```bash
cd Paper_Code
pip install -r requirements.txt
```

Refer to the README inside each experiment folder for execution instructions and configuration details.

## 2. JOB Dataset Experiments (`Bitmap_Project_Reproduction_JOB/`)

This folder contains experiments using the Join Order Benchmark (JOB) IMDb dataset and ClickHouse.

It evaluates bitmap index configurations on the `title` relation, including:

- Single-component bitmap indexes.
- Two-component bitmap indexes.
- Three-component bitmap indexes.
- Equality and range encodings.

The experiments measure query correctness, index storage, construction time, and query performance against regular SQL queries.

**Technology used:**
- Python
- ClickHouse
- Docker
- SQL
- JOB IMDb dataset

**Setup and execution:**

Refer to [`Bitmap_Project_Reproduction_JOB/README.md`](Bitmap_Project_Reproduction_JOB/README.md) for the complete setup and execution instructions.

A shorter workflow is available in [`Bitmap_Project_Reproduction_JOB/RUN_GUIDE.md`](Bitmap_Project_Reproduction_JOB/RUN_GUIDE.md).

## Repository Structure

```text
bitmap-index/
│
├── Paper_Code/
│   ├── Section_01_to_02_Range_Evaluation_Benchmark/
│   ├── Section_03_to_05_Bitmap_Paper_Experiments/
│   ├── Section_07_Knee_Space_Time_Tradeoff/
│   ├── Section_08_Time_Optimal_Under_Space_Constraint/
│   ├── Section_09_Bitmap_Compression_and_Storage/
│   ├── Section_10_Bitmap_Buffering/
│   └── requirements.txt
│
├── Bitmap_Project_Reproduction_JOB/
│   ├── scripts/
│   ├── sql/
│   ├── results/
│   ├── PROJECT_SCOPE.md
│   ├── RUN_GUIDE.md
│   ├── README.md
│   └── requirements.txt
│
└── README.md
```

## Notes

- The two experiment folders are independent and have separate setup instructions and dependencies.
- Paper reproduction experiments use synthetic data as documented in their respective experiment guides.
- JOB experiments use the IMDb data from the Join Order Benchmark.
- Results already included in the repository are recorded experiment outputs. Running the scripts again may produce different timing measurements.