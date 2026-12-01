from fastapi import (
    APIRouter,
    Depends,
    UploadFile,
    File,
    HTTPException,
    Form,
)
from middlewares.auth_required import auth_required, participant_required
from utils.common import get_event, get_user_doc, oid, person_name, require_round, team_of
from utils.readme import fetch_readme
from utils.scoring import combine
from utils.viva_measures import MEASURED_WEIGHT as VIVA_MEASURED_WEIGHT, measure_viva
from pydantic import BaseModel
from datetime import datetime
from bson import ObjectId
import whisper
from config.db import db
import torch
from dotenv import load_dotenv
import asyncio
import re
import json
import logging
import shutil
from pathlib import Path
from utils.llm import llm_client, LLM_MODEL

load_dotenv()

router = APIRouter(tags=["interview"])
logger = logging.getLogger("hackeval.viva")

use_gpu = torch.cuda.is_available()


async def ask_llm(prompt: str) -> str:
    """Send a single-prompt request to the shared Gemini client, return the text.

    No max_tokens: Gemini 2.5 "thinking" tokens count against that limit and a
    small cap can leave the visible answer empty.
    """
    res = await llm_client.chat.completions.create(
        model=LLM_MODEL,
        temperature=0.2,
        messages=[{"role": "user", "content": prompt}],
    )
    return res.choices[0].message.content or ""

_whisper_model = None
_whisper_lock = asyncio.Lock()
# One transcription at a time: each Whisper run needs ~1 GB of RAM, and several
# in parallel run a normal laptop out of memory.
_transcribe_lock = asyncio.Lock()

submissions_collection = db["submissions"]
viva_sessions_collection = db["viva_sessions"]


async def get_whisper_model():
    global _whisper_model
    async with _whisper_lock:
        if _whisper_model is None:
            _whisper_model = whisper.load_model(
                "small",
                device="cuda" if use_gpu else "cpu",
            )
        return _whisper_model


async def transcribe_audio(path: str) -> dict:
    """{"text", "duration" (s), "speech" (s actually spoken)}. Raises HTTPException if no words were heard."""
    model = await get_whisper_model()
    loop = asyncio.get_running_loop()
    async with _transcribe_lock:
        result = await loop.run_in_executor(None, _run_whisper, model, path)
    if not result["text"]:
        raise HTTPException(500, "Transcription failed.")
    return result


def _run_whisper(model, path: str) -> dict:
    audio = whisper.load_audio(path)  # 16 kHz mono samples
    result = model.transcribe(
        audio,
        fp16=use_gpu,
        temperature=0,
        beam_size=5,
        condition_on_previous_text=False,
    )
    segments = [s for s in result.get("segments") or [] if s.get("no_speech_prob", 0) < 0.6]
    return {
        "text": (result.get("text") or "").strip(),
        "duration": round(len(audio) / whisper.audio.SAMPLE_RATE, 2),
        "speech": round(sum(s["end"] - s["start"] for s in segments), 2),
    }


def _strip_md(line: str) -> str:
    """Remove markdown emphasis/heading marks (Gemini often bolds labels)."""
    return re.sub(r"[*#`]", "", line).strip()


def parse_numbered_list(text: str, expected: int = 5) -> list[str]:
    lines = text.splitlines()
    items = []
    for line in lines:
        line = _strip_md(line)
        if not line:
            continue
        m = re.match(r"^\s*(\d+)[\.\)]\s*(.+)$", line)
        if m:
            items.append(m.group(2).strip())
    items = items[:expected]
    if len(items) != expected:
        raise HTTPException(500, "Failed to generate complete interview questions.")
    return items


async def generate_interview_questions(readme: str) -> list[str]:
    prompt = f"""
You are an expert technical interviewer at a hackathon.
Below is the README of a team's project repository. Generate EXACTLY 5 interview questions.

The first question MUST be:
1. Give your introduction.

Questions 2-5 must test whether the speaker really built and understands this project:
what problem it solves, how it works, why they chose its tech stack and design, and
what was hard. Base them on what the README says. Don't ask about installation steps,
commands, licences or contributors. Each question must be answerable out loud in about
a minute.

Use clear, short, conversational Indian-English questions.

Project README:
{readme}

Return ONLY a numbered list in this format:
1. ...
2. ...
3. ...
4. ...
5. ...
"""
    response = await ask_llm(prompt)
    return parse_numbered_list(response, expected=5)


VIVA_GRADING_PROMPT = """You are a fair technical interviewer at a hackathon. One team member answered
{n} spoken questions about their project. The answers were transcribed automatically,
so ignore spelling mistakes, filler words and small transcription errors: judge the meaning.

Score each answer from 0 to 10:
- Question 1 is the introduction: score it only on clarity and confidence
  (a clear, relevant introduction scores 7-10).
- The other questions: score correctness, relevance to the question, depth, and whether
  the answer shows the speaker really built and understands the project in the README.
- An answer marked "(no answer)" scores 0.

Return ONLY JSON in this shape, with exactly {n} items in "answers", in question order:
{{"answers": [{{"score": <integer 0-10>, "feedback": "<1-2 short, friendly sentences>"}}],
  "summary": "<markdown with these sections: ## Overall performance (2-3 lines), ## Strengths (bullets), ## Weaknesses (bullets), ## Technical depth (2-4 lines), ## Final recommendation (1-2 lines)>"}}

Project README:
{readme}

Interview:
{transcript}
"""


async def grade_viva(project_text: str, questions: list[str], answers: list[str]) -> dict:
    """Score every answer and write the summary in one Gemini call.

    Returns {"scores": [...], "feedbacks": [...], "summary": str}.
    """
    transcript = "\n\n".join(
        f"Q{i}: {q}\nA{i}: {a or '(no answer)'}" for i, (q, a) in enumerate(zip(questions, answers), 1)
    )
    prompt = VIVA_GRADING_PROMPT.format(n=len(questions), readme=project_text, transcript=transcript)
    for _ in range(2):  # Gemini occasionally returns malformed JSON: ask once more
        res = await llm_client.chat.completions.create(
            model=LLM_MODEL,
            temperature=0.2,
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": prompt}],
        )
        try:
            data = json.loads(res.choices[0].message.content or "")
            items = data["answers"]
            if len(items) != len(questions):
                continue
            scores = [max(0, min(10, int(round(float(it.get("score", 0)))))) for it in items]
            feedbacks = [str(it.get("feedback") or "").strip() for it in items]
            summary = str(data.get("summary") or "").strip()
            return {"scores": scores, "feedbacks": feedbacks, "summary": summary}
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    raise HTTPException(502, "Couldn't score the viva this time. Your answers are saved: press Try again.")


async def _session_for(session_id: str, user: dict) -> dict:
    session = await viva_sessions_collection.find_one({"_id": oid(session_id, "session id")})
    if not session or str(session.get("userId")) != user["id"]:
        raise HTTPException(404, "Viva session not found.")
    return session


def _session_state(session: dict) -> dict:
    idx = session.get("currentIndex", 0)
    questions = session.get("questions") or []
    done = session.get("isFinished", False)
    return {
        "sessionId": str(session["_id"]),
        "eventId": session.get("eventId"),
        "question": None if done or idx >= len(questions) else questions[idx],
        "questionIndex": idx,
        "totalQuestions": len(questions),
        "answeredAll": session.get("answeredAll", False) or done,
        "done": done,
    }


class StartIn(BaseModel):
    eventId: str
    repo: str | None = None  # only needed if the team hasn't submitted a repository round


@router.post("/start")
async def start_viva(body: StartIn, user: dict = Depends(participant_required)):
    """Read the README of the team's repository and get the first viva question."""
    eventId = body.eventId
    event = await get_event(eventId)
    require_round(event, "viva")
    team = await team_of(eventId, user["id"])
    if not team:
        raise HTTPException(400, "Join or create a team first.")
    team_id = str(team["_id"])
    done = await submissions_collection.find_one({"eventId": eventId, "teamId": team_id, "roundId": "viva"})
    if done:
        raise HTTPException(400, "Your team has already completed the viva.")

    # Resume an unfinished session for this event instead of starting over.
    open_session = await viva_sessions_collection.find_one(
        {"eventId": eventId, "userId": user["id"], "isFinished": False}
    )
    if open_session:
        return _session_state(open_session)

    repo_url = (body.repo or "").strip()
    if not repo_url:
        repo_sub = await submissions_collection.find_one(
            {"eventId": eventId, "teamId": team_id, "roundId": "repo", "repo": {"$exists": True}, "status": {"$ne": "error"}}
        )
        repo_url = (repo_sub or {}).get("repo", "")
    if not repo_url:
        raise HTTPException(400, "Enter your project's GitHub link so the questions can be based on its README.")

    readme = await fetch_readme(repo_url)
    questions = await generate_interview_questions(readme)
    session_doc = {
        "userId": user["id"],
        "eventId": eventId,
        "teamId": team_id,
        "repo": repo_url.removesuffix("/"),
        "readmeText": readme,
        "questions": questions,
        "answers": [],
        "scores": [],
        "feedbacks": [],
        "currentIndex": 0,
        "isFinished": False,
        "createdAt": datetime.utcnow(),
    }
    res = await viva_sessions_collection.insert_one(session_doc)
    session_doc["_id"] = res.inserted_id
    return _session_state(session_doc)


def _project_text(session: dict) -> str:
    # Sessions started before the README change stored the PDF text instead.
    return session.get("readmeText") or session.get("pdfText") or ""


@router.get("/session/{session_id}")
async def get_session_state(session_id: str, user: dict = Depends(auth_required)):
    session = await _session_for(session_id, user)
    return {**_session_state(session), "final": session.get("final")}


# Answers are kept on disk until the viva is scored, so a restart mid-viva
# loses nothing: missing transcripts are redone from the audio at the end.
AUDIO_DIR = Path(__file__).resolve().parent.parent / "uploads" / "viva"
_transcriptions: dict[tuple[str, int], asyncio.Task] = {}
_finish_locks: dict[str, asyncio.Lock] = {}


def _audio_path(session_id: str, index: int) -> Path:
    return AUDIO_DIR / session_id / f"{index}.webm"


async def _transcribe_saved(session_id: str, index: int) -> str:
    """Transcribe a saved answer and store it on the session.

    Returns "" if nothing was heard; raises if Whisper itself failed (e.g. out of
    memory), so that answer is retried rather than scored as silence.
    """
    path = _audio_path(session_id, index)
    stats = None
    if not path.exists():
        text = ""
    else:
        try:
            result = await transcribe_audio(str(path))
            text, stats = result["text"], {"duration": result["duration"], "speech": result["speech"]}
        except HTTPException:  # Whisper ran but heard no words
            text = ""
    await viva_sessions_collection.update_one(
        {"_id": ObjectId(session_id)},
        {"$set": {f"transcripts.{index}": text, f"audioStats.{index}": stats}},
    )
    return text


async def _transcribe_in_background(session_id: str, index: int) -> None:
    try:
        await _transcribe_saved(session_id, index)
    except Exception:  # retried when the viva is scored
        logger.exception("Transcribing viva %s answer %s failed; will retry at the end", session_id, index)


def _start_transcription(session_id: str, index: int) -> None:
    task = asyncio.create_task(_transcribe_in_background(session_id, index))
    _transcriptions[(session_id, index)] = task
    task.add_done_callback(lambda _t: _transcriptions.pop((session_id, index), None))


async def _finish_viva(session_id: str, user: dict) -> dict:
    """Collect every transcript, score the whole viva once and save the team's result."""
    lock = _finish_locks.setdefault(session_id, asyncio.Lock())
    async with lock:  # a double click or a retry must not score twice
        session = await viva_sessions_collection.find_one({"_id": ObjectId(session_id)})
        if session.get("isFinished"):
            return session["final"]
        questions = session.get("questions") or []
        stored = session.get("transcripts") or {}
        pending = [_transcriptions[(session_id, i)] for i in range(len(questions)) if (session_id, i) in _transcriptions]
        if pending:
            await asyncio.gather(*pending)
            stored = (await viva_sessions_collection.find_one({"_id": ObjectId(session_id)})).get("transcripts") or {}
        answers = []
        for i in range(len(questions)):
            if str(i) in stored:
                answers.append(stored[str(i)])
                continue
            # Failed in the background, or the API restarted first: one more try now.
            try:
                answers.append(await _transcribe_saved(session_id, i))
            except Exception as exc:
                logger.exception("Transcribing viva %s answer %s failed again", session_id, i)
                raise HTTPException(
                    503,
                    "Couldn't transcribe your answers right now (the server may be low on memory). "
                    "Your recordings are saved: press Try again in a minute.",
                ) from exc

        graded = await grade_viva(_project_text(session), questions, answers)
        scores, feedbacks = graded["scores"], graded["feedbacks"]
        raw = sum(scores)
        ai_percent = round(raw / (len(questions) * 10) * 100, 2)
        stored_stats = (await viva_sessions_collection.find_one({"_id": ObjectId(session_id)})).get("audioStats") or {}
        stats = [stored_stats.get(str(i)) for i in range(len(questions))]
        checks = measure_viva(questions, answers, stats, _project_text(session))
        scoring = combine(checks, [{"label": "Answer quality (AI)", "score": ai_percent}], VIVA_MEASURED_WEIGHT)
        percent = scoring["final"]
        final = {
            "score": percent,
            "scoring": scoring,
            "summary": graded["summary"],
            "answers": [
                {"question": q, "answer": a, "score": sc, "feedback": fb}
                for q, a, sc, fb in zip(questions, answers, scores, feedbacks)
            ],
        }
        user_doc = await get_user_doc(user)
        await submissions_collection.update_one(
            {"eventId": session["eventId"], "teamId": session["teamId"], "roundId": "viva"},
            {"$set": {
                "userId": user["id"],
                "takenBy": person_name(user_doc),
                "repo": session.get("repo"),
                "questions": questions,
                "status": "completed",
                "aiResult": {
                    "vivaScore": percent,
                    "vivaRawScore": raw,
                    "scoring": scoring,
                    "vivaSummary": graded["summary"],
                    "vivaAnswers": answers,
                    "vivaScores": scores,
                    "vivaFeedbacks": feedbacks,
                },
                "submittedAt": datetime.utcnow(),
            }},
            upsert=True,
        )
        await viva_sessions_collection.update_one(
            {"_id": session["_id"]},
            {"$set": {"isFinished": True, "answers": answers, "scores": scores,
                      "feedbacks": feedbacks, "final": final}},
        )
    _finish_locks.pop(session_id, None)
    shutil.rmtree(AUDIO_DIR / session_id, ignore_errors=True)
    return final


@router.post("/answer-audio")
async def answer_audio(
    sessionId: str = Form(...),
    questionIndex: int = Form(...),
    file: UploadFile = File(...),
    user: dict = Depends(auth_required),
):
    """Save one answer and return the next question at once; it's transcribed in the background.

    After the last answer the whole viva is scored in one go and the result returned.
    """
    session = await _session_for(sessionId, user)
    if session.get("isFinished"):
        raise HTTPException(400, "This viva is already finished.")
    if questionIndex != session.get("currentIndex", 0):
        raise HTTPException(409, "That question was already answered. Reload the page.")
    questions = session.get("questions") or []
    if questionIndex >= len(questions):
        raise HTTPException(400, "Question index out of range.")

    path = _audio_path(sessionId, questionIndex)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(await file.read())

    next_index = questionIndex + 1
    last = next_index >= len(questions)
    await viva_sessions_collection.update_one(
        {"_id": session["_id"]},
        {"$set": {"currentIndex": next_index, "answeredAll": last}, "$unset": {f"transcripts.{questionIndex}": ""}},
    )
    _start_transcription(sessionId, questionIndex)

    if not last:
        return {
            "nextQuestion": questions[next_index],
            "nextIndex": next_index,
            "totalQuestions": len(questions),
            "answeredAll": False,
            "done": False,
            "final": None,
        }
    final = await _finish_viva(sessionId, user)
    return {"nextQuestion": None, "nextIndex": next_index, "totalQuestions": len(questions),
            "answeredAll": True, "done": True, "final": final}


@router.post("/session/{session_id}/finish")
async def finish_viva(session_id: str, user: dict = Depends(auth_required)):
    """Retry scoring after every answer is in (e.g. Gemini was busy the first time)."""
    session = await _session_for(session_id, user)
    if not (session.get("answeredAll") or session.get("isFinished")):
        raise HTTPException(400, "Answer every question first.")
    return {"done": True, "final": await _finish_viva(session_id, user)}
