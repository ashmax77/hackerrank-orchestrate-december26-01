"""Evidence retrieval tools backed by dataset SQLite files and briefs."""

from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from metrics.compute import compute_primary, compute_secondary
from paths import BRIEFS_ROOT, DATASET_ROOT, FULL_REQUESTS, SAMPLE_REQUESTS
from tools.db import connect, placeholders, rows_to_dicts


def _load_requests_index() -> dict[str, dict[str, str]]:
    index: dict[str, dict[str, str]] = {}
    for path in (SAMPLE_REQUESTS, FULL_REQUESTS):
        if not path.exists():
            continue
        with path.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                index[row["case_id"]] = row
    return index


@lru_cache(maxsize=1)
def requests_by_id() -> dict[str, dict[str, str]]:
    return _load_requests_index()


@lru_cache(maxsize=1)
def briefs_by_campaign() -> dict[str, dict[str, str]]:
    mapping: dict[str, dict[str, str]] = {}
    for path in BRIEFS_ROOT.glob("*.md"):
        text = path.read_text(encoding="utf-8")
        m = re.search(r"`(campaign_\d+)`", text)
        if not m:
            continue
        campaign_id = m.group(1)
        mapping[campaign_id] = {
            "campaign_id": campaign_id,
            "brief_path": str(path.relative_to(DATASET_ROOT.parent)),
            "brand_file": path.name,
            "text": text,
        }
    return mapping


def get_request_brief(case_id: str) -> dict[str, Any]:
    """Return the marketing request row plus the shared campaign brief."""
    req = requests_by_id().get(case_id)
    if not req:
        return {"error": f"Unknown case_id: {case_id}"}
    brief = briefs_by_campaign().get(req["campaign_id"], {})
    return {
        "request": req,
        "brief": {
            "campaign_id": brief.get("campaign_id"),
            "brand_file": brief.get("brand_file"),
            "text": brief.get("text"),
        },
    }


def list_case_scopes(case_id: str) -> dict[str, Any]:
    """List markets/audiences/placements and eligibility for a case."""
    with connect("case_scopes") as con:
        rows = con.execute(
            "SELECT * FROM case_scopes WHERE case_id = ? ORDER BY scope_id",
            (case_id,),
        ).fetchall()
    return {"case_id": case_id, "scopes": rows_to_dicts(rows)}


def list_campaign_ads(campaign_id: str, include_peers: bool = True) -> dict[str, Any]:
    """List campaign (and optionally peer) ads with copy, CTA, and media paths."""
    with connect("ads") as con:
        if include_peers:
            rows = con.execute(
                "SELECT * FROM ads WHERE campaign_id = ? ORDER BY ad_id",
                (campaign_id,),
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT * FROM ads WHERE campaign_id = ? AND ad_source = 'campaign' ORDER BY ad_id",
                (campaign_id,),
            ).fetchall()
    return {"campaign_id": campaign_id, "ads": rows_to_dicts(rows)}


def query_deliveries(case_id: str, ad_id: str | None = None) -> dict[str, Any]:
    """Deliveries for scopes belonging to the case, optionally filtered by ad."""
    with connect("case_scopes") as con:
        scopes = rows_to_dicts(
            con.execute(
                "SELECT scope_id FROM case_scopes WHERE case_id = ?",
                (case_id,),
            ).fetchall()
        )
    scope_ids = [s["scope_id"] for s in scopes]
    if not scope_ids:
        return {"case_id": case_id, "deliveries": []}
    sql = (
        f"SELECT * FROM delivery_report WHERE scope_id IN ({placeholders(len(scope_ids))})"
    )
    params: list[Any] = list(scope_ids)
    if ad_id:
        sql += " AND ad_id = ?"
        params.append(ad_id)
    sql += " ORDER BY delivery_date, delivery_id"
    with connect("delivery_report") as con:
        rows = rows_to_dicts(con.execute(sql, params).fetchall())
    return {"case_id": case_id, "deliveries": rows}


def query_outcomes(
    case_id: str,
    as_of: str,
    success_event: str | None = None,
    delivery_id: str | None = None,
) -> dict[str, Any]:
    """Outcome/funnel reports for case deliveries available by as_of."""
    deliveries = query_deliveries(case_id)["deliveries"]
    delivery_ids = [d["delivery_id"] for d in deliveries]
    if delivery_id:
        delivery_ids = [d for d in delivery_ids if d == delivery_id]
    if not delivery_ids:
        return {"case_id": case_id, "outcomes": []}
    sql = (
        f"SELECT * FROM outcome_reports WHERE delivery_id IN ({placeholders(len(delivery_ids))}) "
        "AND (reported_on IS NULL OR reported_on <= ?) "
    )
    params: list[Any] = [*delivery_ids, as_of]
    if success_event:
        sql += "AND (event = ? OR stage = 'funnel') "
        params.append(success_event)
    sql += "ORDER BY report_id"
    with connect("outcome_reports") as con:
        rows = rows_to_dicts(con.execute(sql, params).fetchall())
    return {"case_id": case_id, "as_of": as_of, "outcomes": rows}


def query_secondary(
    case_id: str,
    as_of: str,
    metric: str | None = None,
    delivery_id: str | None = None,
) -> dict[str, Any]:
    """Secondary metric reports for case deliveries with cutoff filtering.

    Includes reports with reported_on <= as_of even when settles_on is later
    (those are pending). Excludes reports first published after as_of.
    """
    deliveries = query_deliveries(case_id)["deliveries"]
    delivery_ids = [d["delivery_id"] for d in deliveries]
    if delivery_id:
        delivery_ids = [d for d in delivery_ids if d == delivery_id]
    if not delivery_ids:
        return {"case_id": case_id, "secondary_reports": []}
    sql = (
        f"SELECT * FROM secondary_reports WHERE delivery_id IN ({placeholders(len(delivery_ids))}) "
        "AND (reported_on IS NULL OR reported_on <= ?) "
    )
    params: list[Any] = [*delivery_ids, as_of]
    if metric:
        sql += "AND metric = ? "
        params.append(metric)
    sql += "ORDER BY report_id"
    with connect("secondary_reports") as con:
        rows = rows_to_dicts(con.execute(sql, params).fetchall())
    # Prefer settled report when multiple exist for same delivery+metric
    return {"case_id": case_id, "as_of": as_of, "secondary_reports": rows}


def query_ad_limits(case_id: str, as_of: str) -> dict[str, Any]:
    """Ad-specific spend/fulfillment limits effective by as_of for case scopes."""
    with connect("case_scopes") as con:
        scope_ids = [
            r["scope_id"]
            for r in con.execute(
                "SELECT scope_id FROM case_scopes WHERE case_id = ?",
                (case_id,),
            ).fetchall()
        ]
    if not scope_ids:
        return {"case_id": case_id, "ad_limits": []}
    sql = (
        f"SELECT * FROM ad_limits WHERE scope_id IN ({placeholders(len(scope_ids))}) "
        "AND (effective_on IS NULL OR effective_on <= ?) "
        "AND (reported_on IS NULL OR reported_on <= ?) "
        "ORDER BY limit_id"
    )
    with connect("ad_limits") as con:
        rows = rows_to_dicts(con.execute(sql, [*scope_ids, as_of, as_of]).fetchall())
    return {"case_id": case_id, "as_of": as_of, "ad_limits": rows}


def query_ab_tests(case_id: str, as_of: str) -> dict[str, Any]:
    """Completed A/B assignments whose reported_on is on or before as_of."""
    deliveries = query_deliveries(case_id)["deliveries"]
    delivery_ids = [d["delivery_id"] for d in deliveries]
    if not delivery_ids:
        return {"case_id": case_id, "ab_tests": []}
    sql = (
        f"SELECT * FROM ab_tests WHERE delivery_id IN ({placeholders(len(delivery_ids))}) "
        "AND (reported_on IS NULL OR reported_on <= ?) ORDER BY comparison_id, arm_id"
    )
    with connect("ab_tests") as con:
        rows = rows_to_dicts(con.execute(sql, [*delivery_ids, as_of]).fetchall())
    return {"case_id": case_id, "as_of": as_of, "ab_tests": rows}


def query_video_segments(case_id: str, as_of: str, delivery_id: str | None = None) -> dict[str, Any]:
    """Video segment engagement for case deliveries available by as_of."""
    deliveries = query_deliveries(case_id)["deliveries"]
    delivery_ids = [d["delivery_id"] for d in deliveries]
    if delivery_id:
        delivery_ids = [d for d in delivery_ids if d == delivery_id]
    if not delivery_ids:
        return {"case_id": case_id, "segments": []}
    sql = (
        f"SELECT * FROM video_segment_metrics WHERE delivery_id IN ({placeholders(len(delivery_ids))}) "
        "AND (reported_on IS NULL OR reported_on <= ?) ORDER BY segment_report_id"
    )
    with connect("video_segment_metrics") as con:
        rows = rows_to_dicts(con.execute(sql, [*delivery_ids, as_of]).fetchall())
    # Attach human-readable timestamps
    for row in rows:
        start = int(row.get("segment_start_ms") or 0)
        end = int(row.get("segment_end_ms") or 0)
        row["timestamp_label"] = (
            f"{start // 1000:02d}:{(start % 1000) // 10:02d}–"
            f"{end // 1000:02d}:{(end % 1000) // 10:02d}"
        )
    return {"case_id": case_id, "as_of": as_of, "segments": rows}


def compute_decision_metrics(
    case_id: str,
    as_of: str,
    objective: str,
    success_event: str,
    secondary_metric: str,
    secondary_operator: str,
    secondary_limit_pct: float | str,
    outcome_value_usd: float | str | None = None,
    incentive_cost_usd: float | str | None = None,
) -> dict[str, Any]:
    """Join deliveries to outcomes/secondary and compute decision metrics per ad×scope."""
    deliveries = query_deliveries(case_id)["deliveries"]
    outcomes = {
        (o["delivery_id"], o["event"]): o
        for o in query_outcomes(case_id, as_of)["outcomes"]
    }
    secondary_rows = query_secondary(case_id, as_of, metric=secondary_metric)["secondary_reports"]
    # Latest usable secondary per delivery (prefer confirmed over pending)
    secondary_by_delivery: dict[str, dict[str, Any]] = {}
    for row in secondary_rows:
        did = row["delivery_id"]
        prev = secondary_by_delivery.get(did)
        if prev is None:
            secondary_by_delivery[did] = row
            continue
        prev_pending = bool(prev.get("settles_on") and prev["settles_on"] > as_of)
        cur_pending = bool(row.get("settles_on") and row["settles_on"] > as_of)
        if prev_pending and not cur_pending:
            secondary_by_delivery[did] = row
        elif prev_pending == cur_pending and (row.get("report_id") or "") > (
            prev.get("report_id") or ""
        ):
            secondary_by_delivery[did] = row

    with connect("case_scopes") as con:
        scopes = {
            r["scope_id"]: dict(r)
            for r in con.execute(
                "SELECT * FROM case_scopes WHERE case_id = ?",
                (case_id,),
            ).fetchall()
        }

    metrics: list[dict[str, Any]] = []
    for d in deliveries:
        did = d["delivery_id"]
        out = outcomes.get((did, success_event))
        qual = out["count"] if out else None
        primary_status = "confirmed" if out else "unavailable"
        primary = compute_primary(
            objective=objective,
            spend_usd=d.get("spend_usd"),
            qualifying_outcomes=qual,
            outcome_value_usd=outcome_value_usd,
            incentive_cost_usd=incentive_cost_usd,
            status=primary_status,
        )
        sec_row = secondary_by_delivery.get(did)
        if sec_row:
            secondary = compute_secondary(
                metric_name=secondary_metric,
                numerator=sec_row.get("numerator"),
                denominator=sec_row.get("denominator"),
                operator=secondary_operator,
                limit_pct=secondary_limit_pct,
                as_of=as_of,
                reported_on=sec_row.get("reported_on"),
                settles_on=sec_row.get("settles_on"),
            )
            secondary_ref = sec_row.get("report_id")
        else:
            secondary = {
                "name": secondary_metric,
                "value": None,
                "unit": "percent",
                "status": "unavailable",
                "operator": secondary_operator or "<=",
                "limit": float(secondary_limit_pct) if secondary_limit_pct not in (None, "") else None,
                "meets_limit": None,
            }
            secondary_ref = None

        scope = scopes.get(d["scope_id"], {})
        metrics.append(
            {
                "ad_variant_id": d["ad_id"],
                "scope": {"scope_id": d["scope_id"]},
                "delivery_id": did,
                "region": scope.get("region"),
                "eligible": scope.get("eligible"),
                "max_spend_usd": scope.get("max_spend_usd"),
                "spend_usd": d.get("spend_usd"),
                "qualifying_outcomes": qual,
                "primary": {k: primary[k] for k in ("name", "value", "unit", "status")},
                "secondary": {
                    k: secondary[k]
                    for k in (
                        "name",
                        "value",
                        "unit",
                        "status",
                        "operator",
                        "limit",
                        "meets_limit",
                    )
                },
                "outcome_report_id": out.get("report_id") if out else None,
                "secondary_report_id": secondary_ref,
            }
        )
    return {"case_id": case_id, "as_of": as_of, "decision_metrics": metrics}
