"""Organizer routes: create and manage your own events."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from middlewares.auth_required import organizer_required
from utils.common import (
    ROUNDS,
    delete_team_and_work,
    event_view,
    events,
    get_own_event,
    get_team,
    leaderboard,
    oid,
    submission_view,
    submissions,
    team_name,
    team_view,
    teams,
    utcnow,
    viva_sessions,
)

router = APIRouter()


class RoundIn(BaseModel):
    id: str
    description: str = ""


class EventIn(BaseModel):
    name: str
    summary: str = ""
    description: str = ""
    date: str
    registrationDeadline: str
    prize: str = ""
    maxTeams: int
    minMembers: int = 1
    maxMembers: int
    rounds: list[RoundIn]


class ScoreIn(BaseModel):
    score: float | None = None  # None clears the override and restores the AI score


def _parse_day(value: str, label: str) -> date:
    try:
        return date.fromisoformat(value[:10])
    except (TypeError, ValueError):
        raise HTTPException(400, f"{label} must be a date (YYYY-MM-DD).")


@router.post("/events")
async def create_event(body: EventIn, user=Depends(organizer_required)):
    if not body.name.strip():
        raise HTTPException(400, "Event name is required.")
    event_day = _parse_day(body.date, "Event date")
    deadline = _parse_day(body.registrationDeadline, "Registration deadline")
    if deadline > event_day:
        raise HTTPException(400, "Registration must close on or before the event date.")
    if body.maxTeams < 1:
        raise HTTPException(400, "Allow at least one team.")
    if body.minMembers < 1 or body.maxMembers < body.minMembers:
        raise HTTPException(400, "Team size: minimum must be at least 1 and not above the maximum.")

    rounds, seen = [], set()
    for r in body.rounds:
        if r.id in ROUNDS and r.id not in seen:
            seen.add(r.id)
            rounds.append({"id": r.id, "description": r.description.strip()})
    if not rounds:
        raise HTTPException(400, "Pick at least one round.")

    doc = {
        "name": body.name.strip(),
        "summary": body.summary.strip(),
        "description": body.description.strip(),
        "date": event_day.isoformat(),
        "registrationDeadline": deadline.isoformat(),
        "prize": body.prize.strip(),
        "maxTeams": body.maxTeams,
        "minMembers": body.minMembers,
        "maxMembers": body.maxMembers,
        "rounds": rounds,
        "organizerId": oid(user["id"]),
        "createdAt": utcnow(),
    }
    res = await events.insert_one(doc)
    doc["_id"] = res.inserted_id
    return event_view(doc, team_count=0)


@router.get("/events")
async def my_events(user=Depends(organizer_required)):
    docs = await events.find({"organizerId": oid(user["id"])}).sort("date", -1).to_list(None)
    out = []
    for e in docs:
        eid = str(e["_id"])
        view = event_view(e, team_count=await teams.count_documents({"eventId": eid}))
        view["submissionCount"] = await submissions.count_documents({"eventId": eid})
        out.append(view)
    return out


@router.get("/events/{event_id}")
async def get_event(event_id: str, user=Depends(organizer_required)):
    event = await get_own_event(event_id, user)
    return event_view(event, team_count=await teams.count_documents({"eventId": event_id}))


@router.delete("/events/{event_id}")
async def delete_event(event_id: str, user=Depends(organizer_required)):
    event = await get_own_event(event_id, user)
    await submissions.delete_many({"eventId": event_id})
    await viva_sessions.delete_many({"eventId": event_id})
    await teams.delete_many({"eventId": event_id})
    await events.delete_one({"_id": event["_id"]})
    return {"deleted": True}


@router.get("/events/{event_id}/teams")
async def event_teams(event_id: str, user=Depends(organizer_required)):
    await get_own_event(event_id, user)
    docs = await teams.find({"eventId": event_id}).sort("createdAt", 1).to_list(None)
    return [team_view(t) for t in docs]


@router.delete("/events/{event_id}/teams/{team_id}")
async def remove_team(event_id: str, team_id: str, user=Depends(organizer_required)):
    await get_own_event(event_id, user)
    team = await get_team(event_id, team_id)
    await delete_team_and_work(team)
    return {"deleted": True}


@router.get("/events/{event_id}/submissions")
async def event_submissions(event_id: str, user=Depends(organizer_required)):
    await get_own_event(event_id, user)
    names = {str(t["_id"]): team_name(t) for t in await teams.find({"eventId": event_id}).to_list(None)}
    subs = await submissions.find({"eventId": event_id}).sort("submittedAt", -1).to_list(None)
    out = []
    for s in subs:
        if str(s.get("teamId")) not in names:
            continue  # team was deleted
        view = submission_view(s)
        view["teamName"] = names[str(s["teamId"])]
        out.append(view)
    return out


@router.patch("/events/{event_id}/submissions/{submission_id}")
async def set_score(event_id: str, submission_id: str, body: ScoreIn, user=Depends(organizer_required)):
    await get_own_event(event_id, user)
    if body.score is not None and not 0 <= body.score <= 100:
        raise HTTPException(400, "Score must be between 0 and 100.")
    sub = await submissions.find_one({"_id": oid(submission_id, "submission id"), "eventId": event_id})
    if not sub:
        raise HTTPException(404, "Submission not found.")
    if body.score is None:
        await submissions.update_one({"_id": sub["_id"]}, {"$unset": {"score": ""}})
        sub.pop("score", None)
    else:
        await submissions.update_one({"_id": sub["_id"]}, {"$set": {"score": body.score}})
        sub["score"] = body.score
    return submission_view(sub)


@router.get("/events/{event_id}/leaderboard")
async def event_leaderboard(event_id: str, user=Depends(organizer_required)):
    return await leaderboard(await get_own_event(event_id, user))
