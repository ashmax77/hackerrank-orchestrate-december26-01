"""SQLite helpers for dataset databases."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator, Sequence

from paths import DATASET_ROOT

DB_FILES = {
    "ads": "ads.sqlite",
    "delivery_report": "delivery_report.sqlite",
    "outcome_reports": "outcome_reports.sqlite",
    "secondary_reports": "secondary_reports.sqlite",
    "ab_tests": "ab_tests.sqlite",
    "case_scopes": "case_scopes.sqlite",
    "ad_limits": "ad_limits.sqlite",
    "video_segment_metrics": "video_segment_metrics.sqlite",
}


def db_path(name: str) -> str:
    if name not in DB_FILES:
        raise KeyError(f"Unknown database: {name}")
    return str(DATASET_ROOT / DB_FILES[name])


@contextmanager
def connect(name: str) -> Iterator[sqlite3.Connection]:
    con = sqlite3.connect(db_path(name))
    con.row_factory = sqlite3.Row
    try:
        yield con
    finally:
        con.close()


def rows_to_dicts(rows: Sequence[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def placeholders(n: int) -> str:
    return ",".join("?" * n)
