"""Resolve repository and dataset paths relative to this package."""

from __future__ import annotations

from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = CODE_ROOT.parent
DATASET_ROOT = REPO_ROOT / "dataset"
MEDIA_ROOT = DATASET_ROOT / "media"
BRIEFS_ROOT = DATASET_ROOT / "campaign_briefs"
TRACES_ROOT = CODE_ROOT / "traces"
CACHE_ROOT = CODE_ROOT / ".cache"
DEFAULT_OUTPUT_CSV = REPO_ROOT / "output.csv"
SAMPLE_REQUESTS = DATASET_ROOT / "sample_marketing_requests.csv"
FULL_REQUESTS = DATASET_ROOT / "marketing_requests.csv"
SAMPLE_OUTPUT = DATASET_ROOT / "sample_output.csv"


def ensure_runtime_dirs() -> None:
    TRACES_ROOT.mkdir(parents=True, exist_ok=True)
    CACHE_ROOT.mkdir(parents=True, exist_ok=True)
