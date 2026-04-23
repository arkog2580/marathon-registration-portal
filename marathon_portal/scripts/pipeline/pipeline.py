"""
scripts/pipeline/pipeline.py
-----------------------------
Main ETL pipeline entry-point for the Marathon Registration Portal.
Orchestrates: Ingest → Transform → Quality-Check → Load

Usage:
    python scripts/pipeline/pipeline.py [--dry-run]
"""

import argparse
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from config.logger import get_logger
from scripts.ingestion.ingest         import run_ingestion
from scripts.transformation.transform import run_transformation
from scripts.pipeline.quality_checks  import run_quality_checks, DataQualityError
from scripts.loading.load             import run_loading

logger = get_logger(__name__, "logs/pipeline.log")


# ─────────────────────────────────────────────────────────────
# Pipeline stages
# ─────────────────────────────────────────────────────────────

def _stage(name: str, func, *args, **kwargs):
    """
    Run a pipeline stage with timing, error handling and logging.
    Returns the stage output or raises on failure.
    """
    logger.info("▶  Stage: %-20s  starting…", name)
    t0 = time.perf_counter()
    try:
        result = func(*args, **kwargs)
        elapsed = time.perf_counter() - t0
        logger.info("✔  Stage: %-20s  done in %.2fs", name, elapsed)
        return result
    except Exception as exc:
        elapsed = time.perf_counter() - t0
        logger.error("✖  Stage: %-20s  FAILED after %.2fs → %s", name, elapsed, exc)
        raise


# ─────────────────────────────────────────────────────────────
# Main pipeline
# ─────────────────────────────────────────────────────────────

def run_pipeline(dry_run: bool = False) -> dict:
    """
    Execute the full ETL pipeline.

    Args:
        dry_run: If True, skip the loading phase (useful for testing).

    Returns:
        Metadata dict with run statistics.
    """
    run_id    = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    started   = datetime.utcnow()

    banner = "═" * 60
    logger.info(banner)
    logger.info("  MARATHON REGISTRATION PORTAL — ETL PIPELINE")
    logger.info("  Run ID  : %s", run_id)
    logger.info("  Mode    : %s", "DRY RUN" if dry_run else "PRODUCTION")
    logger.info("  Started : %s UTC", started.isoformat())
    logger.info(banner)

    metadata = {"run_id": run_id, "status": "RUNNING", "stages": {}}

    try:
        # ── 1. Ingestion ──────────────────────────────────────────
        raw_frames = _stage("ingestion", run_ingestion)
        metadata["stages"]["ingestion"] = {
            "tables": list(raw_frames.keys()),
            "rows":   {k: len(v) for k, v in raw_frames.items()},
        }

        # ── 2. Transformation ─────────────────────────────────────
        clean_frames = _stage("transformation", run_transformation, raw_frames)
        metadata["stages"]["transformation"] = {
            "tables": list(clean_frames.keys()),
            "rows":   {k: len(v) for k, v in clean_frames.items()},
        }

        # ── 3. Data Quality Checks ────────────────────────────────
        dq_results = _stage("quality_checks", run_quality_checks, clean_frames)
        metadata["stages"]["quality_checks"] = {
            "total":    len(dq_results),
            "passed":   sum(1 for r in dq_results if r.passed),
            "failed":   sum(1 for r in dq_results if not r.passed),
        }

        # ── 4. Loading ────────────────────────────────────────────
        if dry_run:
            logger.info("⏭  DRY RUN: loading phase skipped")
            metadata["stages"]["loading"] = {"skipped": True}
        else:
            _stage("loading", run_loading, clean_frames)
            metadata["stages"]["loading"] = {"status": "complete"}

        metadata["status"] = "SUCCESS"

    except DataQualityError as exc:
        metadata["status"]  = "FAILED_DQ"
        metadata["error"]   = str(exc)
        logger.critical("Pipeline halted: data quality violation — %s", exc)
        raise

    except Exception as exc:
        metadata["status"] = "FAILED"
        metadata["error"]  = str(exc)
        logger.critical("Pipeline halted: unexpected error\n%s", traceback.format_exc())
        raise

    finally:
        elapsed = (datetime.utcnow() - started).total_seconds()
        metadata["duration_s"] = round(elapsed, 2)
        logger.info(banner)
        logger.info("  PIPELINE %s  |  Run ID: %s  |  %.2fs",
                    metadata["status"], run_id, elapsed)
        logger.info(banner)

    return metadata


# ─────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Marathon Registration Portal — ETL Pipeline"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run ingestion + transformation + DQ checks but skip DB loading.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    try:
        meta = run_pipeline(dry_run=args.dry_run)
        print(f"\n✅ Pipeline completed: {meta['status']} in {meta['duration_s']}s")
        sys.exit(0)
    except Exception:
        print("\n❌ Pipeline failed. Check logs/pipeline.log for details.")
        sys.exit(1)
