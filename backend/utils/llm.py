"""
Shared LLM client (Google Gemini via its OpenAI-compatible endpoint).

Every AI feature (repo review, PPT evaluation, interview) uses this one client,
so the API key, model name and retry behaviour live in a single place.

Environment variables:
    GEMINI_API_KEY   required - get one at https://aistudio.google.com/apikey
    GEMINI_MODEL     optional - defaults to DEFAULT_MODEL below
"""
import asyncio
import logging
import os
import re
import time

import openai
from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()
logger = logging.getLogger("hackeval.llm")

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEFAULT_MODEL = "gemini-3.5-flash-lite"  # far higher free-tier daily quota than "flash"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise RuntimeError("GEMINI_API_KEY is not set (add it to backend/.env)")

LLM_MODEL = os.getenv("GEMINI_MODEL", DEFAULT_MODEL)

# Backup models, tried in order when the main one is out of quota, rate
# limited or overloaded. Each Gemini model has its own free-tier limits, so a
# backup adds its requests-per-minute and requests-per-day to the main model's.
DEFAULT_FALLBACKS = "gemini-3.1-flash-lite"
FALLBACK_MODELS = [
    m.strip() for m in os.getenv("GEMINI_FALLBACK_MODELS", DEFAULT_FALLBACKS).split(",") if m.strip()
]
MODELS = list(dict.fromkeys([LLM_MODEL, *FALLBACK_MODELS]))  # main first, no duplicates

# Retries are handled below (with model switching), so the SDK doesn't retry:
# its quick retries only burn the per-minute quota.
_raw_client = AsyncOpenAI(
    api_key=GEMINI_API_KEY,
    base_url=GEMINI_BASE_URL,
    max_retries=0,
    timeout=120,
)

# A call waits at most this many seconds in total (for a per-minute limit to
# reset or an overload to pass) before giving up.
MAX_RATE_LIMIT_WAIT = 180
_OVERLOAD_BACKOFF = [5, 10, 20, 30, 45, 60]
DAILY_QUOTA_PAUSE = 60 * 60  # out of daily quota: skip that model for an hour, then probe again
NOT_FOUND_PAUSE = 6 * 60 * 60
_lock = asyncio.Semaphore(2)  # at most 2 Gemini calls in flight per process

# model -> time.monotonic() until which it isn't used. Shared by all calls in
# this process, so once one call hits a limit the others skip that model too.
_blocked_until: dict[str, float] = {}


def _retry_delay(exc: Exception) -> float | None:
    """Seconds to wait before retrying, or None if waiting won't help (daily quota)."""
    # Gemini puts the details in the response body, not in str(exc).
    response = getattr(exc, "response", None)
    text = f"{exc} {getattr(response, 'text', '')}"
    if re.search(r"PerDay|per day|daily", text, re.I):
        return None
    m = re.search(r"retry in ([\d.]+)s", text, re.I) or re.search(r"retryDelay\W+(\d+)s", text)
    return min(float(m.group(1)) + 1, 60) if m else 20


def _block(model: str, seconds: float) -> None:
    _blocked_until[model] = max(_blocked_until.get(model, 0.0), time.monotonic() + seconds)


class _Completions:
    def __init__(self, inner):
        self._inner = inner

    async def create(self, **kwargs):
        """Call the first model that isn't blocked; on a limit or outage, block it and move on.

        The model passed in kwargs is ignored: the order comes from MODELS.
        """
        deadline = time.monotonic() + MAX_RATE_LIMIT_WAIT
        overloads = 0
        last_error: Exception | None = None
        while True:
            now = time.monotonic()
            ready = [m for m in MODELS if _blocked_until.get(m, 0.0) <= now]
            if not ready:
                wake = min(_blocked_until[m] for m in MODELS)
                if wake > deadline and last_error is not None:
                    raise last_error
                await asyncio.sleep(max(wake - now, 0.5))
                continue
            model = ready[0]
            try:
                async with _lock:
                    return await self._inner.create(**{**kwargs, "model": model})
            except openai.RateLimitError as exc:
                last_error = exc
                delay = _retry_delay(exc)
                if delay is None:
                    logger.warning("Gemini %s: daily quota used up, using backup models for now", model)
                    _block(model, DAILY_QUOTA_PAUSE)
                else:
                    logger.info("Gemini %s: per-minute limit hit, pausing it %.0fs", model, delay)
                    _block(model, delay)
            except openai.NotFoundError as exc:
                last_error = exc
                logger.warning("Gemini model %s not found, skipping it", model)
                _block(model, NOT_FOUND_PAUSE)
            except (openai.InternalServerError, openai.APIConnectionError) as exc:
                # 503 "model overloaded", 500, timeouts, dropped connections:
                # Google-side and usually gone within a minute.
                last_error = exc
                delay = _OVERLOAD_BACKOFF[min(overloads, len(_OVERLOAD_BACKOFF) - 1)]
                overloads += 1
                logger.info("Gemini %s unavailable (%s), pausing it %.0fs",
                            model, getattr(exc, "status_code", None) or type(exc).__name__, delay)
                _block(model, delay)


class _Chat:
    def __init__(self, inner):
        self.completions = _Completions(inner.completions)


class _Client:
    """Drop-in for AsyncOpenAI: llm_client.chat.completions.create(...)."""

    def __init__(self, inner):
        self.chat = _Chat(inner.chat)


llm_client = _Client(_raw_client)


def ai_error_message(exc: Exception) -> str | None:
    """Plain-language message for an AI provider error, or None if it isn't one."""
    if isinstance(exc, openai.RateLimitError):
        return (
            "The Gemini free-tier limit was reached. If it's the per-minute limit, wait a "
            "minute and try again; if the daily quota is used up, try again tomorrow or "
            "set GEMINI_MODEL in backend/.env to another model."
        )
    if isinstance(exc, openai.AuthenticationError):
        return "The Gemini API key was rejected. Check GEMINI_API_KEY in backend/.env."
    if isinstance(exc, openai.NotFoundError):
        return f"The Gemini model '{LLM_MODEL}' isn't available. Change GEMINI_MODEL in backend/.env."
    if isinstance(exc, openai.InternalServerError):
        return (
            "Gemini (Google's AI service) was overloaded and didn't respond after several "
            "retries. This is on Google's side, not your file: submit again in a few minutes."
        )
    if isinstance(exc, (openai.APIConnectionError, openai.APITimeoutError)):
        return "Couldn't reach Gemini. Check the internet connection and try again."
    if isinstance(exc, openai.APIError):
        return "Gemini returned an error. Try again in a moment."
    return None
