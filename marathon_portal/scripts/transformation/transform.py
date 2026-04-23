"""
scripts/transformation/transform.py
-------------------------------------
Data transformation & cleaning layer for the Marathon Portal.

Operations per table
--------------------
participants  : name normalisation, city mapping, age/email validation,
                deduplication, DOB parsing
events        : type casting, distance validation
registrations : status standardisation, deduplication, FK existence check
results       : finish-time parsing, status normalisation

All operations are logged to logs/pipeline.log.
"""

import re
from pathlib import Path
from typing import Dict, Tuple

import pandas as pd
import numpy as np

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from config.logger import get_logger
from config.settings import cfg

logger = get_logger(__name__)

# ─────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────

EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.]+$")
_CITY_ALIASES: dict[str, str] = {
    k.lower(): v for k, v in cfg["transformation"]["city_aliases"].items()
}


def _normalise_name(s: str | None) -> str | None:
    """Title-case and strip extra whitespace from a name string."""
    if pd.isna(s) or not str(s).strip():
        return None
    return re.sub(r"\s+", " ", str(s).strip()).title()


def _normalise_city(s: str | None) -> str | None:
    if pd.isna(s) or not str(s).strip():
        return None
    clean = str(s).strip().lower()
    return _CITY_ALIASES.get(clean, str(s).strip().title())


def _is_valid_email(s) -> bool:
    if pd.isna(s):
        return False
    return bool(EMAIL_RE.match(str(s).strip()))


def _log_summary(table: str, before: int, after: int, issues: dict[str, int]) -> None:
    logger.info("  [%s] rows: %d → %d | issues: %s", table, before, after, issues)


# ─────────────────────────────────────────────────────────────
# Participants
# ─────────────────────────────────────────────────────────────

def transform_participants(df: pd.DataFrame) -> Tuple[pd.DataFrame, dict]:
    """
    Clean and validate the participants table.

    Returns:
        (cleaned_df, quality_report_dict)
    """
    logger.info("── Transforming: participants ──────────────────────")
    before = len(df)
    report: dict[str, int] = {}

    # ── Strip whitespace on all string columns ────────────────────────
    str_cols = df.select_dtypes("object").columns
    df[str_cols] = df[str_cols].apply(lambda c: c.str.strip())

    # ── Normalise names ───────────────────────────────────────────────
    df["first_name"] = df["first_name"].apply(_normalise_name)
    df["last_name"]  = df["last_name"].apply(_normalise_name)

    # ── Email validation ──────────────────────────────────────────────
    invalid_email_mask = ~df["email"].apply(_is_valid_email)
    report["invalid_emails"] = int(invalid_email_mask.sum())
    df.loc[invalid_email_mask, "email"] = np.nan
    logger.info("    emails: %d invalid → set to NaN", report["invalid_emails"])

    # ── Age validation ────────────────────────────────────────────────
    df["age"] = pd.to_numeric(df["age"], errors="coerce")
    age_min, age_max = cfg["transformation"]["age"]["min_valid"], cfg["transformation"]["age"]["max_valid"]
    invalid_age_mask = ~df["age"].between(age_min, age_max, inclusive="both")
    report["invalid_ages"] = int(invalid_age_mask.sum())
    df.loc[invalid_age_mask, "age"] = np.nan
    logger.info("    ages: %d out-of-range [%d, %d] → set to NaN", report["invalid_ages"], age_min, age_max)

    # ── DOB parsing ───────────────────────────────────────────────────
    df["dob"] = pd.to_datetime(df["dob"], errors="coerce")

    # ── City normalisation ────────────────────────────────────────────
    df["city"] = df["city"].apply(_normalise_city)

    # ── Deduplication (by participant_id) ─────────────────────────────
    dup_mask = df.duplicated(subset=["participant_id"], keep="first")
    report["duplicate_ids"] = int(dup_mask.sum())
    df = df[~dup_mask].reset_index(drop=True)
    logger.info("    duplicates removed: %d", report["duplicate_ids"])

    # ── Null-email rows: flag but keep (allow re-contact later) ───────
    report["null_emails"] = int(df["email"].isna().sum())
    logger.info("    remaining null emails: %d", report["null_emails"])

    # ── Add data-quality flag column ──────────────────────────────────
    df["dq_flag"] = (
        df["email"].isna() | df["age"].isna() | df["first_name"].isna()
    ).map({True: "REVIEW", False: "OK"})

    after = len(df)
    _log_summary("participants", before, after, report)
    return df.reset_index(drop=True), report


# ─────────────────────────────────────────────────────────────
# Events
# ─────────────────────────────────────────────────────────────

def transform_events(df: pd.DataFrame) -> Tuple[pd.DataFrame, dict]:
    logger.info("── Transforming: events ────────────────────────────")
    before = len(df)
    report: dict[str, int] = {}

    df["date"]        = pd.to_datetime(df["date"], errors="coerce")
    df["distance_km"] = pd.to_numeric(df["distance_km"], errors="coerce")

    invalid_dist = df["distance_km"].isna() | (df["distance_km"] <= 0)
    report["invalid_distance"] = int(invalid_dist.sum())

    dup = df.duplicated(subset=["event_id"], keep="first")
    report["duplicate_event_ids"] = int(dup.sum())
    df = df[~dup].reset_index(drop=True)

    _log_summary("events", before, len(df), report)
    return df, report


# ─────────────────────────────────────────────────────────────
# Registrations
# ─────────────────────────────────────────────────────────────

VALID_PAYMENT = {"Paid", "Pending", "Refunded"}
VALID_KIT     = {"Yes", "No"}

def transform_registrations(
    df: pd.DataFrame,
    valid_participant_ids: set,
    valid_event_ids: set,
) -> Tuple[pd.DataFrame, dict]:
    logger.info("── Transforming: registrations ─────────────────────")
    before = len(df)
    report: dict[str, int] = {}

    # ── Standardise payment status ────────────────────────────────────
    df["payment_status"] = df["payment_status"].str.strip().str.title()
    invalid_payment = ~df["payment_status"].isin(VALID_PAYMENT)
    report["invalid_payment_status"] = int(invalid_payment.sum())
    df.loc[invalid_payment, "payment_status"] = "Unknown"

    # ── Standardise kit_collected ─────────────────────────────────────
    df["kit_collected"] = df["kit_collected"].str.strip().str.title()

    # ── Amount paid ───────────────────────────────────────────────────
    df["amount_paid"] = pd.to_numeric(df["amount_paid"], errors="coerce").fillna(0.0)

    # ── FK validation ─────────────────────────────────────────────────
    orphan_participant = ~df["participant_id"].isin(valid_participant_ids)
    orphan_event       = ~df["event_id"].isin(valid_event_ids)
    report["orphan_participants"] = int(orphan_participant.sum())
    report["orphan_events"]       = int(orphan_event.sum())
    df = df[~orphan_participant & ~orphan_event].reset_index(drop=True)
    logger.info("    FK violations removed: %d participant, %d event",
                report["orphan_participants"], report["orphan_events"])

    # ── Deduplication ─────────────────────────────────────────────────
    dup = df.duplicated(subset=["registration_id"], keep="first")
    report["duplicates"] = int(dup.sum())
    df = df[~dup].reset_index(drop=True)

    # ── registration_date ─────────────────────────────────────────────
    df["registration_date"] = pd.to_datetime(df["registration_date"], errors="coerce")

    _log_summary("registrations", before, len(df), report)
    return df, report


# ─────────────────────────────────────────────────────────────
# Results
# ─────────────────────────────────────────────────────────────

VALID_STATUS = {"Finished", "DNF", "DNS"}

def transform_results(
    df: pd.DataFrame,
    valid_registration_ids: set,
) -> Tuple[pd.DataFrame, dict]:
    logger.info("── Transforming: results ───────────────────────────")
    before = len(df)
    report: dict[str, int] = {}

    # ── Status normalisation ──────────────────────────────────────────
    df["status"] = df["status"].str.strip().str.title()
    inv_status = ~df["status"].isin(VALID_STATUS)
    report["invalid_status"] = int(inv_status.sum())
    df.loc[inv_status, "status"] = "Unknown"

    # ── Numeric columns ───────────────────────────────────────────────
    df["finish_time_secs"]   = pd.to_numeric(df["finish_time_secs"],   errors="coerce")
    df["position_overall"]   = pd.to_numeric(df["position_overall"],   errors="coerce")
    df["position_category"]  = pd.to_numeric(df["position_category"],  errors="coerce")
    df["pace_per_km"]        = pd.to_numeric(df["pace_per_km"],        errors="coerce")

    # ── FK validation ─────────────────────────────────────────────────
    orphan = ~df["registration_id"].isin(valid_registration_ids)
    report["orphan_registrations"] = int(orphan.sum())
    df = df[~orphan].reset_index(drop=True)

    # ── Deduplication ─────────────────────────────────────────────────
    dup = df.duplicated(subset=["result_id"], keep="first")
    report["duplicates"] = int(dup.sum())
    df = df[~dup].reset_index(drop=True)

    _log_summary("results", before, len(df), report)
    return df, report


# ─────────────────────────────────────────────────────────────
# Orchestration entry-point
# ─────────────────────────────────────────────────────────────

def run_transformation(frames: Dict[str, pd.DataFrame]) -> Dict[str, pd.DataFrame]:
    """
    Apply all transformations to ingested DataFrames.

    Args:
        frames: Output from ingestion phase.

    Returns:
        Dict of cleaned DataFrames.
    """
    logger.info("=" * 60)
    logger.info("TRANSFORMATION PHASE START")
    logger.info("=" * 60)

    cleaned: Dict[str, pd.DataFrame] = {}
    quality_report: dict = {}

    # ── Events first (needed for FK checks) ──────────────────────────
    if "events" in frames:
        cleaned["events"], quality_report["events"] = transform_events(frames["events"].copy())

    # ── Participants ──────────────────────────────────────────────────
    if "participants" in frames:
        cleaned["participants"], quality_report["participants"] = (
            transform_participants(frames["participants"].copy())
        )

    # ── Registrations (needs valid participant + event IDs) ───────────
    if "registrations" in frames:
        p_ids = set(cleaned.get("participants", pd.DataFrame()).get("participant_id", pd.Series()))
        e_ids = set(cleaned.get("events",       pd.DataFrame()).get("event_id",       pd.Series()))
        cleaned["registrations"], quality_report["registrations"] = (
            transform_registrations(frames["registrations"].copy(), p_ids, e_ids)
        )

    # ── Results (needs valid registration IDs) ────────────────────────
    if "results" in frames:
        r_ids = set(cleaned.get("registrations", pd.DataFrame()).get("registration_id", pd.Series()))
        cleaned["results"], quality_report["results"] = (
            transform_results(frames["results"].copy(), r_ids)
        )

    # ── Persist processed data ────────────────────────────────────────
    processed_dir = Path(cfg["paths"]["processed"])
    processed_dir.mkdir(parents=True, exist_ok=True)
    for name, df in cleaned.items():
        out = processed_dir / f"{name}_clean.csv"
        df.to_csv(out, index=False)
        logger.info("  💾 Saved: %s (%d rows)", out, len(df))

    logger.info("TRANSFORMATION PHASE COMPLETE")
    logger.info("Quality Summary: %s", quality_report)
    return cleaned


if __name__ == "__main__":
    # Quick standalone test with minimal dummy data
    dummy = {
        "participants": pd.DataFrame({
            "participant_id": ["P1","P2","P2"],
            "first_name": ["alice","BOB","BOB"],
            "last_name":  ["Smith","Jones","Jones"],
            "email":      ["alice@x.com","not-an-email","not-an-email"],
            "age":        [30, -5, -5],
            "dob":        ["1994-01-01","1990-06-06","1990-06-06"],
            "gender":     ["Female","Male","Male"],
            "city":       ["mumbai","DELHI","DELHI"],
            "blood_group":["O+","A+","A+"],
            "t_shirt_size":["M","L","L"],
            "emergency_contact":["EC1","EC2","EC2"],
            "emergency_phone":["9000","9001","9001"],
            "registered_at":["2024-01-01","2024-01-02","2024-01-02"],
            "phone":["9999","8888","8888"],
        })
    }
    result = run_transformation(dummy)
    print(result["participants"])
