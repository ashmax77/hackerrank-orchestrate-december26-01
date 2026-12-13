"""Unit tests for as_of filtering and case_01 metric numbers."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

CODE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_ROOT))

from metrics.compute import compute_primary, compute_secondary
from tools.evidence import compute_decision_metrics, query_secondary


def test_case01_boston_costs_and_uninstalls():
    metrics = compute_decision_metrics(
        case_id="case_01",
        as_of="2026-06-05",
        objective="cost_per_outcome",
        success_event="first_fulfilled_attributed_app_order",
        secondary_metric="seven_day_uninstall_rate",
        secondary_operator="<=",
        secondary_limit_pct=10,
    )["decision_metrics"]
    by_key = {(m["ad_variant_id"], m["scope"]["scope_id"]): m for m in metrics}

    video_bos = by_key[("ad_13", "scope_110")]
    assert video_bos["primary"]["value"] == pytest.approx(6.0)
    assert video_bos["secondary"]["value"] == pytest.approx(12.0)
    assert video_bos["secondary"]["meets_limit"] is False
    assert video_bos["secondary"]["status"] == "confirmed"

    text_bos = by_key[("ad_12", "scope_110")]
    assert text_bos["primary"]["value"] == pytest.approx(9.0)
    assert text_bos["secondary"]["value"] == pytest.approx(4.0)
    assert text_bos["secondary"]["meets_limit"] is True

    video_sea = by_key[("ad_13", "scope_29")]
    assert video_sea["primary"]["value"] == pytest.approx(6.0)
    assert video_sea["secondary"]["value"] == pytest.approx(100.0 / 30.0, rel=1e-3)
    assert video_sea["secondary"]["meets_limit"] is True

    text_sea = by_key[("ad_12", "scope_29")]
    assert text_sea["secondary"]["status"] == "pending"
    assert text_sea["secondary"]["meets_limit"] is None


def test_pending_secondary_not_replaced_by_future_report():
    rows = query_secondary("case_01", "2026-06-05", metric="seven_day_uninstall_rate")[
        "secondary_reports"
    ]
    delivery_04 = [r for r in rows if r["delivery_id"] == "delivery_04"]
    assert delivery_04
    assert all(r.get("reported_on", "") <= "2026-06-05" for r in delivery_04)
    assert not any(r.get("report_id") == "secondary-report_05" for r in delivery_04)


def test_compute_primary_helpers():
    assert compute_primary(
        objective="cost_per_outcome", spend_usd=72, qualifying_outcomes=12
    )["value"] == pytest.approx(6.0)
    sec = compute_secondary(
        metric_name="seven_day_uninstall_rate",
        numerator=3,
        denominator=25,
        operator="<=",
        limit_pct=10,
        as_of="2026-06-05",
        reported_on="2026-06-03",
        settles_on=None,
    )
    assert sec["meets_limit"] is False
