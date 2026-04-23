"""
scripts/pipeline/quality_checks.py
------------------------------------
Data Quality (DQ) validation layer.
Runs after transformation and before loading.
Raises DataQualityError if critical checks fail.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

import pandas as pd

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from config.logger import get_logger

logger = get_logger(__name__)


class DataQualityError(Exception):
    """Raised when a CRITICAL data quality rule is violated."""


@dataclass
class DQResult:
    check_name:  str
    table:       str
    passed:      bool
    severity:    str           # CRITICAL | WARNING | INFO
    detail:      str = ""
    failed_rows: int = 0


# ─────────────────────────────────────────────────────────────
# Individual checks
# ─────────────────────────────────────────────────────────────

def check_no_null_emails(df: pd.DataFrame) -> DQResult:
    null_count = df["email"].isna().sum()
    pct        = null_count / len(df) * 100 if len(df) else 0
    passed     = pct < 10.0          # allow up to 10 % nulls
    return DQResult(
        check_name  = "no_null_emails",
        table       = "participants",
        passed      = passed,
        severity    = "WARNING",
        detail      = f"{null_count} null emails ({pct:.1f}%)",
        failed_rows = int(null_count),
    )


def check_valid_age_range(df: pd.DataFrame) -> DQResult:
    invalid = df["age"].notna() & ~df["age"].between(10, 100)
    count   = int(invalid.sum())
    return DQResult(
        check_name  = "valid_age_range",
        table       = "participants",
        passed      = count == 0,
        severity    = "CRITICAL",
        detail      = f"{count} rows with age outside [10, 100]",
        failed_rows = count,
    )


def check_no_duplicate_participant_ids(df: pd.DataFrame) -> DQResult:
    dup = df.duplicated(subset=["participant_id"]).sum()
    return DQResult(
        check_name  = "no_duplicate_participant_ids",
        table       = "participants",
        passed      = dup == 0,
        severity    = "CRITICAL",
        detail      = f"{dup} duplicate participant_id(s)",
        failed_rows = int(dup),
    )


def check_no_duplicate_registration_ids(df: pd.DataFrame) -> DQResult:
    dup = df.duplicated(subset=["registration_id"]).sum()
    return DQResult(
        check_name  = "no_duplicate_registration_ids",
        table       = "registrations",
        passed      = dup == 0,
        severity    = "CRITICAL",
        detail      = f"{dup} duplicate registration_id(s)",
        failed_rows = int(dup),
    )


def check_payment_status_valid(df: pd.DataFrame) -> DQResult:
    valid   = {"Paid", "Pending", "Refunded", "Unknown"}
    invalid = ~df["payment_status"].isin(valid)
    count   = int(invalid.sum())
    return DQResult(
        check_name  = "valid_payment_status",
        table       = "registrations",
        passed      = count == 0,
        severity    = "WARNING",
        detail      = f"{count} invalid payment_status values",
        failed_rows = count,
    )


def check_result_status_valid(df: pd.DataFrame) -> DQResult:
    valid   = {"Finished", "DNF", "DNS", "Unknown"}
    invalid = ~df["status"].isin(valid)
    count   = int(invalid.sum())
    return DQResult(
        check_name  = "valid_result_status",
        table       = "results",
        passed      = count == 0,
        severity    = "WARNING",
        detail      = f"{count} invalid result status values",
        failed_rows = count,
    )


def check_referential_integrity(
    registrations: pd.DataFrame,
    participants:  pd.DataFrame,
    events:        pd.DataFrame,
) -> List[DQResult]:
    p_ids    = set(participants["participant_id"])
    e_ids    = set(events["event_id"])
    orphan_p = (~registrations["participant_id"].isin(p_ids)).sum()
    orphan_e = (~registrations["event_id"].isin(e_ids)).sum()
    return [
        DQResult(
            check_name  = "fk_registrations_participants",
            table       = "registrations",
            passed      = orphan_p == 0,
            severity    = "CRITICAL",
            detail      = f"{orphan_p} registrations with no matching participant",
            failed_rows = int(orphan_p),
        ),
        DQResult(
            check_name  = "fk_registrations_events",
            table       = "registrations",
            passed      = orphan_e == 0,
            severity    = "CRITICAL",
            detail      = f"{orphan_e} registrations with no matching event",
            failed_rows = int(orphan_e),
        ),
    ]


def check_minimum_row_count(df: pd.DataFrame, table: str, threshold: int = 10) -> DQResult:
    count = len(df)
    return DQResult(
        check_name  = "minimum_row_count",
        table       = table,
        passed      = count >= threshold,
        severity    = "CRITICAL",
        detail      = f"{count} rows (min required: {threshold})",
        failed_rows = 0 if count >= threshold else 1,
    )


# ─────────────────────────────────────────────────────────────
# Orchestration
# ─────────────────────────────────────────────────────────────

def run_quality_checks(frames: Dict[str, pd.DataFrame]) -> List[DQResult]:
    """
    Execute all DQ checks against the provided DataFrames.

    Args:
        frames: Cleaned DataFrames from the transformation phase.

    Returns:
        List of DQResult objects.

    Raises:
        DataQualityError: If any CRITICAL check fails.
    """
    logger.info("=" * 60)
    logger.info("DATA QUALITY CHECK PHASE START")
    logger.info("=" * 60)

    results: List[DQResult] = []

    # ── Participants ──────────────────────────────────────────
    if (p := frames.get("participants")) is not None:
        results.append(check_minimum_row_count(p, "participants", 100))
        results.append(check_no_null_emails(p))
        results.append(check_valid_age_range(p))
        results.append(check_no_duplicate_participant_ids(p))

    # ── Registrations ─────────────────────────────────────────
    if (r := frames.get("registrations")) is not None:
        results.append(check_minimum_row_count(r, "registrations", 50))
        results.append(check_no_duplicate_registration_ids(r))
        results.append(check_payment_status_valid(r))

    # ── Results ───────────────────────────────────────────────
    if (res := frames.get("results")) is not None:
        results.append(check_result_status_valid(res))

    # ── Referential integrity ─────────────────────────────────
    if all(k in frames for k in ("registrations","participants","events")):
        results.extend(
            check_referential_integrity(
                frames["registrations"],
                frames["participants"],
                frames["events"],
            )
        )

    # ── Report ────────────────────────────────────────────────
    passed  = [r for r in results if     r.passed]
    failed  = [r for r in results if not r.passed]
    critical = [r for r in failed  if r.severity == "CRITICAL"]

    logger.info("DQ Summary: %d checks | %d passed | %d failed (%d critical)",
                len(results), len(passed), len(failed), len(critical))

    for r in results:
        icon = "✔" if r.passed else ("✖" if r.severity == "CRITICAL" else "⚠")
        logger.info(
            "  %s [%s] %-40s | %s | %s",
            icon, r.severity, r.check_name, r.table, r.detail,
        )

    if critical:
        msg = f"{len(critical)} CRITICAL DQ check(s) failed: " + \
              ", ".join(c.check_name for c in critical)
        logger.error(msg)
        raise DataQualityError(msg)

    logger.info("DATA QUALITY CHECK PHASE COMPLETE — all critical checks passed ✅")
    return results


if __name__ == "__main__":
    # Smoke test
    dummy_p = pd.DataFrame({
        "participant_id": ["P1","P2"],
        "email": ["a@b.com", None],
        "age": [30, 25],
    })
    dummy_r = pd.DataFrame({
        "registration_id": ["R1","R2"],
        "participant_id":  ["P1","P2"],
        "event_id":        ["E1","E1"],
        "payment_status":  ["Paid","Pending"],
    })
    dummy_e = pd.DataFrame({"event_id": ["E1"]})
    run_quality_checks({
        "participants":  dummy_p,
        "registrations": dummy_r,
        "events":        dummy_e,
    })
