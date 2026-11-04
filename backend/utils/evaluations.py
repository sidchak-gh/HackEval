"""Deck and repository evaluations.

Each function takes a submission id, runs the AI evaluation and writes the
outcome onto the submission: status "completed" with the results, or status
"error" with a message the team can read before resubmitting.

They run in a Celery worker (tasks/evaluations.py) or, without Redis, as a
background task inside the API process (utils/queue.py).
"""
import asyncio
import base64
import logging

from fastapi import HTTPException
from git import GitCommandError

from graph.github import (
    executor,
    generate_markdown_mentor,
    generate_pdf_report,
    generate_rewrite_suggestions,
    rubric_from_score,
    safe_rmtree,
)
from graph.repo_measures import ai_code_review, analyse_repo_blocking, build_scoring, risk_from
from graph.ppt_evaluator import analyze_ppt_with_gpt
from utils.common import events, oid, submissions, utcnow
from utils.llm import ai_error_message

logger = logging.getLogger("hackeval.evaluations")


def _event_brief(event: dict) -> str:
    return event.get("description") or event.get("summary") or event.get("name") or "Hackathon project"


def _failure_text(exc: Exception, hint: str) -> str:
    ai = ai_error_message(exc)
    if ai:
        return ai
    if isinstance(exc, GitCommandError):
        return "Couldn't clone the repository. Check the URL is right and the repository is public."
    detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
    return f"{hint} ({detail})" if detail else hint


async def _load(submission_id: str) -> tuple[dict, dict] | None:
    sub = await submissions.find_one({"_id": oid(submission_id)})
    if not sub or sub.get("status") != "processing":
        return None  # deleted (team removed) or already finished
    event = await events.find_one({"_id": oid(sub["eventId"])})
    if not event:
        return None
    return sub, event


async def _finish(sub: dict, fields: dict) -> None:
    await submissions.update_one(
        {"_id": sub["_id"], "status": "processing"},
        {"$set": {**fields, "status": "completed", "completedAt": utcnow()}, "$unset": {"error": ""}},
    )


async def _fail(sub: dict, message: str) -> None:
    await submissions.update_one(
        {"_id": sub["_id"], "status": "processing"},
        {"$set": {"status": "error", "error": message, "completedAt": utcnow()}},
    )


async def evaluate_ppt(submission_id: str) -> None:
    loaded = await _load(submission_id)
    if not loaded:
        return
    sub, event = loaded
    topic = _event_brief(event)
    try:
        result = (await analyze_ppt_with_gpt({"content": topic, "file_path": sub["fileUrl"]}))["output"]
    except Exception as exc:
        logger.exception("Deck evaluation %s failed", submission_id)
        await _fail(sub, _failure_text(exc, "The deck couldn't be evaluated. Check it opens in PowerPoint and submit again."))
        return
    await _finish(sub, {"topic": topic, "aiResult": result})


async def evaluate_repo(submission_id: str) -> None:
    loaded = await _load(submission_id)
    if not loaded:
        return
    sub, event = loaded
    desc = _event_brief(event)
    repo_path = None
    try:
        loop = asyncio.get_running_loop()
        repo_path, chunks, structure, plag, checks, measures, flags = await loop.run_in_executor(
            executor, analyse_repo_blocking, sub["repo"], event
        )
        ai = await ai_code_review(desc, chunks, structure.get("primary_language"))
        scoring = build_scoring(checks, ai, flags)
        score = scoring["final"]
        summary = {
            "final_score": score,
            "rubric": rubric_from_score(score),
            "risk_score": risk_from(flags, plag),
            "language": structure.get("primary_language"),
            "plagiarism": plag,
            "logic": ai.get("logic"),
            "relevance": ai.get("relevance"),
            "style": ai.get("style"),
            "structure": structure,
            "files_analyzed": len(chunks),
            "scoring": scoring,
            "measures": measures,
            "flags": flags,
            "ai_notes": ai.get("notes") or [],
        }
        # The written review only needs the findings, not every raw number.
        findings = {
            "final_score": score,
            "language": summary["language"],
            "measured_checks": [{k: c[k] for k in ("group", "label", "score", "detail")} for c in checks],
            "ai_scores": {k: ai.get(k) for k in ("logic", "relevance", "style")},
            "ai_notes": summary["ai_notes"],
            "warnings": flags,
        }
        mentor_md = await generate_markdown_mentor(desc, findings)
        rewrite_md = await generate_rewrite_suggestions(
            desc, chunks, {"warnings": flags, "most_complex_functions": measures["lizard"].get("worst", [])}
        )
        pdf_bytes = generate_pdf_report(summary)
    except Exception as exc:
        logger.exception("Repository evaluation %s failed", submission_id)
        await _fail(sub, _failure_text(exc, "The repository couldn't be evaluated. Check the URL is a public repository and submit again."))
        return
    finally:
        if repo_path:
            safe_rmtree(repo_path)

    await _finish(sub, {"evaluation": {
        **summary,
        "mentor_summary_markdown": mentor_md,
        "rewrite_suggestions_markdown": rewrite_md,
        "report_pdf_base64": base64.b64encode(pdf_bytes).decode("utf-8"),
    }})


async def mark_failed(submission_id: str, message: str) -> None:
    """Record an unexpected failure (used when an evaluator itself crashed)."""
    await submissions.update_one(
        {"_id": oid(submission_id), "status": "processing"},
        {"$set": {"status": "error", "error": message, "completedAt": utcnow()}},
    )


EVALUATORS = {"ppt": evaluate_ppt, "repo": evaluate_repo}
