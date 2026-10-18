"""Shared event / team / submission helpers.

Organizer and participant routes both build their responses from these, so
both sides always see the same team names, members and scores.
"""
from datetime import date, datetime

from bson import ObjectId
from fastapi import HTTPException

from config.db import db

users = db["users"]
events = db["events"]
teams = db["teams"]
submissions = db["submissions"]
viva_sessions = db["viva_sessions"]

# The three round types the evaluators actually implement, in display order.
ROUNDS = {
    "ppt": "Pitch deck",
    "repo": "Code repository",
    "viva": "AI viva",
}


# ---------------------------------------------------------------- basics

def oid(value, what: str = "id") -> ObjectId:
    if not value or not ObjectId.is_valid(str(value)):
        raise HTTPException(400, f"Invalid {what}.")
    return ObjectId(str(value))


def clean(value):
    """Make a Mongo document JSON-safe (ObjectId -> str, recursively)."""
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value


async def get_user_doc(user: dict) -> dict:
    doc = await users.find_one({"_id": oid(user["id"], "user")})
    if not doc:
        raise HTTPException(401, "Account not found.")
    return doc


def person_name(doc: dict) -> str:
    name = doc.get("name") or f"{doc.get('firstName', '')} {doc.get('lastName', '')}".strip()
    return name or doc.get("email") or "Unknown"


def member_entry(user_doc: dict) -> dict:
    return {
        "userId": str(user_doc["_id"]),
        "name": person_name(user_doc),
        "firstName": user_doc.get("firstName", ""),
        "lastName": user_doc.get("lastName", ""),
        "email": user_doc.get("email", ""),
    }


# ---------------------------------------------------------------- events

async def get_event(event_id: str) -> dict:
    event = await events.find_one({"_id": oid(event_id, "event id")})
    if not event:
        raise HTTPException(404, "Event not found.")
    return event


async def get_own_event(event_id: str, user: dict) -> dict:
    event = await get_event(event_id)
    if str(event.get("organizerId")) != user["id"]:
        raise HTTPException(404, "Event not found.")
    return event


def event_round_ids(event: dict) -> list[str]:
    chosen = {r.get("id") for r in event.get("rounds", []) if isinstance(r, dict)}
    return [rid for rid in ROUNDS if rid in chosen]


def require_round(event: dict, round_id: str) -> None:
    if round_id not in event_round_ids(event):
        raise HTTPException(400, f"This event has no {ROUNDS.get(round_id, round_id)} round.")


def registration_open(event: dict) -> bool:
    try:
        return date.today() <= date.fromisoformat(str(event.get("registrationDeadline"))[:10])
    except ValueError:
        return True


def event_view(event: dict, team_count: int | None = None) -> dict:
    notes = {r.get("id"): r.get("description", "") for r in event.get("rounds", []) if isinstance(r, dict)}
    return {
        "id": str(event["_id"]),
        "name": event.get("name", ""),
        "summary": event.get("summary", ""),
        "description": event.get("description", ""),
        "date": event.get("date", ""),
        "registrationDeadline": event.get("registrationDeadline", ""),
        "registrationOpen": registration_open(event),
        "prize": event.get("prize", ""),
        "maxTeams": event.get("maxTeams", 0),
        "minMembers": event.get("minMembers", 1),
        "maxMembers": event.get("maxMembers", 1),
        "rounds": [
            {"id": rid, "label": ROUNDS[rid], "description": notes.get(rid, "")}
            for rid in event_round_ids(event)
        ],
        "teamCount": team_count,
    }


# ---------------------------------------------------------------- teams

def team_name(team: dict) -> str:
    return team.get("teamName") or team.get("name") or "Unnamed team"


def leader_id(team: dict) -> str | None:
    return team.get("leaderId") or ((team.get("members") or [{}])[0]).get("userId")


async def team_of(event_id: str, user_id: str) -> dict | None:
    return await teams.find_one({"eventId": event_id, "members.userId": user_id})


async def get_team(event_id: str, team_id: str) -> dict:
    team = await teams.find_one({"_id": oid(team_id, "team id")})
    if not team or team.get("eventId") != event_id:
        raise HTTPException(404, "Team not found.")
    return team


def team_view(team: dict, viewer_id: str | None = None) -> dict:
    lid = leader_id(team)
    members = [
        {
            "userId": m.get("userId"),
            "name": m.get("name") or f"{m.get('firstName', '')} {m.get('lastName', '')}".strip() or m.get("email", ""),
            "email": m.get("email", ""),
            "isLeader": m.get("userId") == lid,
        }
        for m in team.get("members", [])
    ]
    view = {
        "id": str(team["_id"]),
        "name": team_name(team),
        "leaderId": lid,
        "members": members,
    }
    if viewer_id and viewer_id == lid:
        view["requests"] = [
            {
                "id": r.get("requestId"),
                "userId": r.get("userId"),
                "name": r.get("name") or f"{r.get('firstName', '')} {r.get('lastName', '')}".strip() or r.get("email", ""),
                "email": r.get("email", ""),
            }
            for r in team.get("requests", [])
            if r.get("status", "pending") == "pending"
        ]
    return view


async def delete_team_and_work(team: dict) -> None:
    """Remove a team together with everything it submitted."""
    tid = str(team["_id"])
    await submissions.delete_many({"teamId": tid})
    await viva_sessions.delete_many({"teamId": tid})
    await teams.delete_one({"_id": team["_id"]})


# ---------------------------------------------------------------- scores

def _num(value):
    return round(float(value), 2) if isinstance(value, (int, float)) else None


def ai_score(sub: dict):
    """AI score out of 100, or None if the evaluation hasn't finished."""
    rid = sub.get("roundId")
    if rid == "ppt":
        return _num(((sub.get("aiResult") or {}).get("score") or {}).get("overall_score"))
    if rid == "repo":
        if sub.get("status") not in (None, "completed"):
            return None
        return _num((sub.get("evaluation") or {}).get("final_score"))
    if rid == "viva":
        res = sub.get("aiResult") or {}
        raw = res.get("vivaScore")
        if not isinstance(raw, (int, float)):
            return None
        # New records store a percentage; older ones stored the sum of 5 x /10.
        return _num(raw if "vivaRawScore" in res else raw * 2)
    return None


def final_score(sub: dict):
    """The organizer's score if they set one, otherwise the AI score."""
    manual = sub.get("score")
    return _num(manual) if isinstance(manual, (int, float)) else ai_score(sub)


def submission_view(sub: dict) -> dict:
    rid = sub.get("roundId")
    manual = sub.get("score")
    view = {
        "id": str(sub["_id"]),
        "roundId": rid,
        "teamId": sub.get("teamId"),
        "status": sub.get("status") or "completed",
        "error": sub.get("error"),
        "submittedAt": sub.get("submittedAt") or sub.get("completedAt"),
        "aiScore": ai_score(sub),
        "manualScore": _num(manual) if isinstance(manual, (int, float)) else None,
        "score": final_score(sub),
    }
    if rid == "ppt":
        res = sub.get("aiResult") or {}
        scores = res.get("score") or {}
        deck = res.get("deck_summary") or {}
        view.update(
            fileUrl=sub.get("fileUrl"),
            scoring=res.get("scoring"),
            breakdown=[] if res.get("scoring") else [
                {"label": "Clarity", "value": _num(scores.get("clarity_score"))},
                {"label": "Design", "value": _num(scores.get("design_score"))},
                {"label": "Story", "value": _num(scores.get("story_score"))},
                {"label": "Completeness", "value": _num(scores.get("completeness_score"))},
            ],
            feedback=res.get("mentor_summary") or res.get("final_feedback") or "",
            strengths=deck.get("strengths") or [],
            weaknesses=deck.get("weaknesses") or [],
            missing=deck.get("missing_critical_sections") or [],
        )
    elif rid == "repo":
        ev = sub.get("evaluation") or {}
        view.update(
            repo=sub.get("repo"),
            grade=(ev.get("rubric") or {}).get("grade"),
            scoring=ev.get("scoring"),
            risk=_num(ev.get("risk_score")),
            breakdown=[] if ev.get("scoring") else [
                {"label": "Logic", "value": _num(ev.get("logic"))},
                {"label": "Relevance", "value": _num(ev.get("relevance"))},
                {"label": "Style", "value": _num(ev.get("style"))},
                # Pylint only applies to Python projects; hidden when it didn't run.
                *([{"label": "Pylint (/10)", "value": _num(ev["pylint_score"])}]
                  if isinstance(ev.get("pylint_score"), (int, float)) else []),
                {"label": "Duplicated code %", "value": _num(ev.get("plagiarism"))},
                {"label": "Risk", "value": _num(ev.get("risk_score"))},
            ] if ev else [],
            language=ev.get("language") or (ev.get("structure") or {}).get("primary_language"),
            feedback=ev.get("mentor_summary_markdown") or "",
            suggestions=ev.get("rewrite_suggestions_markdown") or "",
            filesAnalyzed=ev.get("files_analyzed"),
            hasReport=bool(ev.get("report_pdf_base64")),
        )
    elif rid == "viva":
        res = sub.get("aiResult") or {}
        questions = sub.get("questions") or []
        answers = res.get("vivaAnswers") or []
        scores = res.get("vivaScores") or []
        notes = res.get("vivaFeedbacks") or []
        view.update(
            scoring=res.get("scoring"),
            pdfUrl=sub.get("pdfUrl"),
            repo=sub.get("repo"),
            takenBy=sub.get("takenBy"),
            feedback=res.get("vivaSummary") or "",
            answers=[
                {
                    "question": questions[i] if i < len(questions) else None,
                    "answer": a,
                    "score": scores[i] if i < len(scores) else None,
                    "feedback": notes[i] if i < len(notes) else "",
                }
                for i, a in enumerate(answers)
            ],
        )
    return view


async def leaderboard(event: dict) -> dict:
    """One row per team: final score per round and the overall average.

    A round a team hasn't completed counts as 0 in the overall score, so
    teams that skip a round can't outrank teams that did all of them.
    """
    event_id = str(event["_id"])
    round_ids = event_round_ids(event)
    team_docs = await teams.find({"eventId": event_id}).to_list(None)
    subs = await submissions.find({"eventId": event_id}).to_list(None)

    by_team: dict[str, dict] = {}
    for sub in subs:
        score = final_score(sub)
        if score is not None and sub.get("roundId") in round_ids:
            by_team.setdefault(str(sub.get("teamId")), {})[sub["roundId"]] = score

    rows = []
    for t in team_docs:
        scores = by_team.get(str(t["_id"]), {})
        total = round(sum(scores.values()) / len(round_ids), 2) if scores and round_ids else None
        rows.append({
            "teamId": str(t["_id"]),
            "teamName": team_name(t),
            "scores": {rid: scores.get(rid) for rid in round_ids},
            "total": total,
        })
    rows.sort(key=lambda r: (r["total"] is None, -(r["total"] or 0), r["teamName"].lower()))
    rank = 0
    for r in rows:
        if r["total"] is not None:
            rank += 1
            r["rank"] = rank
        else:
            r["rank"] = None
    return {
        "rounds": [{"id": rid, "label": ROUNDS[rid]} for rid in round_ids],
        "rows": rows,
    }


def utcnow() -> datetime:
    return datetime.utcnow()
