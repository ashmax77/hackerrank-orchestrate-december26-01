from __future__ import annotations

import sys
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_ROOT))

from agent.normalize import normalize_plan_dict
from agent.schema import CampaignPlan


def test_normalize_comparison_arm_objects_and_string_lists():
    raw = {
        "case_id": "case_01",
        "allocations": [],
        "unallocated_budget_usd": 15,
        "decision_metrics": [],
        "creative_recommendations": [],
        "comparisons": [
            {
                "status": "analyzed",
                "comparison_id": "ab-test_01",
                "arms": [
                    {"arm_id": "arm_01", "ad_variant_id": "ad_13"},
                    {"ad_variant_id": "ad_12"},
                ],
                "varied": "video versus text",
                "held_fixed": "copy; CTA; offer",
                "finding": "text safer",
            }
        ],
        "evidence_refs": [{"source_id": "ab-test_01", "detail": "Boston AB"}],
        "rationale": "ok",
    }
    plan = CampaignPlan.model_validate(normalize_plan_dict(raw))
    assert plan.comparisons[0].arms == ["arm_01", "ad_12"]
    assert plan.comparisons[0].varied == ["video versus text"]
    assert plan.comparisons[0].held_fixed == ["copy", "CTA", "offer"]
