#!/usr/bin/env python3
"""Run the hybrid Gemini campaign agent over marketing requests."""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

# Allow `python code/main.py` from repo root
CODE_ROOT = Path(__file__).resolve().parent
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from agent.loop import run_case
from agent.schema import CampaignPlan
from allocator.guardrails import empty_plan
from config import get_settings
from io_csv import load_requests, write_output
from paths import (
    DEFAULT_OUTPUT_CSV,
    FULL_REQUESTS,
    SAMPLE_REQUESTS,
    TRACES_ROOT,
    ensure_runtime_dirs,
)


def _save_trace(case_id: str, plan: CampaignPlan, ctx_usage: dict, trace: list) -> None:
    path = TRACES_ROOT / f"{case_id}.json"
    path.write_text(
        json.dumps(
            {
                "case_id": case_id,
                "usage": ctx_usage,
                "tool_trace": trace,
                "plan": plan.model_dump(),
            },
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )


def _process_one(request: dict[str, str], settings) -> tuple[dict, dict]:
    try:
        plan, ctx = run_case(request, settings)
        _save_trace(request["case_id"], plan, ctx.usage, ctx.trace)
        return plan.to_output_row(), dict(ctx.usage)
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        plan = empty_plan(
            request["case_id"],
            float(request["budget_usd"]),
            f"Agent error: {exc}",
        )
        _save_trace(request["case_id"], plan, {}, [{"error": str(exc)}])
        return plan.to_output_row(), {
            "prompt_tokens": 0,
            "candidates_tokens": 0,
            "total_tokens": 0,
            "model_calls": 0,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Hybrid Gemini campaign agent")
    parser.add_argument(
        "--sample",
        action="store_true",
        help="Run the 37 sample_marketing_requests.csv cases",
    )
    parser.add_argument(
        "--case",
        action="append",
        default=[],
        help="Run only these case_id values (repeatable)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_CSV,
        help="Output CSV path (default: repo-root output.csv)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Optional max number of cases after filtering",
    )
    args = parser.parse_args(argv)

    ensure_runtime_dirs()
    settings = get_settings()
    requests_path = SAMPLE_REQUESTS if args.sample else FULL_REQUESTS
    requests = load_requests(requests_path)
    if args.case:
        wanted = set(args.case)
        requests = [r for r in requests if r["case_id"] in wanted]
    if args.limit and args.limit > 0:
        requests = requests[: args.limit]

    print(f"Running {len(requests)} cases with model={settings.gemini_model}")
    rows: dict[str, dict] = {}
    usage_totals = {
        "prompt_tokens": 0,
        "candidates_tokens": 0,
        "total_tokens": 0,
        "model_calls": 0,
        "cases": 0,
    }

    with ThreadPoolExecutor(max_workers=max(1, settings.concurrency)) as pool:
        futures = {
            pool.submit(_process_one, req, settings): req["case_id"] for req in requests
        }
        for fut in as_completed(futures):
            case_id = futures[fut]
            row, usage = fut.result()
            rows[case_id] = row
            usage_totals["cases"] += 1
            for k in ("prompt_tokens", "candidates_tokens", "total_tokens", "model_calls"):
                usage_totals[k] += int(usage.get(k, 0))
            print(f"  done {case_id}")

    ordered = [rows[r["case_id"]] for r in requests if r["case_id"] in rows]
    write_output(args.output, ordered)

    usage_path = CODE_ROOT / "evaluation" / "usage_report.md"
    usage_path.parent.mkdir(parents=True, exist_ok=True)
    n = max(1, usage_totals["cases"])
    # Gemini 2.5 Pro AI Studio approximate list prices (USD / 1M tokens); update if needed
    in_rate = 1.25
    out_rate = 10.0
    cost = (
        usage_totals["prompt_tokens"] / 1_000_000 * in_rate
        + usage_totals["candidates_tokens"] / 1_000_000 * out_rate
    )
    usage_path.write_text(
        "\n".join(
            [
                "# Token usage and cost report",
                "",
                f"- Model provider: Google AI Studio (Gemini Developer API)",
                f"- Model: `{settings.gemini_model}`",
                f"- Cases in this run: {usage_totals['cases']}",
                f"- Model calls: {usage_totals['model_calls']}",
                f"- Input tokens: {usage_totals['prompt_tokens']}",
                f"- Output tokens: {usage_totals['candidates_tokens']}",
                f"- Total tokens: {usage_totals['total_tokens']}",
                f"- Average tokens per request: {usage_totals['total_tokens'] / n:.1f}",
                f"- Estimated total cost (USD): {cost:.4f}",
                f"- Estimated cost per request (USD): {cost / n:.6f}",
                "",
                "Pricing assumption for estimates: $1.25 / 1M input tokens and "
                "$10.00 / 1M output tokens. Recalculate if your AI Studio tier differs.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    print(f"Wrote {args.output} ({len(ordered)} rows)")
    print(f"Wrote {usage_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
