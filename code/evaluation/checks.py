"""Deterministic evaluation checks for one campaign plan row."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from tools.evidence import (
    compute_decision_metrics,
    list_case_scopes,
    query_ad_limits,
)


@dataclass
class CaseVerdict:
    case_id: str
    passed: bool
    reasons: list[str] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)

    def add(self, ok: bool, message: str) -> None:
        self.steps.append(("PASS: " if ok else "FAIL: ") + message)
        if not ok:
            self.passed = False
            self.reasons.append(message)


def _parse_json_cell(raw: str) -> list[dict[str, Any]]:
    if raw is None or raw == "":
        return []
    data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError("JSON cell must be an array")
    return data


def evaluate_case(request: dict[str, str], row: dict[str, str]) -> CaseVerdict:
    case_id = request["case_id"]
    verdict = CaseVerdict(case_id=case_id, passed=True)
    budget = float(request["budget_usd"])
    as_of = request["as_of"]

    try:
        allocations = _parse_json_cell(row.get("allocations_json", "[]"))
        metrics = _parse_json_cell(row.get("decision_metrics_json", "[]"))
        creatives = _parse_json_cell(row.get("creative_recommendations_json", "[]"))
        comparisons = _parse_json_cell(row.get("comparisons_json", "[]"))
        evidence = _parse_json_cell(row.get("evidence_refs_json", "[]"))
    except (json.JSONDecodeError, ValueError) as exc:
        verdict.add(False, f"JSON parse error: {exc}")
        return verdict

    verdict.add(True, "JSON columns parse as object arrays")

    try:
        unallocated = float(row.get("unallocated_budget_usd") or 0)
    except ValueError:
        verdict.add(False, "unallocated_budget_usd is not numeric")
        return verdict

    spent = sum(float(a.get("allocation_usd") or 0) for a in allocations)
    if abs(spent + unallocated - budget) > 0.05:
        verdict.add(
            False,
            f"Budget identity failed: spent {spent} + unallocated {unallocated} != budget {budget}",
        )
    else:
        verdict.add(True, "Budget reconciles (spent + unallocated = budget)")

    scopes = {s["scope_id"]: s for s in list_case_scopes(case_id)["scopes"]}
    limits = {
        (lim["scope_id"], lim["ad_id"]): float(lim["max_spend_usd"])
        for lim in query_ad_limits(case_id, as_of)["ad_limits"]
        if lim.get("max_spend_usd") is not None
    }
    scope_spent: dict[str, float] = {}
    for alloc in allocations:
        scope_id = (alloc.get("scope") or {}).get("scope_id")
        ad_id = alloc.get("ad_variant_id")
        amount = float(alloc.get("allocation_usd") or 0)
        scope = scopes.get(scope_id or "")
        if not scope:
            verdict.add(False, f"Unknown scope in allocation: {scope_id}")
            continue
        if scope.get("eligible") not in (1, True, "1"):
            verdict.add(False, f"Allocated to ineligible scope {scope_id}")
        cap = scope.get("max_spend_usd")
        if cap is None or float(cap) <= 0:
            verdict.add(False, f"Allocated to non-bookable scope {scope_id} (cap={cap})")
        else:
            scope_spent[scope_id] = scope_spent.get(scope_id, 0.0) + amount
            if scope_spent[scope_id] - float(cap) > 0.05:
                verdict.add(False, f"Scope {scope_id} over cap {cap}")
        ad_cap = limits.get((scope_id, ad_id))
        if ad_cap is not None and amount - ad_cap > 0.05:
            verdict.add(False, f"Ad {ad_id} in {scope_id} over ad limit {ad_cap}")

    if allocations and all(
        scopes.get((a.get("scope") or {}).get("scope_id"), {}).get("eligible") in (1, True, "1")
        for a in allocations
    ):
        verdict.add(True, "Allocations target eligible scopes")

    # Recompute metrics and check secondary failures are not funded
    recomputed = compute_decision_metrics(
        case_id=case_id,
        as_of=as_of,
        objective=request["objective"],
        success_event=request["success_event"],
        secondary_metric=request["secondary_metric"],
        secondary_operator=request["secondary_operator"],
        secondary_limit_pct=request["secondary_limit_pct"],
        outcome_value_usd=request.get("outcome_value_usd") or None,
        incentive_cost_usd=request.get("incentive_cost_usd") or None,
    )["decision_metrics"]
    by_key = {
        (m["ad_variant_id"], m["scope"]["scope_id"]): m for m in recomputed
    }
    for alloc in allocations:
        key = (alloc.get("ad_variant_id"), (alloc.get("scope") or {}).get("scope_id"))
        m = by_key.get(key)
        if not m:
            continue
        sec = m.get("secondary") or {}
        if sec.get("status") == "confirmed" and sec.get("meets_limit") is False:
            verdict.add(
                False,
                f"Funded {key} despite secondary fail ({sec.get('value')} vs limit {sec.get('limit')})",
            )
        if sec.get("status") == "pending":
            # Soft warning: allowed only if question does not require today's settled evidence
            q = (request.get("question") or "").lower()
            if "today" in q or "pending" in q or "cutoff" in q:
                verdict.add(
                    False,
                    f"Funded {key} with pending secondary while question emphasizes cutoff/today evidence",
                )

    if metrics:
        verdict.add(True, f"Plan includes {len(metrics)} decision metric rows")
    else:
        verdict.add(False, "decision_metrics_json is empty")

    if evidence:
        verdict.add(True, f"Cited {len(evidence)} evidence refs")
    else:
        verdict.add(False, "evidence_refs_json is empty")

    rationale = (row.get("rationale") or "").strip()
    verdict.add(bool(rationale), "Rationale present" if rationale else "Missing rationale")

    q = (request.get("question") or "").lower()
    if ("comparison" in q or "a/b" in q or "test" in q) and not comparisons:
        verdict.add(False, "Question mentions comparison/test but comparisons_json is empty")
    if ("opening" in q or "timestamp" in q) and not creatives:
        verdict.add(False, "Question asks for creative/timestamp detail but creatives empty")

    return verdict
