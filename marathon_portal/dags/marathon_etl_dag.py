"""
dags/marathon_etl_dag.py
------------------------
Airflow DAG for the Marathon Registration Portal ETL pipeline.
Schedule : Daily at 02:00 UTC
Retries  : 3 (5-minute delay)

DAG Structure:
    start → ingest → transform → quality_check → load → notify_success
                                      ↓
                               notify_failure (on failure)
"""

from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.operators.python import PythonOperator, BranchPythonOperator
from airflow.operators.dummy  import DummyOperator
from airflow.utils.trigger_rule import TriggerRule


# ── Import pipeline modules (adjust sys.path if needed) ──────────────────────
import sys
PROJ_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJ_ROOT))

from scripts.ingestion.ingest         import run_ingestion
from scripts.transformation.transform import run_transformation
from scripts.pipeline.quality_checks  import run_quality_checks, DataQualityError
from scripts.loading.load             import run_loading
from config.logger import get_logger

logger = get_logger("airflow.marathon_etl")


# ─────────────────────────────────────────────────────────────
# Default arguments
# ─────────────────────────────────────────────────────────────
DEFAULT_ARGS = {
    "owner":            "data_engineering",
    "depends_on_past":  False,
    "email":            ["de-alerts@marathon.example.com"],
    "email_on_failure": True,
    "email_on_retry":   False,
    "retries":          3,
    "retry_delay":      timedelta(minutes=5),
    "execution_timeout":timedelta(hours=2),
}


# ─────────────────────────────────────────────────────────────
# Task callables
# ─────────────────────────────────────────────────────────────

def task_ingest(**context):
    """Ingest raw data from CSV + API and push to XCom."""
    frames = run_ingestion()
    # Serialize row counts for XCom (DataFrames are not XCom-serialisable)
    context["ti"].xcom_push(
        key="ingest_summary",
        value={k: len(v) for k, v in frames.items()}
    )
    # Store frames in a tmp path (avoid XCom size limits)
    import pickle, tempfile, os
    tmp = Path(tempfile.mkdtemp()) / "raw_frames.pkl"
    with open(tmp, "wb") as f:
        pickle.dump(frames, f)
    context["ti"].xcom_push(key="raw_frames_path", value=str(tmp))
    logger.info("Ingestion complete. Summary: %s", {k: len(v) for k, v in frames.items()})


def task_transform(**context):
    """Load raw frames from disk, transform, persist cleaned frames."""
    import pickle
    raw_path = context["ti"].xcom_pull(key="raw_frames_path", task_ids="ingest")
    with open(raw_path, "rb") as f:
        raw_frames = pickle.load(f)

    clean_frames = run_transformation(raw_frames)

    import tempfile
    tmp = Path(tempfile.mkdtemp()) / "clean_frames.pkl"
    with open(tmp, "wb") as f:
        pickle.dump(clean_frames, f)
    context["ti"].xcom_push(key="clean_frames_path", value=str(tmp))
    logger.info("Transformation complete. Rows: %s", {k: len(v) for k, v in clean_frames.items()})


def task_quality_check(**context):
    """Run DQ checks on cleaned frames. Raises on critical failure."""
    import pickle
    clean_path = context["ti"].xcom_pull(key="clean_frames_path", task_ids="transform")
    with open(clean_path, "rb") as f:
        clean_frames = pickle.load(f)

    results = run_quality_checks(clean_frames)
    passed  = sum(1 for r in results if r.passed)
    failed  = sum(1 for r in results if not r.passed)
    context["ti"].xcom_push(key="dq_summary", value={"passed": passed, "failed": failed})
    logger.info("DQ checks: %d passed, %d failed", passed, failed)


def task_load(**context):
    """Load cleaned frames into PostgreSQL."""
    import pickle
    clean_path = context["ti"].xcom_pull(key="clean_frames_path", task_ids="transform")
    with open(clean_path, "rb") as f:
        clean_frames = pickle.load(f)
    run_loading(clean_frames)
    logger.info("Loading phase complete.")


def task_notify_success(**context):
    """Send success notification (placeholder — plug in Slack / email)."""
    run_id  = context["run_id"]
    summary = context["ti"].xcom_pull(key="ingest_summary", task_ids="ingest") or {}
    logger.info("🎉 Pipeline SUCCESS | Run: %s | Rows: %s", run_id, summary)
    # ─── Example Slack webhook call ────────────────────────────────────
    # import requests
    # requests.post(SLACK_WEBHOOK, json={"text": f"✅ Marathon ETL succeeded: {run_id}"})


def task_notify_failure(**context):
    """Send failure notification (placeholder)."""
    run_id = context["run_id"]
    logger.error("❌ Pipeline FAILURE | Run: %s", run_id)
    # ─── Example Slack webhook call ────────────────────────────────────
    # import requests
    # requests.post(SLACK_WEBHOOK, json={"text": f"❌ Marathon ETL failed: {run_id}"})


# ─────────────────────────────────────────────────────────────
# DAG definition
# ─────────────────────────────────────────────────────────────

with DAG(
    dag_id          = "marathon_etl_pipeline",
    description     = "Daily ETL pipeline for the Marathon Registration Portal",
    default_args    = DEFAULT_ARGS,
    start_date      = datetime(2024, 1, 1),
    schedule_interval = "0 2 * * *",    # 02:00 UTC every day
    catchup         = False,
    max_active_runs = 1,
    tags            = ["marathon", "etl", "data-engineering"],
    doc_md          = """
## Marathon Registration Portal – ETL DAG

**Schedule**: Daily at 02:00 UTC  
**Owner**: Data Engineering Team

### Stages
| Stage | Description |
|-------|-------------|
| `ingest` | Read CSV + simulate API ingestion |
| `transform` | Clean, validate, normalise data |
| `quality_check` | Run 10+ DQ rules; fail-fast on critical |
| `load` | Upsert into PostgreSQL (OLTP + warehouse) |
| `notify_*` | Success / failure alerting |
""",
) as dag:

    start = DummyOperator(task_id="start")

    ingest = PythonOperator(
        task_id         = "ingest",
        python_callable = task_ingest,
        provide_context = True,
    )

    transform = PythonOperator(
        task_id         = "transform",
        python_callable = task_transform,
        provide_context = True,
    )

    quality_check = PythonOperator(
        task_id         = "quality_check",
        python_callable = task_quality_check,
        provide_context = True,
    )

    load = PythonOperator(
        task_id         = "load",
        python_callable = task_load,
        provide_context = True,
    )

    notify_success = PythonOperator(
        task_id         = "notify_success",
        python_callable = task_notify_success,
        provide_context = True,
        trigger_rule    = TriggerRule.ALL_SUCCESS,
    )

    notify_failure = PythonOperator(
        task_id         = "notify_failure",
        python_callable = task_notify_failure,
        provide_context = True,
        trigger_rule    = TriggerRule.ONE_FAILED,
    )

    end = DummyOperator(
        task_id      = "end",
        trigger_rule = TriggerRule.NONE_FAILED_MIN_ONE_SUCCESS,
    )

    # ── DAG topology ──────────────────────────────────────────
    (
        start
        >> ingest
        >> transform
        >> quality_check
        >> load
        >> notify_success
        >> end
    )

    # Failure path runs in parallel with the main path
    [ingest, transform, quality_check, load] >> notify_failure >> end
