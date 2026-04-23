"""
scripts/ingestion/ingest.py
---------------------------
Data ingestion layer for the Marathon Registration Portal.
Supports:
  1. CSV file ingestion from data/raw/
  2. Simulated REST API ingestion (mocked endpoint)

Both paths return a dict of {table_name: pd.DataFrame}.
"""

import json
import time
import random
from pathlib import Path
from typing import Dict

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from config.logger import get_logger
from config.settings import cfg

logger = get_logger(__name__)

# ─────────────────────────────────────────────────────────────
# CSV Ingestion
# ─────────────────────────────────────────────────────────────

def ingest_from_csv(raw_dir: str | None = None) -> Dict[str, pd.DataFrame]:
    """
    Read all configured CSV files from data/raw/ into DataFrames.

    Args:
        raw_dir: Override path; defaults to cfg["paths"]["raw"].

    Returns:
        dict mapping table name → DataFrame.
    """
    raw_dir = Path(raw_dir or cfg["paths"]["raw"])
    files   = cfg["ingestion"]["csv_files"]
    frames: Dict[str, pd.DataFrame] = {}

    logger.info("📂 Starting CSV ingestion from: %s", raw_dir)

    for fname in files:
        fpath = raw_dir / fname
        if not fpath.exists():
            logger.warning("  ⚠  File not found, skipping: %s", fpath)
            continue
        try:
            df = pd.read_csv(fpath, dtype=str, na_values=["", "None", "NULL", "null"])
            table = fname.replace(".csv", "")
            frames[table] = df
            logger.info("  ✔  %-20s → %5d rows, %d cols", fname, len(df), df.shape[1])
        except Exception as exc:
            logger.error("  ✖  Failed to read %s: %s", fname, exc)

    logger.info("CSV ingestion complete. Tables loaded: %s", list(frames.keys()))
    return frames


# ─────────────────────────────────────────────────────────────
# HTTP Session with retry logic
# ─────────────────────────────────────────────────────────────

def _build_session() -> requests.Session:
    """Return a requests Session with exponential back-off retries."""
    session = requests.Session()
    retry   = Retry(
        total=cfg["ingestion"]["api"]["retry_max"],
        backoff_factor=cfg["ingestion"]["api"]["retry_wait"],
        status_forcelist=[429, 500, 502, 503, 504],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://",  adapter)
    return session


# ─────────────────────────────────────────────────────────────
# API Ingestion (simulated)
# ─────────────────────────────────────────────────────────────

def _mock_api_response(endpoint: str) -> list[dict]:
    """
    Simulate an external REST API returning JSON data.
    In production replace this with real HTTP calls.
    """
    random.seed(99)
    if endpoint == "participants":
        return [
            {
                "participant_id": f"API_P{i:04d}",
                "first_name":     f"Racer{i}",
                "last_name":      "API",
                "email":          f"racer{i}@api.example.com",
                "phone":          f"9{random.randint(100000000, 999999999)}",
                "dob":            "1990-06-15",
                "age":            random.randint(20, 55),
                "gender":         random.choice(["Male", "Female"]),
                "city":           random.choice(["Mumbai", "Delhi", "Chennai"]),
                "blood_group":    "O+",
                "t_shirt_size":   "M",
                "emergency_contact": "Emergency Contact",
                "emergency_phone":   "9000000000",
                "registered_at":     "2024-03-01 10:00:00",
            }
            for i in range(1, 51)           # 50 simulated API participants
        ]
    return []


def ingest_from_api(endpoint: str = "participants") -> pd.DataFrame:
    """
    Fetch data from a REST API (or its simulation).

    Args:
        endpoint: API resource name.

    Returns:
        DataFrame of ingested records.
    """
    api_cfg = cfg["ingestion"]["api"]
    base    = api_cfg.get("base_url", "")

    logger.info("🌐 Starting API ingestion: endpoint='%s'", endpoint)

    # ── Use real HTTP if base_url is configured, else use mock ───────────
    if base and not base.startswith("${"):
        session = _build_session()
        url     = f"{base}/{endpoint}"
        headers = {"X-API-Key": api_cfg.get("api_key", "")}
        try:
            resp = session.get(url, headers=headers, timeout=api_cfg["timeout_s"])
            resp.raise_for_status()
            records = resp.json()
            logger.info("  ✔  API returned %d records from %s", len(records), url)
        except requests.exceptions.RequestException as exc:
            logger.error("  ✖  API call failed: %s — falling back to mock", exc)
            records = _mock_api_response(endpoint)
    else:
        logger.warning("  ℹ  No API base URL configured — using mock data")
        time.sleep(0.3)                    # simulate network latency
        records = _mock_api_response(endpoint)

    df = pd.DataFrame(records)
    logger.info("API ingestion complete: %d rows, %d cols", len(df), df.shape[1])
    return df


# ─────────────────────────────────────────────────────────────
# Combined ingestion entry-point
# ─────────────────────────────────────────────────────────────

def run_ingestion() -> Dict[str, pd.DataFrame]:
    """
    Run full ingestion: CSV files + API.
    Merges API participants into the CSV participants DataFrame.

    Returns:
        Combined dict of DataFrames.
    """
    logger.info("=" * 60)
    logger.info("INGESTION PHASE START")
    logger.info("=" * 60)

    frames = ingest_from_csv()

    # Append API participants to existing participants table
    api_participants = ingest_from_api("participants")
    if "participants" in frames and not api_participants.empty:
        frames["participants"] = pd.concat(
            [frames["participants"], api_participants], ignore_index=True
        )
        logger.info(
            "Merged API participants → total participants: %d",
            len(frames["participants"]),
        )

    logger.info("INGESTION PHASE COMPLETE — tables: %s", list(frames.keys()))
    return frames


if __name__ == "__main__":
    data = run_ingestion()
    for name, df in data.items():
        print(f"  {name}: {df.shape}")
