#!/usr/bin/env python3
"""Evaluate agent output.csv rows against deterministic checks."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from evaluation.checks import evaluate_case
from io_csv import load_requests
from paths import DEFAULT_OUTPUT_CSV, FULL_REQUESTS, SAMPLE_REQUESTS, TRACES_ROOT


def _load_output(path: Path) -> dict[str, dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return {row["case_id"]: row for row in csv.DictReader(f)}


def _trace_summary(case_id: str) -> str:
    path = TRACES_ROOT / f"{case_id}.json"
    if not path.exists():
        return "No agent trace on disk."
    data = json.loads(path.read_text(encoding="utf-8"))
    tools = [t.get("tool") for t in data.get("tool_trace", [])]
    usage = data.get("usage") or {}
    return (
        f"Tools called: {', '.join(tools) if tools else '(none)'}. "
        f"Tokens={usage.get('total_tokens', 0)}, model_calls={usage.get('model_calls', 0)}."
    )


def write_evaluation_md(path: Path, verdicts: list) -> None:
    lines = [
        "# Evaluation report",
        "",
        f"Cases evaluated: {len(verdicts)}",
        f"Passed: {sum(1 for v in verdicts if v.passed)}",
        f"Failed: {sum(1 for v in verdicts if not v.passed)}",
        "",
    ]
    for v in verdicts:
        status = "PASS" if v.passed else "FAIL"
        lines.append(f"## {v.case_id} · {status}")
        lines.append("")
        lines.append(f"- Evidence retrieval: {_trace_summary(v.case_id)}")
        if v.reasons:
            lines.append("- Failures:")
            for r in v.reasons:
                lines.append(f"  - {r}")
        lines.append("- Checks:")
        for step in v.steps:
            lines.append(f"  - {step}")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate campaign agent output")
    parser.add_argument("--sample", action="store_true")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_CSV)
    parser.add_argument(
        "--report",
        type=Path,
        default=CODE_ROOT / "evaluation" / "evaluation.md",
    )
    args = parser.parse_args(argv)

    requests_path = SAMPLE_REQUESTS if args.sample else FULL_REQUESTS
    requests = load_requests(requests_path)
    rows = _load_output(args.output)

    verdicts = []
    missing = []
    for req in requests:
        row = rows.get(req["case_id"])
        if not row:
            missing.append(req["case_id"])
            continue
        verdicts.append(evaluate_case(req, row))

    write_evaluation_md(args.report, verdicts)
    print(f"Wrote {args.report}")
    print(
        f"Passed {sum(1 for v in verdicts if v.passed)} / {len(verdicts)}; "
        f"missing rows: {len(missing)}"
    )
    if missing:
        print("Missing case_ids:", ", ".join(missing[:20]), ("…" if len(missing) > 20 else ""))
    return 0 if all(v.passed for v in verdicts) and not missing else 1


if __name__ == "__main__":
    raise SystemExit(main())
