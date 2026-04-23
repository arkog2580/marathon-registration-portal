"""
scripts/loading/load.py
-----------------------
Loads cleaned DataFrames into PostgreSQL using SQLAlchemy (upsert logic).
Falls back to CSV persistence if no DB connection is available.
"""

from pathlib import Path
from typing import Dict

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from config.logger import get_logger
from config.settings import cfg

logger = get_logger(__name__)


# ─────────────────────────────────────────────────────────────
# Engine factory
# ─────────────────────────────────────────────────────────────

def get_engine():
    """Build and return a SQLAlchemy engine from config."""
    db = cfg["database"]
    url = (
        f"postgresql+psycopg2://{db['user']}:{db['password']}"
        f"@{db['host']}:{db['port']}/{db['name']}"
    )
    engine = create_engine(
        url,
        pool_size=db.get("pool_size", 5),
        max_overflow=db.get("max_overflow", 10),
        pool_pre_ping=True,
    )
    logger.info("DB engine created: %s@%s:%s/%s", db["user"], db["host"], db["port"], db["name"])
    return engine


# ─────────────────────────────────────────────────────────────
# Table → primary-key map
# ─────────────────────────────────────────────────────────────

TABLE_PK: dict[str, str] = {
    "events":        "event_id",
    "participants":  "participant_id",
    "registrations": "registration_id",
    "results":       "result_id",
}

# Columns that do NOT exist on the OLTP tables (transformation artefacts)
DROP_COLS: dict[str, list[str]] = {
    "participants": [],   # dq_flag is kept
}


def _upsert(engine, schema: str, table: str, df: pd.DataFrame, pk: str) -> int:
    """
    Perform an INSERT … ON CONFLICT DO UPDATE (upsert) for each row.
    Returns the number of rows processed.
    """
    if df.empty:
        logger.warning("  ⚠  %s: DataFrame is empty, skipping.", table)
        return 0

    records = df.where(pd.notnull(df), None).to_dict("records")
    cols    = list(df.columns)

    with engine.begin() as conn:
        stmt = pg_insert(
            text(f"{schema}.{table}")        # type: ignore[arg-type]
        )
        # Build the SET clause for all non-PK columns
        update_dict = {c: stmt.excluded[c] for c in cols if c != pk}
        stmt = stmt.on_conflict_do_update(index_elements=[pk], set_=update_dict)

        # SQLAlchemy core bulk insert (chunked)
        chunk = 500
        total = 0
        for i in range(0, len(records), chunk):
            conn.execute(stmt, records[i : i + chunk])
            total += len(records[i : i + chunk])

    logger.info("  ✔  %s: upserted %d rows", table, total)
    return total


# ─────────────────────────────────────────────────────────────
# CSV fallback
# ─────────────────────────────────────────────────────────────

def _save_to_csv(frames: Dict[str, pd.DataFrame]) -> None:
    """Persist DataFrames to data/processed/ as fallback when DB is unavailable."""
    out_dir = Path(cfg["paths"]["processed"])
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in frames.items():
        path = out_dir / f"{name}_loaded.csv"
        df.to_csv(path, index=False)
        logger.info("  💾 CSV fallback saved: %s", path)


# ─────────────────────────────────────────────────────────────
# Warehouse loader (fact + dim tables)
# ─────────────────────────────────────────────────────────────

def _build_dim_date(engine, schema: str, start: str = "2024-01-01", end: str = "2025-12-31"):
    """Populate dim_date with a range of dates."""
    dates = pd.date_range(start, end)
    df = pd.DataFrame({
        "date_key":   dates.strftime("%Y%m%d").astype(int),
        "full_date":  dates.date,
        "day":        dates.day,
        "month":      dates.month,
        "month_name": dates.strftime("%B"),
        "quarter":    dates.quarter,
        "year":       dates.year,
        "day_of_week":dates.dayofweek,
        "day_name":   dates.strftime("%A"),
        "is_weekend": dates.dayofweek >= 5,
    })
    df.to_sql("dim_date", engine, schema=schema, if_exists="replace", index=False)
    logger.info("  ✔  dim_date populated: %d rows", len(df))


def load_warehouse(
    engine,
    frames: Dict[str, pd.DataFrame],
    schema: str = "marathon",
) -> None:
    """
    Populate the star-schema warehouse tables from cleaned OLTP frames.
    """
    logger.info("── Loading data warehouse ───────────────────────────")
    _build_dim_date(engine, schema)

    if "participants" in frames:
        dim_p = frames["participants"][
            ["participant_id","first_name","last_name","email","gender","age","city","t_shirt_size"]
        ].copy()
        dim_p["full_name"] = (
            dim_p["first_name"].fillna("") + " " + dim_p["last_name"].fillna("")
        ).str.strip()
        dim_p.drop(columns=["first_name","last_name"], inplace=True)
        dim_p.to_sql("dim_participants", engine, schema=schema, if_exists="replace", index=False)
        logger.info("  ✔  dim_participants: %d rows", len(dim_p))

    if "events" in frames:
        frames["events"].rename(columns={"date": "event_date", "name": "event_name"}).to_sql(
            "dim_events", engine, schema=schema, if_exists="replace", index=False
        )
        logger.info("  ✔  dim_events: %d rows", len(frames["events"]))


# ─────────────────────────────────────────────────────────────
# Main entry-point
# ─────────────────────────────────────────────────────────────

LOAD_ORDER = ["events", "participants", "registrations", "results"]


def run_loading(frames: Dict[str, pd.DataFrame]) -> None:
    """
    Load all cleaned DataFrames into PostgreSQL.
    Falls back to CSV if the database is not reachable.

    Args:
        frames: Dict of cleaned DataFrames from the transformation phase.
    """
    logger.info("=" * 60)
    logger.info("LOADING PHASE START")
    logger.info("=" * 60)

    try:
        engine = get_engine()
        # Verify connection
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        logger.info("✅ Database connection verified")

        schema = cfg["database"].get("schema", "marathon")

        # Load OLTP tables in FK-safe order
        for table in LOAD_ORDER:
            if table not in frames:
                logger.warning("  ⚠  Table '%s' not in frames – skipping", table)
                continue
            df = frames[table].copy()
            pk = TABLE_PK[table]

            # Drop temp columns not present in the DB schema
            drop = DROP_COLS.get(table, [])
            df.drop(columns=[c for c in drop if c in df.columns], inplace=True)

            # Convert datetime columns to string (PostgreSQL compatible)
            for col in df.select_dtypes(include=["datetime64[ns]","datetime64[ns, UTC]"]).columns:
                df[col] = df[col].astype(str).replace("NaT", None)

            _upsert(engine, schema, table, df, pk)

        # Populate warehouse dimensions
        load_warehouse(engine, frames, schema)

        logger.info("LOADING PHASE COMPLETE")

    except SQLAlchemyError as exc:
        logger.error("❌ Database error: %s", exc)
        logger.warning("Falling back to CSV persistence...")
        _save_to_csv(frames)

    except Exception as exc:
        logger.error("❌ Unexpected error in loading phase: %s", exc)
        _save_to_csv(frames)


if __name__ == "__main__":
    # Standalone test – load processed CSVs and attempt DB load
    from pathlib import Path
    processed = Path(cfg["paths"]["processed"])
    test_frames = {}
    for csv_file in processed.glob("*_clean.csv"):
        name = csv_file.stem.replace("_clean", "")
        test_frames[name] = pd.read_csv(csv_file)
        print(f"  Loaded {name}: {len(test_frames[name])} rows")
    run_loading(test_frames)
