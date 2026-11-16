"""Celery task that runs a deck or repository evaluation."""
import asyncio
import logging

from celery_app import celery_app

logger = logging.getLogger("hackeval.tasks")

# One event loop per worker process, reused for every job: the shared Motor
# (MongoDB) client and the Gemini rate limiter are tied to the loop they first
# ran on, so a fresh asyncio.run() per job would break them.
_loop: asyncio.AbstractEventLoop | None = None


def _run(coro):
    global _loop
    if _loop is None or _loop.is_closed():
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
    return _loop.run_until_complete(coro)


@celery_app.task(name="hackeval.evaluate_submission")
def evaluate_submission(round_id: str, submission_id: str) -> None:
    # Imported here so the worker loads the app's settings (.env) first.
    from utils.evaluations import EVALUATORS, mark_failed

    evaluator = EVALUATORS.get(round_id)
    logger.info("Evaluating %s submission %s", round_id, submission_id)
    try:
        if not evaluator:
            raise ValueError(f"no evaluator for round {round_id!r}")
        _run(evaluator(submission_id))
    except Exception:
        # Evaluators record their own failures; this catches anything else so
        # the submission never stays stuck on "processing".
        logger.exception("Evaluation of %s submission %s crashed", round_id, submission_id)
        _run(mark_failed(submission_id, "Something went wrong while evaluating. Submit again."))
