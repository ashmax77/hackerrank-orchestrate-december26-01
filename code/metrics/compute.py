"""Deterministic primary / secondary metric computation."""

from __future__ import annotations

from typing import Any


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def metric_status_for_report(
    *,
    as_of: str,
    reported_on: str | None,
    settles_on: str | None,
    value_ready: bool,
) -> str:
    """Classify a report relative to the decision cutoff."""
    if reported_on and reported_on > as_of:
        return "unavailable"
    if settles_on and settles_on > as_of:
        return "pending"
    if not value_ready:
        return "pending" if (reported_on and reported_on <= as_of) else "unavailable"
    return "confirmed"


def compare_limit(value: float | None, operator: str, limit: float | None) -> bool | None:
    if value is None or limit is None:
        return None
    op = (operator or "<=").strip()
    if op == "<=":
        return value <= limit
    if op == "<":
        return value < limit
    if op == ">=":
        return value >= limit
    if op == ">":
        return value > limit
    if op == "==":
        return value == limit
    return None


def compute_primary(
    *,
    objective: str,
    spend_usd: float | None,
    qualifying_outcomes: float | None,
    outcome_value_usd: float | None = None,
    incentive_cost_usd: float | None = None,
    status: str = "confirmed",
) -> dict[str, Any]:
    objective = (objective or "cost_per_outcome").strip()
    spend = _as_float(spend_usd)
    outcomes = _as_float(qualifying_outcomes)

    if objective == "cost_per_outcome":
        if status != "confirmed" or spend is None or outcomes is None or outcomes == 0:
            return {
                "name": "cost_per_outcome",
                "value": None if outcomes == 0 and status == "confirmed" else None,
                "unit": "USD",
                "status": "unavailable" if status == "confirmed" and (outcomes == 0 or outcomes is None) else status,
            }
        return {
            "name": "cost_per_outcome",
            "value": round(spend / outcomes, 4) if outcomes else None,
            "unit": "USD",
            "status": status,
        }

    if objective == "max_confirmed_outcomes":
        return {
            "name": "max_confirmed_outcomes",
            "value": outcomes,
            "unit": "count",
            "status": status,
        }

    if objective == "net_value":
        value_each = _as_float(outcome_value_usd) or 0.0
        incentive = _as_float(incentive_cost_usd) or 0.0
        if status != "confirmed" or outcomes is None or spend is None:
            return {
                "name": "net_value",
                "value": None,
                "unit": "USD",
                "status": status,
            }
        net = outcomes * (value_each - incentive) - spend
        return {
            "name": "net_value",
            "value": round(net, 4),
            "unit": "USD",
            "status": status,
        }

    return {
        "name": objective,
        "value": outcomes,
        "unit": "count",
        "status": status,
    }


def compute_secondary(
    *,
    metric_name: str,
    numerator: float | None,
    denominator: float | None,
    operator: str,
    limit_pct: float | None,
    as_of: str,
    reported_on: str | None,
    settles_on: str | None,
) -> dict[str, Any]:
    num = _as_float(numerator)
    den = _as_float(denominator)
    value_ready = num is not None and den is not None and den > 0
    status = metric_status_for_report(
        as_of=as_of,
        reported_on=reported_on,
        settles_on=settles_on,
        value_ready=value_ready,
    )
    value = None
    if status == "confirmed" and value_ready and den:
        value = round(100.0 * (num / den), 4)
    meets = compare_limit(value, operator, _as_float(limit_pct)) if status == "confirmed" else None
    return {
        "name": metric_name,
        "value": value,
        "unit": "percent",
        "status": status,
        "operator": operator or "<=",
        "limit": _as_float(limit_pct),
        "meets_limit": meets,
        "numerator": num,
        "denominator": den,
    }
