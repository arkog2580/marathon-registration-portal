"""
config/logger.py
----------------
Centralised logging factory for the Marathon Pipeline.
All modules import `get_logger(__name__)` from here.
"""

import logging
import logging.handlers
import os
from pathlib import Path


def get_logger(name: str, log_file: str = "logs/pipeline.log") -> logging.Logger:
    """
    Return a logger with console + rotating-file handlers.

    Args:
        name:     Logger name (use __name__ in calling module).
        log_file: Path to the log file (created if absent).

    Returns:
        Configured logging.Logger instance.
    """
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(name)
    if logger.handlers:          # avoid duplicate handlers on re-import
        return logger

    logger.setLevel(logging.DEBUG)

    fmt = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # ── Console handler ───────────────────────────────────────────────────
    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)

    # ── Rotating file handler (10 MB × 5 backups) ─────────────────────────
    fh = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)

    logger.addHandler(ch)
    logger.addHandler(fh)
    return logger
