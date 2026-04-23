"""
config/settings.py
------------------
Loads config.yaml and resolves ${ENV_VAR} placeholders from the environment.
Usage:
    from config.settings import cfg
    db_host = cfg["database"]["host"]
"""

import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv

load_dotenv()                        # reads .env into os.environ

_CONFIG_PATH = Path(__file__).parent / "config.yaml"
_ENV_PATTERN = re.compile(r"\$\{([^}]+)\}")


def _resolve(value):
    """Recursively substitute ${VAR} with environment variable values."""
    if isinstance(value, str):
        def replacer(m):
            var = m.group(1)
            resolved = os.environ.get(var, "")
            if not resolved:
                # not a hard error – some vars are optional (e.g. AWS)
                pass
            return resolved
        return _ENV_PATTERN.sub(replacer, value)
    if isinstance(value, dict):
        return {k: _resolve(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve(i) for i in value]
    return value


def load_config(path: str | Path = _CONFIG_PATH) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    return _resolve(raw)


cfg: dict = load_config()
