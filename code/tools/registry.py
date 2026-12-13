"""Register agent-callable tools and execute them with tracing."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable

from tools import evidence, media


@dataclass
class ToolContext:
    case_id: str
    gemini_client: Any | None = None
    gemini_model: str | None = None
    trace: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, int] = field(
        default_factory=lambda: {
            "prompt_tokens": 0,
            "candidates_tokens": 0,
            "total_tokens": 0,
            "model_calls": 0,
        }
    )


def _wrap(ctx: ToolContext, name: str, fn: Callable[..., Any]) -> Callable[..., Any]:
    def runner(**kwargs: Any) -> Any:
        # Bind case_id when omitted
        if "case_id" in fn.__code__.co_varnames and "case_id" not in kwargs:
            kwargs["case_id"] = ctx.case_id
        if name == "inspect_media":
            kwargs.setdefault("client", ctx.gemini_client)
            kwargs.setdefault("model", ctx.gemini_model)
        try:
            result = fn(**kwargs)
        except Exception as exc:  # noqa: BLE001 - surface to model
            result = {"error": str(exc)}
        ctx.trace.append({"tool": name, "args": kwargs, "result_preview": _preview(result)})
        if name == "inspect_media" and isinstance(result, dict) and result.get("usage"):
            u = result["usage"]
            ctx.usage["prompt_tokens"] += int(u.get("prompt_tokens", 0))
            ctx.usage["candidates_tokens"] += int(u.get("candidates_tokens", 0))
            ctx.usage["total_tokens"] += int(u.get("total_tokens", 0))
            ctx.usage["model_calls"] += 1
        return result

    runner.__name__ = name
    runner.__doc__ = fn.__doc__
    return runner


def _preview(result: Any, limit: int = 1200) -> Any:
    try:
        text = json.dumps(result, default=str)
    except TypeError:
        text = str(result)
    if len(text) > limit:
        return text[:limit] + "…"
    try:
        return json.loads(text)
    except Exception:  # noqa: BLE001
        return text


def build_tool_map(ctx: ToolContext) -> dict[str, Callable[..., Any]]:
    raw = {
        "get_request_brief": evidence.get_request_brief,
        "list_case_scopes": evidence.list_case_scopes,
        "list_campaign_ads": evidence.list_campaign_ads,
        "query_deliveries": evidence.query_deliveries,
        "query_outcomes": evidence.query_outcomes,
        "query_secondary": evidence.query_secondary,
        "query_ad_limits": evidence.query_ad_limits,
        "query_ab_tests": evidence.query_ab_tests,
        "query_video_segments": evidence.query_video_segments,
        "compute_decision_metrics": evidence.compute_decision_metrics,
        "inspect_media": media.inspect_media,
    }
    return {name: _wrap(ctx, name, fn) for name, fn in raw.items()}


def tool_declarations() -> list[Callable[..., Any]]:
    """Plain callables for Gemini SDK automatic schema generation."""
    return [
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
        media.inspect_media,
    ]
