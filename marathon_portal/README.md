# 🏅 Marathon Registration Portal — Data Engineering Capstone

> **A production-grade, end-to-end Data Engineering project** covering ingestion, transformation, data quality, PostgreSQL storage, Airflow orchestration, a live Streamlit dashboard, AWS cloud deployment, and Kafka streaming simulation.

---

## 📐 Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│                     DATA SOURCES                                     │
│   CSV Files (data/raw/)          REST API (simulated)                │
└────────────────┬─────────────────────────────┬───────────────────────┘
                 │                             │
                 ▼                             ▼
┌──────────────────────────────────────────────────────────────────────┐
│              INGESTION  (scripts/ingestion/ingest.py)                │
│  • Read 4 CSVs + merge 50 API participants                           │
│  • HTTP retry/back-off via urllib3                                   │
│  • Returns Dict[str, pd.DataFrame]                                   │
└───────────────────────────────┬──────────────────────────────────────┘
                                │
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│           TRANSFORMATION  (scripts/transformation/transform.py)      │
│  • Name/city normalisation   • Age & email validation                │
│  • Deduplication             • FK integrity checks                   │
│  • DQ flag column            • Saves data/processed/*_clean.csv      │
└───────────────────────────────┬──────────────────────────────────────┘
                                │
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│         DATA QUALITY CHECKS  (scripts/pipeline/quality_checks.py)   │
│  10 rules: null emails, age range, duplicate IDs, FK integrity,      │
│  payment status, result status, minimum row counts…                  │
│  CRITICAL failures halt the pipeline immediately.                    │
└───────────────────────────────┬──────────────────────────────────────┘
                                │
                    ┌───────────┴──────────┐
                    │                      │
                    ▼                      ▼
┌─────────────────────────┐   ┌───────────────────────────────────────┐
│  POSTGRESQL (OLTP)      │   │  STAR SCHEMA (Warehouse)              │
│  ─────────────────────  │   │  ──────────────────────────────────── │
│  marathon.participants  │   │  dim_participants                     │
│  marathon.events        │   │  dim_events                           │
│  marathon.registrations │   │  dim_date                             │
│  marathon.results       │   │  fact_registrations                   │
└─────────────────────────┘   └───────────────────────────────────────┘
                    │
                    ▼
┌──────────────────────────────────────────────────────────────────────┐
│          AIRFLOW DAG  (dags/marathon_etl_dag.py)                     │
│  start → ingest → transform → quality_check → load → notify         │
│  Schedule: 0 2 * * *  |  Retries: 3  |  XCom state passing          │
└───────────────────────────────┬──────────────────────────────────────┘
                                │
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│          STREAMLIT DASHBOARD  (dashboard/app.py)                     │
│  Registrations/event • City map • Age histogram • Gender donut       │
│  Top runners table  • Revenue trend • Payment breakdown              │
└───────────────────────────────┬──────────────────────────────────────┘
                                │
                    ┌───────────┴──────────┐
                    ▼                      ▼
         AWS S3 (data lake)        Kafka (streaming sim)
```

---

## 📁 Project Structure

```
marathon_portal/
│
├── config/
│   ├── config.yaml          # Central config with ${ENV_VAR} substitution
│   ├── settings.py          # Config loader → cfg dict
│   └── logger.py            # Rotating-file + console logger factory
│
├── data/
│   ├── raw/                 # Source CSVs (participants, events, registrations, results)
│   ├── processed/           # Cleaned CSVs (*_clean.csv)
│   └── warehouse/           # Star-schema exports (Parquet ready)
│
├── scripts/
│   ├── generate_data.py     # Synthetic dataset generator (1050+ rows)
│   ├── ingestion/
│   │   └── ingest.py        # CSV + API ingestion layer
│   ├── transformation/
│   │   └── transform.py     # Cleaning, validation, normalisation
│   ├── loading/
│   │   └── load.py          # PostgreSQL upsert + warehouse loader
│   ├── pipeline/
│   │   ├── pipeline.py      # Main ETL orchestrator (CLI)
│   │   └── quality_checks.py# 10+ DQ rules, DataQualityError
│   ├── cloud/
│   │   └── aws_upload.py    # S3 upload + EC2 deployment guide
│   └── streaming/
│       └── kafka_simulator.py # Producer/consumer simulation
│
├── database/
│   ├── schema.sql           # Full PostgreSQL OLTP + star-schema DDL
│   └── queries.sql          # 9 advanced analytical SQL queries
│
├── dags/
│   └── marathon_etl_dag.py  # Airflow DAG (full code)
│
├── dashboard/
│   └── app.py               # Streamlit dashboard (8 charts)
│
├── docker/
│   ├── docker-compose.yml   # Postgres + Airflow + Streamlit + Kafka
│   └── Dockerfile.dashboard
│
├── logs/                    # Auto-created; pipeline.log lives here
├── .env.example             # Environment variable template
├── requirements.txt         # All Python dependencies
└── README.md
```

---

## 🚀 Quick Start (Local, No Docker)

### 1 — Prerequisites
```bash
Python >= 3.11
PostgreSQL >= 14   (optional for full load; pipeline falls back to CSV)
```

### 2 — Clone & install
```bash
git clone https://github.com/yourorg/marathon-portal.git
cd marathon-portal
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 3 — Configure environment
```bash
cp .env.example .env
# Edit .env — fill in DB_HOST, DB_NAME, DB_USER, DB_PASSWORD
```

### 4 — Generate synthetic data (1050 participants)
```bash
python scripts/generate_data.py
```

### 5 — Apply database schema
```bash
psql -h localhost -U marathon_user -d marathon_db -f database/schema.sql
```

### 6 — Run the full ETL pipeline
```bash
# Production mode (requires DB)
python scripts/pipeline/pipeline.py

# Dry-run (no DB needed — great for testing)
python scripts/pipeline/pipeline.py --dry-run
```

### 7 — Launch the dashboard
```bash
streamlit run dashboard/app.py
# Open http://localhost:8501
```

---

## 🐳 Quick Start (Docker — Recommended)

```bash
# Copy and fill env file
cp .env.example .env

# Start all services
cd docker
docker compose up -d

# Services:
#   PostgreSQL     → localhost:5432
#   Airflow UI     → http://localhost:8080  (admin / admin)
#   Dashboard      → http://localhost:8501
#   Kafka          → localhost:9092
```

---

## ⚡ Running Individual Modules

```bash
# Ingestion only
python -c "from scripts.ingestion.ingest import run_ingestion; run_ingestion()"

# Transformation only (reads processed CSVs)
python scripts/transformation/transform.py

# Quality checks only
python scripts/pipeline/quality_checks.py

# Kafka producer (streams 50 events to console if no broker)
python scripts/streaming/kafka_simulator.py producer

# AWS S3 upload
python scripts/cloud/aws_upload.py --upload-processed

# EC2 deployment guide
python scripts/cloud/aws_upload.py --ec2-guide
```

---

## 🗄️ Database Design

### OLTP Tables (3NF)
| Table | Primary Key | Description |
|---|---|---|
| `events` | `event_id` | Marathon events catalog |
| `participants` | `participant_id` | Individual runner profiles |
| `registrations` | `registration_id` | Event ↔ Participant bridge |
| `results` | `result_id` | Finish times and positions |

### Star Schema (Data Warehouse)
```
                    ┌──────────────────┐
                    │   dim_date       │
                    │  date_key (PK)   │
                    └────────┬─────────┘
                             │
┌──────────────┐   ┌─────────▼──────────────┐   ┌────────────────┐
│dim_participants│◄─┤  fact_registrations    ├──►│  dim_events    │
│participant_key│  │  fact_id (PK)          │   │  event_key(PK) │
│(PK)           │  │  participant_key (FK)  │   │                │
└──────────────┘  │  event_key (FK)        │   └────────────────┘
                   │  date_key (FK)         │
                   │  amount_paid           │
                   │  finish_time_secs      │
                   │  race_status           │
                   └────────────────────────┘
```

**Design rationale:** The fact table stores one row per registration, with foreign keys to all four dimensions. Slowly-changing dimension (SCD Type 2) scaffolding is included in `dim_participants` via `effective_from`/`effective_to` columns.

---

## 📊 Advanced SQL Queries (database/queries.sql)

| # | Query | Technique |
|---|---|---|
| Q1 | Registrations + revenue per event | `GROUP BY` + `FILTER` |
| Q2 | Top 10 fastest finishers per event | `RANK() OVER (PARTITION BY ...)` |
| Q3 | City-wise participation + gender breakdown | `FILTER`, conditional aggregation |
| Q4 | Age distribution in buckets | `CASE WHEN` grouping |
| Q5 | Cumulative daily registrations | `SUM() OVER (ROWS UNBOUNDED PRECEDING)` |
| Q6 | Multi-event participants | `HAVING COUNT > 1`, `STRING_AGG` |
| Q7 | Event completion rates + avg pace | Multiple `LEFT JOIN` + `FILTER` |
| Q8 | Category rank + gap to next runner | `RANK`, `LAG` window functions |
| Q9 | Monthly revenue with cumulative total | Running total window function |

---

## ✅ Data Quality Rules

| Rule | Severity | Table |
|---|---|---|
| Null email < 10% | WARNING | participants |
| Age in [10, 100] | CRITICAL | participants |
| No duplicate participant IDs | CRITICAL | participants |
| No duplicate registration IDs | CRITICAL | registrations |
| Valid payment status | WARNING | registrations |
| Valid result status | WARNING | results |
| FK: registrations → participants | CRITICAL | registrations |
| FK: registrations → events | CRITICAL | registrations |
| Minimum row count (participants ≥ 100) | CRITICAL | participants |
| Minimum row count (registrations ≥ 50) | CRITICAL | registrations |

---

## ☁️ AWS Cloud Deployment

See `scripts/cloud/aws_upload.py` or run:
```bash
python scripts/cloud/aws_upload.py --ec2-guide
```

Key steps:
1. Launch EC2 (Ubuntu, t3.medium)
2. Install Python + PostgreSQL client
3. Clone repo, configure `.env`
4. Run `pipeline.py`
5. Upload results: `aws_upload.py --upload-processed`
6. Serve dashboard on port 8501

---

## 🌊 Kafka Streaming Simulation

```bash
# Terminal 1 — producer (streams events at 2/s)
python scripts/streaming/kafka_simulator.py producer

# Terminal 2 — consumer (validates + logs events)
python scripts/streaming/kafka_simulator.py consumer
```

Works in **console-only simulation mode** even without a running Kafka broker.

---

## 📋 Module Summary

| Module | File | Purpose |
|---|---|---|
| Config | `config/settings.py` | YAML + `.env` loader with `${VAR}` resolution |
| Logger | `config/logger.py` | Rotating file + console handler factory |
| Data Gen | `scripts/generate_data.py` | 1050-row Faker-based synthetic dataset |
| Ingestion | `scripts/ingestion/ingest.py` | CSV reader + HTTP API with retry logic |
| Transform | `scripts/transformation/transform.py` | Cleaning, validation, normalisation |
| DQ Checks | `scripts/pipeline/quality_checks.py` | 10 rules; CRITICAL halts pipeline |
| Loading | `scripts/loading/load.py` | PostgreSQL upsert + star-schema loader |
| Pipeline | `scripts/pipeline/pipeline.py` | CLI orchestrator with `--dry-run` |
| Schema | `database/schema.sql` | OLTP + warehouse DDL, indexes, triggers |
| Queries | `database/queries.sql` | 9 analytical queries with window functions |
| Airflow | `dags/marathon_etl_dag.py` | Scheduled DAG, XCom, retries, alerts |
| Dashboard | `dashboard/app.py` | Streamlit + Plotly, 8 interactive charts |
| AWS | `scripts/cloud/aws_upload.py` | S3 upload + EC2 deployment guide |
| Kafka | `scripts/streaming/kafka_simulator.py` | Producer/consumer + console sim |
| Docker | `docker/docker-compose.yml` | Full stack: PG + Airflow + Streamlit + Kafka |

---

## 🛠️ Coding Standards

- **PEP 8** compliant — `black` + `flake8` + `isort` configured
- **Type hints** on all public functions
- **Docstrings** (Google style) on every module and function
- **Modular design** — each phase is independently importable and testable
- **No hard-coded credentials** — all secrets via environment variables
- **Logging** over `print` — structured, rotating, levelled
- **Fail-fast** — CRITICAL DQ violations stop the pipeline before DB write

---

## 👨‍💻 Author

**Data Engineering Capstone Project**  
KIIT University | 2024–25  
Stack: Python · PostgreSQL · Apache Airflow · Streamlit · Docker · AWS · Kafka
