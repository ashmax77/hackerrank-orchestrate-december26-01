"""Coerce common LLM JSON shape mistakes into the output contract."""

from __future__ import annotations

from typing import Any


def _as_str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        # Split light punctuation lists; otherwise keep one item
        if ";" in text:
            return [p.strip() for p in text.split(";") if p.strip()]
        if "\n" in text:
            return [p.strip(" -•\t") for p in text.splitlines() if p.strip()]
        return [text]
    if isinstance(value, list):
        out: list[str] = []
        for item in value:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                for key in ("arm_id", "name", "label", "ad_variant_id", "id"):
                    if item.get(key):
                        out.append(str(item[key]))
                        break
                else:
                    out.append(str(item))
            else:
                out.append(str(item))
        return out
    return [str(value)]


def _normalize_scope(scope: Any) -> dict[str, str] | Any:
    if isinstance(scope, str):
        return {"scope_id": scope}
    if isinstance(scope, dict):
        if "scope_id" in scope:
            return {"scope_id": str(scope["scope_id"])}
        if "id" in scope:
            return {"scope_id": str(scope["id"])}
    return scope


def normalize_plan_dict(raw: dict[str, Any]) -> dict[str, Any]:
    data = dict(raw)
    mapping = {
        "allocations_json": "allocations",
        "decision_metrics_json": "decision_metrics",
        "creative_recommendations_json": "creative_recommendations",
        "comparisons_json": "comparisons",
        "evidence_refs_json": "evidence_refs",
    }
    for src, dst in mapping.items():
        if src in data and dst not in data:
            data[dst] = data[src]

    allocs = data.get("allocations") or []
    if isinstance(allocs, dict):
        allocs = [allocs]
    fixed_allocs = []
    for a in allocs:
        if not isinstance(a, dict):
            continue
        item = dict(a)
        item["scope"] = _normalize_scope(item.get("scope"))
        if "ad_id" in item and "ad_variant_id" not in item:
            item["ad_variant_id"] = item["ad_id"]
        fixed_allocs.append(item)
    data["allocations"] = fixed_allocs

    metrics = data.get("decision_metrics") or []
    if isinstance(metrics, dict):
        metrics = [metrics]
    fixed_metrics = []
    for m in metrics:
        if not isinstance(m, dict):
            continue
        item = dict(m)
        item["scope"] = _normalize_scope(item.get("scope"))
        if "ad_id" in item and "ad_variant_id" not in item:
            item["ad_variant_id"] = item["ad_id"]
        fixed_metrics.append(item)
    data["decision_metrics"] = fixed_metrics

    comparisons = data.get("comparisons") or []
    if isinstance(comparisons, dict):
        comparisons = [comparisons]
    fixed_comps = []
    for c in comparisons:
        if not isinstance(c, dict):
            continue
        item = dict(c)
        item["arms"] = _as_str_list(item.get("arms"))
        item["varied"] = _as_str_list(item.get("varied"))
        item["held_fixed"] = _as_str_list(item.get("held_fixed"))
        status = str(item.get("status") or "").strip().lower()
        if status in {"completed", "complete", "done", "analyzed_result"}:
            item["status"] = "analyzed"
        elif status in {"proposal", "future", "recommend"}:
            item["status"] = "proposed"
        fixed_comps.append(item)
    data["comparisons"] = fixed_comps

    creatives = data.get("creative_recommendations") or []
    if isinstance(creatives, dict):
        creatives = [creatives]
    data["creative_recommendations"] = [c for c in creatives if isinstance(c, dict)]

    evidence = data.get("evidence_refs") or []
    if isinstance(evidence, dict):
        evidence = [evidence]
    data["evidence_refs"] = [e for e in evidence if isinstance(e, dict)]

    if data.get("rationale") is None:
        data["rationale"] = ""
    return data
