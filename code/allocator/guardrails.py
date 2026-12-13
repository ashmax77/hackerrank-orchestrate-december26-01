"""Deterministic post-LLM allocation validation and repair."""

from __future__ import annotations

from typing import Any

from agent.schema import Allocation, CampaignPlan, EvidenceRef, ScopeRef
from tools.evidence import list_case_scopes, query_ad_limits


def apply_guardrails(plan: CampaignPlan, request: dict[str, str]) -> CampaignPlan:
    case_id = plan.case_id
    as_of = request["as_of"]
    budget = float(request["budget_usd"])

    scopes = {s["scope_id"]: s for s in list_case_scopes(case_id)["scopes"]}
    limits = query_ad_limits(case_id, as_of)["ad_limits"]
    limit_map: dict[tuple[str, str], float] = {}
    for lim in limits:
        key = (lim["scope_id"], lim["ad_id"])
        if lim.get("max_spend_usd") is not None:
            limit_map[key] = float(lim["max_spend_usd"])

    cleaned: list[Allocation] = []
    spent = 0.0
    scope_spent: dict[str, float] = {}

    for alloc in plan.allocations:
        scope_id = alloc.scope.scope_id
        scope = scopes.get(scope_id)
        if not scope:
            continue
        if scope.get("eligible") not in (1, True, "1"):
            continue
        scope_cap = scope.get("max_spend_usd")
        if scope_cap is None:
            continue
        scope_cap_f = float(scope_cap)
        if scope_cap_f <= 0:
            continue

        ad_cap = limit_map.get((scope_id, alloc.ad_variant_id))
        remaining_budget = max(0.0, budget - spent)
        remaining_scope = max(0.0, scope_cap_f - scope_spent.get(scope_id, 0.0))
        allowed = min(remaining_budget, remaining_scope)
        if ad_cap is not None:
            allowed = min(allowed, ad_cap)
        amount = min(float(alloc.allocation_usd), allowed)
        amount = round(amount, 2)
        if amount <= 0:
            continue
        cleaned.append(
            Allocation(
                ad_variant_id=alloc.ad_variant_id,
                scope=ScopeRef(scope_id=scope_id),
                allocation_usd=amount,
            )
        )
        spent += amount
        scope_spent[scope_id] = scope_spent.get(scope_id, 0.0) + amount

    plan.allocations = cleaned
    plan.unallocated_budget_usd = round(max(0.0, budget - spent), 2)
    return plan


def empty_plan(case_id: str, budget_usd: float, rationale: str) -> CampaignPlan:
    return CampaignPlan(
        case_id=case_id,
        allocations=[],
        unallocated_budget_usd=round(float(budget_usd), 2),
        decision_metrics=[],
        creative_recommendations=[],
        comparisons=[],
        evidence_refs=[EvidenceRef(source_id=case_id, detail="Fallback empty plan")],
        rationale=rationale,
    )
