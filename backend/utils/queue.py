"""Hand an evaluation to the Celery worker, or run it in the background here.

With REDIS_URL set, jobs go to Redis and a Celery worker runs them, so the API
stays responsive however many teams submit at once. Without it, the job runs
as a background task in the API process: fine for local use, but it doesn't
survive a server restart.
"""
import asyncio
import logging

from fastapi import HTTPException

from utils.common import oid, submissions, utcnow
from utils.evaluations import EVALUATORS, mark_failed

logger = logging.getLogger("hackeval.queue")
_background: set[asyncio.Task] = set()  # keep references so tasks aren't garbage-collected


async def _run_here(round_id: str, submission_id: str) -> None:
    try:
        await EVALUATORS[round_id](submission_id)
    except Exception:
        logger.exception("Evaluation of %s submission %s crashed", round_id, submission_id)
        await mark_failed(submission_id, "Something went wrong while evaluating. Submit again.")


async def redis_reachable() -> bool:
    from celery_app import REDIS_URL

    def ping() -> bool:
        import redis

        try:
            return bool(redis.Redis.from_url(REDIS_URL, socket_connect_timeout=2).ping())
        except Exception:
            return False

    return await asyncio.to_thread(ping)


def using_celery() -> bool:
    from celery_app import REDIS_URL

    return bool(REDIS_URL)


async def enqueue(round_id: str, submission_id: str) -> None:
    if not using_celery():
        task = asyncio.create_task(_run_here(round_id, submission_id))
        _background.add(task)
        task.add_done_callback(_background.discard)
        return

    from tasks.evaluations import evaluate_submission

    try:
        # apply_async talks to Redis synchronously; keep it off the event loop.
        await asyncio.to_thread(
            evaluate_submission.apply_async,
            args=[round_id, submission_id],
            retry=True,
            retry_policy={"max_retries": 2, "interval_start": 0.5, "interval_step": 1},
        )
    except Exception as exc:
        logger.exception("Couldn't queue %s submission %s", round_id, submission_id)
        await submissions.update_one(
            {"_id": oid(submission_id)},
            {"$set": {"status": "error", "error": "The evaluation queue is unavailable. Submit again in a moment.", "completedAt": utcnow()}},
        )
        raise HTTPException(503, "The evaluation queue (Redis) is unavailable. Try again in a moment.") from exc
