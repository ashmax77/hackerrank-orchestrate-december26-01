"""Pydantic models matching the output.csv JSON columns."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ScopeRef(BaseModel):
    scope_id: str


class Allocation(BaseModel):
    ad_variant_id: str
    scope: ScopeRef
    allocation_usd: float


class MetricBlock(BaseModel):
    name: str
    value: float | None = None
    unit: str | None = None
    status: str
    operator: str | None = None
    limit: float | None = None
    meets_limit: bool | None = None


class DecisionMetric(BaseModel):
    ad_variant_id: str
    scope: ScopeRef
    primary: MetricBlock
    secondary: MetricBlock
    spend_usd: float | None = None
    qualifying_outcomes: float | None = None


class CreativeRecommendation(BaseModel):
    ad_variant_id: str | None = None
    element: str
    proposed_change: str
    reference: str | None = None
    reason: str | None = None
    source_id: str | None = None


class Comparison(BaseModel):
    status: str
    comparison_id: str | None = None
    arms: list[str] = Field(default_factory=list)
    varied: list[str] = Field(default_factory=list)
    held_fixed: list[str] = Field(default_factory=list)
    finding: str | None = None
    decision_rule: str | None = None
    estimated_cost_usd: float | None = None
    available_for_test_usd: float | None = None
    fits_budget: bool | None = None
    fits_deadline: bool | None = None


class EvidenceRef(BaseModel):
    source_id: str
    detail: str


class CampaignPlan(BaseModel):
    case_id: str
    allocations: list[Allocation] = Field(default_factory=list)
    unallocated_budget_usd: float | None = None
    decision_metrics: list[DecisionMetric] = Field(default_factory=list)
    creative_recommendations: list[CreativeRecommendation] = Field(default_factory=list)
    comparisons: list[Comparison] = Field(default_factory=list)
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    rationale: str = ""

    def to_output_row(self) -> dict[str, Any]:
        import json

        def dump(objs: list[Any]) -> str:
            return json.dumps([o.model_dump(exclude_none=False) for o in objs], separators=(",", ":"))

        return {
            "case_id": self.case_id,
            "allocations_json": dump(self.allocations),
            "unallocated_budget_usd": (
                ""
                if self.unallocated_budget_usd is None
                else self.unallocated_budget_usd
            ),
            "decision_metrics_json": dump(self.decision_metrics),
            "creative_recommendations_json": dump(self.creative_recommendations),
            "comparisons_json": dump(self.comparisons),
            "evidence_refs_json": dump(self.evidence_refs),
            "rationale": self.rationale,
        }
