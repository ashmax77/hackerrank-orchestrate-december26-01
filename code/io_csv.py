"""Read marketing requests and write output.csv."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Iterable

OUTPUT_FIELDS = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]


def load_requests(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_output(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            out = {k: row.get(k, "") for k in OUTPUT_FIELDS}
            # Compact numeric unallocated
            u = out.get("unallocated_budget_usd")
            if u != "" and u is not None:
                try:
                    out["unallocated_budget_usd"] = f"{float(u):g}"
                except (TypeError, ValueError):
                    pass
            writer.writerow(out)
