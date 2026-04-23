"""
scripts/cloud/aws_upload.py
----------------------------
Utility to upload processed data to AWS S3 and
show how to run the pipeline on EC2.

Usage:
    python scripts/cloud/aws_upload.py --upload-processed
    python scripts/cloud/aws_upload.py --upload-all
"""

import argparse
import os
from pathlib import Path
from datetime import datetime

import boto3
from botocore.exceptions import ClientError, NoCredentialsError

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from config.logger import get_logger
from config.settings import cfg

logger = get_logger(__name__)

AWS_CFG   = cfg.get("aws", {})
BUCKET    = AWS_CFG.get("s3_bucket", "")
PREFIX    = AWS_CFG.get("s3_prefix", "marathon-portal")
REGION    = AWS_CFG.get("region",    "ap-south-1")


# ─────────────────────────────────────────────────────────────
# S3 helpers
# ─────────────────────────────────────────────────────────────

def get_s3_client():
    return boto3.client(
        "s3",
        region_name          = REGION,
        aws_access_key_id    = os.environ.get("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key= os.environ.get("AWS_SECRET_ACCESS_KEY"),
    )


def upload_file(s3, local_path: Path, s3_key: str) -> bool:
    try:
        s3.upload_file(str(local_path), BUCKET, s3_key)
        logger.info("  ✔  Uploaded: s3://%s/%s", BUCKET, s3_key)
        return True
    except ClientError as exc:
        logger.error("  ✖  Failed: %s → %s", local_path, exc)
        return False


def upload_directory(local_dir: Path, s3_prefix: str) -> int:
    s3     = get_s3_client()
    count  = 0
    today  = datetime.utcnow().strftime("%Y/%m/%d")
    for file in local_dir.rglob("*"):
        if file.is_file():
            rel      = file.relative_to(local_dir)
            s3_key   = f"{s3_prefix}/{today}/{rel}"
            if upload_file(s3, file, s3_key):
                count += 1
    return count


def run_upload(target: str = "processed"):
    """
    Args:
        target: 'processed' | 'raw' | 'all'
    """
    if not BUCKET:
        logger.error("S3_BUCKET is not configured in .env / config.yaml")
        return

    logger.info("Starting S3 upload: bucket=%s, target=%s", BUCKET, target)

    proj_root = Path(__file__).resolve().parents[2]

    if target in ("processed", "all"):
        n = upload_directory(proj_root / "data" / "processed", f"{PREFIX}/processed")
        logger.info("Processed files uploaded: %d", n)

    if target in ("raw", "all"):
        n = upload_directory(proj_root / "data" / "raw", f"{PREFIX}/raw")
        logger.info("Raw files uploaded: %d", n)

    logger.info("S3 upload complete.")


# ─────────────────────────────────────────────────────────────
# EC2 deployment instructions (printed to stdout)
# ─────────────────────────────────────────────────────────────

EC2_COMMANDS = """
╔══════════════════════════════════════════════════════════════╗
║  MARATHON PORTAL – EC2 DEPLOYMENT GUIDE                     ║
╚══════════════════════════════════════════════════════════════╝

1. Launch EC2 instance (Ubuntu 22.04, t3.medium or larger)
   ─────────────────────────────────────────────────────────
   aws ec2 run-instances \\
       --image-id ami-0c55b159cbfafe1f0 \\
       --instance-type t3.medium \\
       --key-name your-keypair \\
       --security-group-ids sg-xxxx \\
       --subnet-id subnet-xxxx \\
       --iam-instance-profile Name=MarathonEC2Role \\
       --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=marathon-pipeline}]'

2. SSH into the instance
   ─────────────────────────────────────────────────────────
   ssh -i your-keypair.pem ubuntu@<EC2-PUBLIC-IP>

3. Install dependencies
   ─────────────────────────────────────────────────────────
   sudo apt update && sudo apt install -y python3-pip postgresql-client git
   git clone https://github.com/yourorg/marathon-portal.git
   cd marathon-portal
   pip3 install -r requirements.txt

4. Configure environment
   ─────────────────────────────────────────────────────────
   cp .env.example .env
   nano .env           # fill in DB credentials, AWS keys

5. Generate sample data
   ─────────────────────────────────────────────────────────
   python scripts/generate_data.py

6. Apply DB schema
   ─────────────────────────────────────────────────────────
   psql -h $DB_HOST -U $DB_USER -d $DB_NAME -f database/schema.sql

7. Run the ETL pipeline
   ─────────────────────────────────────────────────────────
   python scripts/pipeline/pipeline.py

8. (Optional) Upload results to S3
   ─────────────────────────────────────────────────────────
   python scripts/cloud/aws_upload.py --upload-processed

9. Launch Streamlit dashboard
   ─────────────────────────────────────────────────────────
   streamlit run dashboard/app.py --server.port 8501 &

   # Open security group port 8501 and visit:
   # http://<EC2-PUBLIC-IP>:8501

10. (Optional) Set up cron for daily runs
    ─────────────────────────────────────────────────────────
    crontab -e
    # Add:
    0 2 * * * cd /home/ubuntu/marathon-portal && python scripts/pipeline/pipeline.py >> logs/cron.log 2>&1
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Marathon Portal – AWS Utilities")
    group  = parser.add_mutually_exclusive_group()
    group.add_argument("--upload-processed", action="store_true")
    group.add_argument("--upload-raw",       action="store_true")
    group.add_argument("--upload-all",       action="store_true")
    group.add_argument("--ec2-guide",        action="store_true")
    args = parser.parse_args()

    if args.upload_processed:
        run_upload("processed")
    elif args.upload_raw:
        run_upload("raw")
    elif args.upload_all:
        run_upload("all")
    elif args.ec2_guide:
        print(EC2_COMMANDS)
    else:
        parser.print_help()
