"""Optional multimodal inspection of creative assets."""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
from pathlib import Path
from typing import Any

from paths import CACHE_ROOT, REPO_ROOT


def _cache_path(media_path: str, prompt: str) -> Path:
    key = hashlib.sha256(f"{media_path}|{prompt}".encode()).hexdigest()[:24]
    return CACHE_ROOT / f"media_{key}.json"


def inspect_media(
    media_path: str,
    focus: str = "Describe creative elements that could affect conversion or policy fit.",
    client: Any | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Inspect an image (or skip heavy video upload) for creative details.

    Videos: returns path + note to use query_video_segments timestamps unless
    a Gemini client is provided and the file is small enough.
    """
    if not media_path:
        return {"error": "Empty media_path (text-only creative)."}

    rel = media_path.replace("\\", "/")
    path = REPO_ROOT / rel if not Path(rel).is_absolute() else Path(rel)
    if not path.exists():
        # dataset-relative
        alt = REPO_ROOT / "dataset" / rel
        path = alt if alt.exists() else path
    if not path.exists() and rel.startswith("media/"):
        path = REPO_ROOT / "dataset" / rel
    if not path.exists():
        return {"error": f"Media not found: {media_path}"}

    suffix = path.suffix.lower()
    cached = _cache_path(str(path), focus)
    if cached.exists():
        return json.loads(cached.read_text(encoding="utf-8"))

    if suffix in {".mp4", ".mov", ".webm"}:
        result = {
            "media_path": media_path,
            "type": "video",
            "note": (
                "Use query_video_segments for timestamped engagement. "
                "Avoid uploading full video unless a specific frame is required."
            ),
            "absolute_path": str(path),
            "focus": focus,
        }
        cached.write_text(json.dumps(result), encoding="utf-8")
        return result

    if client is None or model is None:
        result = {
            "media_path": media_path,
            "type": "image",
            "absolute_path": str(path),
            "focus": focus,
            "note": "Vision client not attached; path recorded for later multimodal pass.",
        }
        return result

    mime, _ = mimetypes.guess_type(str(path))
    mime = mime or "image/jpeg"
    data = path.read_bytes()
    # Keep payloads modest
    if len(data) > 4_000_000:
        return {"error": f"Image too large for inline inspect: {media_path}"}

    from google.genai import types

    response = client.models.generate_content(
        model=model,
        contents=[
            types.Content(
                role="user",
                parts=[
                    types.Part.from_bytes(data=data, mime_type=mime),
                    types.Part.from_text(
                        text=(
                            "You are inspecting an ad creative for budget allocation. "
                            f"Focus: {focus}. "
                            "Return a short factual description of visible objects, text overlays, "
                            "offer cues, and any CTA-relevant details. No speculation beyond the image."
                        )
                    ),
                ],
            )
        ],
    )
    result = {
        "media_path": media_path,
        "type": "image",
        "focus": focus,
        "description": getattr(response, "text", None) or str(response),
        "usage": _usage_dict(response),
    }
    cached.write_text(json.dumps(result), encoding="utf-8")
    return result


def _usage_dict(response: Any) -> dict[str, int]:
    meta = getattr(response, "usage_metadata", None)
    if not meta:
        return {}
    return {
        "prompt_tokens": int(getattr(meta, "prompt_token_count", 0) or 0),
        "candidates_tokens": int(getattr(meta, "candidates_token_count", 0) or 0),
        "total_tokens": int(getattr(meta, "total_token_count", 0) or 0),
    }
