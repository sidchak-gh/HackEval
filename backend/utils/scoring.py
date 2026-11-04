"""Combine measured checks and AI judgement into one score.

Every round stores a "scoring" object so the results page can show exactly
where a score came from:

    {
      "final": 74.2,
      "measured": {"weight": 0.6, "score": 78.0, "checks": [
          {"label": "Words per slide", "score": 85.0, "weight": 20, "detail": "38 on average"}, ...]},
      "ai": {"weight": 0.4, "score": 68.5, "parts": [{"label": "Storytelling", "score": 70}, ...]},
      "flags": ["Most commits were made before the event started."]
    }

A check whose score is None didn't apply (e.g. no explicit font sizes) and is
left out; the remaining checks share its weight.
"""
from typing import Any


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def scale(value: float, worst: float, best: float) -> float:
    """Map value linearly so `worst` -> 0 and `best` -> 100 (either direction), clamped."""
    if best == worst:
        return 100.0
    return clamp((value - worst) / (best - worst) * 100.0)


def check(label: str, score: float | None, weight: float, detail: str = "", group: str = "") -> dict[str, Any]:
    return {
        "label": label,
        "score": None if score is None else round(clamp(score), 1),
        "weight": weight,
        "detail": detail,
        "group": group,
    }


def weighted(checks: list[dict]) -> float | None:
    used = [c for c in checks if c["score"] is not None and c["weight"] > 0]
    total = sum(c["weight"] for c in used)
    if not total:
        return None
    return round(sum(c["score"] * c["weight"] for c in used) / total, 2)


def combine(
    checks: list[dict],
    ai_parts: list[dict],
    measured_weight: float,
    flags: list[str] | None = None,
) -> dict[str, Any]:
    """Final score = measured_weight x measured checks + (1 - measured_weight) x AI parts."""
    measured = weighted(checks)
    ai_scores = [p["score"] for p in ai_parts if isinstance(p.get("score"), (int, float))]
    ai = round(sum(ai_scores) / len(ai_scores), 2) if ai_scores else None
    ai_weight = round(1 - measured_weight, 2)

    if measured is None and ai is None:
        final = 0.0
    elif measured is None:
        final = ai
    elif ai is None:
        final = measured
    else:
        final = measured * measured_weight + ai * ai_weight

    return {
        "final": round(final, 2),
        "measured": {"weight": measured_weight, "score": measured, "checks": checks},
        "ai": {"weight": ai_weight, "score": ai, "parts": ai_parts},
        "flags": flags or [],
    }
