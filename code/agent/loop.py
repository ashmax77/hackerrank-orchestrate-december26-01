"""Gemini tool-calling loop for one marketing request."""

from __future__ import annotations

import json
import re
from typing import Any

from google import genai
from google.genai import types
from pydantic import ValidationError

from agent.normalize import normalize_plan_dict
from agent.prompts import SYSTEM_PROMPT, user_prompt
from agent.schema import CampaignPlan, EvidenceRef
from allocator.guardrails import apply_guardrails, empty_plan
from config import Settings
from tools.registry import ToolContext, build_tool_map


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start : end + 1])
        raise


def _accumulate_usage(ctx: ToolContext, response: Any) -> None:
    meta = getattr(response, "usage_metadata", None)
    if not meta:
        return
    ctx.usage["prompt_tokens"] += int(getattr(meta, "prompt_token_count", 0) or 0)
    ctx.usage["candidates_tokens"] += int(getattr(meta, "candidates_token_count", 0) or 0)
    ctx.usage["total_tokens"] += int(getattr(meta, "total_token_count", 0) or 0)
    ctx.usage["model_calls"] += 1


def _function_response_parts(ctx: ToolContext, function_calls: list[Any]) -> list[types.Part]:
    tools = build_tool_map(ctx)
    parts: list[types.Part] = []
    for fc in function_calls:
        name = fc.name
        args = dict(fc.args or {})
        fn = tools.get(name)
        if not fn:
            result = {"error": f"Unknown tool: {name}"}
        else:
            result = fn(**args)
        parts.append(
            types.Part.from_function_response(
                name=name,
                response={"result": result},
            )
        )
    return parts


def run_case(request: dict[str, str], settings: Settings) -> tuple[CampaignPlan, ToolContext]:
    client = genai.Client(api_key=settings.google_api_key)
    ctx = ToolContext(
        case_id=request["case_id"],
        gemini_client=client,
        gemini_model=settings.gemini_model,
    )

    # Use wrapped tools for declarations via plain evidence functions + inspect_media
    from tools import evidence, media as media_mod

    tool_fns = [
        evidence.get_request_brief,
        evidence.list_case_scopes,
        evidence.list_campaign_ads,
        evidence.query_deliveries,
        evidence.query_outcomes,
        evidence.query_secondary,
        evidence.query_ad_limits,
        evidence.query_ab_tests,
        evidence.query_video_segments,
        evidence.compute_decision_metrics,
        media_mod.inspect_media,
    ]

    config = types.GenerateContentConfig(
        temperature=settings.temperature,
        system_instruction=SYSTEM_PROMPT,
        tools=tool_fns,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )

    contents: list[types.Content] = [
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=user_prompt(request))],
        )
    ]

    final_text = ""
    for _ in range(settings.max_tool_rounds):
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=contents,
            config=config,
        )
        _accumulate_usage(ctx, response)

        candidate = response.candidates[0] if response.candidates else None
        if not candidate or not candidate.content:
            break

        contents.append(candidate.content)
        fn_calls = [
            p.function_call
            for p in (candidate.content.parts or [])
            if getattr(p, "function_call", None)
        ]
        if fn_calls:
            fr_parts = _function_response_parts(ctx, fn_calls)
            contents.append(types.Content(role="user", parts=fr_parts))
            continue

        final_text = getattr(response, "text", None) or ""
        if not final_text:
            texts = [
                getattr(p, "text", "")
                for p in (candidate.content.parts or [])
                if getattr(p, "text", None)
            ]
            final_text = "\n".join(texts)
        break
    else:
        final_text = ""

    ctx.trace.append({"event": "model_final_text", "text_preview": (final_text or "")[:4000]})

    try:
        raw = _extract_json(final_text) if final_text else {}
        if "case_id" not in raw:
            raw["case_id"] = request["case_id"]
        raw = normalize_plan_dict(raw)
        plan = CampaignPlan.model_validate(raw)
    except (ValidationError, json.JSONDecodeError, TypeError, ValueError) as exc:
        plan = empty_plan(
            request["case_id"],
            float(request["budget_usd"]),
            f"Model output parse failed ({exc}); left budget unallocated.",
        )
        plan.evidence_refs = [
            EvidenceRef(source_id=request["case_id"], detail="Parse fallback")
        ]
        ctx.trace.append({"event": "parse_fallback", "error": str(exc)[:2000]})

    plan = apply_guardrails(plan, request)
    return plan, ctx
