"""Loads science defaults from disk once. The only place that reads the YAML file."""

from functools import lru_cache
from pathlib import Path

import yaml

from app.domain.science_config import ScienceDefaults, parse_science_defaults

DEFAULTS_PATH = Path(__file__).parent / "domain" / "science_defaults.yaml"


@lru_cache
def get_science_defaults() -> ScienceDefaults:
    with DEFAULTS_PATH.open(encoding="utf-8") as fh:
        return parse_science_defaults(yaml.safe_load(fh))
