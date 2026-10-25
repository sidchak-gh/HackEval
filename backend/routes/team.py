"""Participant team management, PPT / repo submissions, leaderboard."""
import asyncio
import base64
import io
import re
from datetime import timedelta

import cloudinary.uploader
from bson import ObjectId
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from middlewares.auth_required import auth_required, participant_required
from utils.queue import enqueue
from utils.common import (
    delete_team_and_work,
    get_event,
    get_team,
    get_user_doc,
    leader_id,
    leaderboard,
    member_entry,
    oid,
    registration_open,
    require_round,
    submission_view,
    submissions,
    team_of,
    team_view,
    teams,
    utcnow,
)

router = APIRouter()

# An evaluation still "processing" after this long was lost (e.g. the worker
# crashed) and no longer blocks a new submission. Generous, because a job can
# wait in the queue behind other teams' submissions.
STALE_AFTER = timedelta(hours=2)


class TeamIn(BaseModel):
    teamName: str


class RepoIn(BaseModel):
    repo: str


# ---------------------------------------------------------------- helpers

async def _require_my_team(event_id: str, user: dict) -> dict:
    team = await team_of(event_id, user["id"])
    if not team:
        raise HTTPException(400, "Join or create a team first.")
    return team


def _require_leader(team: dict, user: dict) -> None:
    if leader_id(team) != user["id"]:
        raise HTTPException(403, "Only the team leader can do this.")


async def _cancel_pending_requests(event_id: str, user_id: str) -> None:
    await teams.update_many(
        {"eventId": event_id},
        {"$pull": {"requests": {"userId": user_id}}},
    )


async def _claim_round(event_id: str, team: dict, round_id: str, fields: dict) -> dict:
    """Reserve a team's submission slot for a round, or explain why it's taken."""
    tid = str(team["_id"])
    existing = await submissions.find_one({"eventId": event_id, "teamId": tid, "roundId": round_id})
    if existing:
        stale = (
            existing.get("status") == "processing"
            and existing.get("submittedAt")
            and utcnow() - existing["submittedAt"] > STALE_AFTER
        )
        if existing.get("status") == "error" or stale:
            await submissions.delete_one({"_id": existing["_id"]})
        elif existing.get("status") == "processing":
            raise HTTPException(409, "Your team's submission for this round is still being evaluated.")
        else:
            raise HTTPException(400, "Your team has already submitted this round.")
    doc = {
        "eventId": event_id,
        "teamId": tid,
        "roundId": round_id,
        "status": "processing",
        "submittedAt": utcnow(),
        **fields,
    }
    res = await submissions.insert_one(doc)
    doc["_id"] = res.inserted_id
    return doc


# ---------------------------------------------------------------- teams

@router.get("/events/{event_id}/my-team")
async def my_team(event_id: str, user=Depends(auth_required)):
    team = await team_of(event_id, user["id"])
    if team:
        return {"team": team_view(team, viewer_id=user["id"]), "pendingRequestTeamId": None}
    pending = await teams.find_one(
        {"eventId": event_id, "requests": {"$elemMatch": {"userId": user["id"], "status": "pending"}}},
        {"_id": 1},
    )
    return {"team": None, "pendingRequestTeamId": str(pending["_id"]) if pending else None}


@router.get("/events/{event_id}/teams/open")
async def open_teams(event_id: str, user=Depends(auth_required)):
    event = await get_event(event_id)
    max_members = int(event.get("maxMembers", 1))
    docs = await teams.find({"eventId": event_id}).sort("createdAt", 1).to_list(None)
    out = []
    for t in docs:
        if len(t.get("members", [])) < max_members:
            v = team_view(t)
            v["spotsLeft"] = max_members - len(t.get("members", []))
            out.append(v)
    return out


@router.post("/events/{event_id}/teams")
async def create_team(event_id: str, body: TeamIn, user=Depends(participant_required)):
    event = await get_event(event_id)
    name = body.teamName.strip()
    if not name:
        raise HTTPException(400, "Team name is required.")
    if not registration_open(event):
        raise HTTPException(400, "Registration for this event has closed.")
    if await team_of(event_id, user["id"]):
        raise HTTPException(400, "You are already in a team for this event.")
    if await teams.count_documents({"eventId": event_id}) >= int(event.get("maxTeams", 0)):
        raise HTTPException(400, "This event already has the maximum number of teams.")
    if await teams.find_one({"eventId": event_id, "teamName": {"$regex": f"^{re.escape(name)}$", "$options": "i"}}):
        raise HTTPException(400, "A team with this name already exists in this event.")

    user_doc = await get_user_doc(user)
    await _cancel_pending_requests(event_id, user["id"])
    doc = {
        "eventId": event_id,
        "teamName": name,
        "leaderId": user["id"],
        "members": [member_entry(user_doc)],
        "requests": [],
        "createdAt": utcnow(),
    }
    res = await teams.insert_one(doc)
    doc["_id"] = res.inserted_id
    return team_view(doc, viewer_id=user["id"])


@router.post("/events/{event_id}/teams/{team_id}/requests")
async def request_to_join(event_id: str, team_id: str, user=Depends(participant_required)):
    event = await get_event(event_id)
    team = await get_team(event_id, team_id)
    if not registration_open(event):
        raise HTTPException(400, "Registration for this event has closed.")
    if await team_of(event_id, user["id"]):
        raise HTTPException(400, "You are already in a team for this event.")
    if len(team.get("members", [])) >= int(event.get("maxMembers", 1)):
        raise HTTPException(400, "This team is full.")
    if await teams.find_one({"eventId": event_id, "requests": {"$elemMatch": {"userId": user["id"], "status": "pending"}}}):
        raise HTTPException(400, "You already have a pending request. Cancel it first.")

    user_doc = await get_user_doc(user)
    req = {**member_entry(user_doc), "requestId": str(ObjectId()), "status": "pending", "createdAt": utcnow()}
    await teams.update_one({"_id": team["_id"]}, {"$push": {"requests": req}})
    return {"sent": True}


@router.delete("/events/{event_id}/requests/mine")
async def cancel_my_request(event_id: str, user=Depends(auth_required)):
    await _cancel_pending_requests(event_id, user["id"])
    return {"cancelled": True}


@router.post("/events/{event_id}/teams/{team_id}/requests/{request_id}/accept")
async def accept_request(event_id: str, team_id: str, request_id: str, user=Depends(auth_required)):
    event = await get_event(event_id)
    team = await get_team(event_id, team_id)
    _require_leader(team, user)
    req = next((r for r in team.get("requests", []) if r.get("requestId") == request_id), None)
    if not req:
        raise HTTPException(404, "Request not found.")
    if len(team.get("members", [])) >= int(event.get("maxMembers", 1)):
        raise HTTPException(400, "Your team is full.")
    if await team_of(event_id, req["userId"]):
        await teams.update_one({"_id": team["_id"]}, {"$pull": {"requests": {"requestId": request_id}}})
        raise HTTPException(400, "This person has already joined another team.")

    member = {k: req.get(k, "") for k in ("userId", "name", "firstName", "lastName", "email")}
    await teams.update_one(
        {"_id": team["_id"]},
        {"$push": {"members": member}, "$pull": {"requests": {"requestId": request_id}}},
    )
    await _cancel_pending_requests(event_id, req["userId"])
    return team_view(await teams.find_one({"_id": team["_id"]}), viewer_id=user["id"])


@router.post("/events/{event_id}/teams/{team_id}/requests/{request_id}/reject")
async def reject_request(event_id: str, team_id: str, request_id: str, user=Depends(auth_required)):
    team = await get_team(event_id, team_id)
    _require_leader(team, user)
    await teams.update_one({"_id": team["_id"]}, {"$pull": {"requests": {"requestId": request_id}}})
    return team_view(await teams.find_one({"_id": team["_id"]}), viewer_id=user["id"])


@router.post("/events/{event_id}/teams/{team_id}/members/{member_id}/remove")
async def remove_member(event_id: str, team_id: str, member_id: str, user=Depends(auth_required)):
    team = await get_team(event_id, team_id)
    _require_leader(team, user)
    if member_id == user["id"]:
        raise HTTPException(400, "The leader can't remove themselves. Delete the team instead.")
    await teams.update_one({"_id": team["_id"]}, {"$pull": {"members": {"userId": member_id}}})
    return team_view(await teams.find_one({"_id": team["_id"]}), viewer_id=user["id"])


@router.post("/events/{event_id}/teams/{team_id}/leave")
async def leave_team(event_id: str, team_id: str, user=Depends(auth_required)):
    team = await get_team(event_id, team_id)
    if leader_id(team) == user["id"]:
        raise HTTPException(400, "The leader can't leave. Delete the team instead.")
    await teams.update_one({"_id": team["_id"]}, {"$pull": {"members": {"userId": user["id"]}}})
    return {"left": True}


@router.delete("/events/{event_id}/teams/{team_id}")
async def delete_team(event_id: str, team_id: str, user=Depends(auth_required)):
    team = await get_team(event_id, team_id)
    _require_leader(team, user)
    await delete_team_and_work(team)
    return {"deleted": True}


# ---------------------------------------------------------------- submissions

@router.get("/events/{event_id}/my-submissions")
async def my_submissions(event_id: str, user=Depends(auth_required)):
    team = await team_of(event_id, user["id"])
    if not team:
        return {}
    subs = await submissions.find({"eventId": event_id, "teamId": str(team["_id"])}).to_list(None)
    return {s["roundId"]: submission_view(s) for s in subs}


MAX_DECK_SLIDES = 10  # each slide is one Gemini call; keeps decks inside the free-tier quota


def _count_slides(fileobj) -> int:
    from pptx import Presentation

    try:
        count = len(Presentation(fileobj).slides)
    except Exception as exc:
        raise HTTPException(400, "Couldn't open this file as a PowerPoint deck. Save it as .pptx and try again.") from exc
    finally:
        fileobj.seek(0)
    return count


@router.post("/events/{event_id}/submit/ppt")
async def submit_ppt(event_id: str, file: UploadFile = File(...), user=Depends(participant_required)):
    """Upload the deck, then queue its evaluation. Returns at once with status "processing"."""
    event = await get_event(event_id)
    require_round(event, "ppt")
    team = await _require_my_team(event_id, user)
    if not (file.filename or "").lower().endswith(".pptx"):
        raise HTTPException(400, "Upload a PowerPoint file (.pptx).")
    slide_count = await asyncio.to_thread(_count_slides, file.file)
    if slide_count > MAX_DECK_SLIDES:
        raise HTTPException(
            400, f"Your deck has {slide_count} slides. The limit is {MAX_DECK_SLIDES}: trim it and upload again."
        )
    if slide_count == 0:
        raise HTTPException(400, "This deck has no slides.")

    sub = await _claim_round(event_id, team, "ppt", {"submittedBy": user["id"]})
    try:
        upload = await asyncio.to_thread(
            cloudinary.uploader.upload, file.file, resource_type="raw",
            public_id=f"hackeval/{event_id}/{sub['_id']}.pptx",
        )
    except Exception as exc:
        await submissions.delete_one({"_id": sub["_id"]})
        raise HTTPException(502, "Couldn't upload the deck. Nothing was saved; try again.") from exc

    sub["fileUrl"] = upload.get("secure_url")
    await submissions.update_one({"_id": sub["_id"]}, {"$set": {"fileUrl": sub["fileUrl"]}})
    await enqueue("ppt", str(sub["_id"]))
    return submission_view(sub)


@router.post("/events/{event_id}/submit/repo")
async def submit_repo(event_id: str, body: RepoIn, user=Depends(participant_required)):
    """Queue the repository's evaluation. Returns at once with status "processing"."""
    event = await get_event(event_id)
    require_round(event, "repo")
    team = await _require_my_team(event_id, user)
    repo_url = body.repo.strip().removesuffix("/")
    if not repo_url.startswith(("https://", "http://")):
        raise HTTPException(400, "Enter the repository's https:// URL, e.g. https://github.com/user/project")

    sub = await _claim_round(event_id, team, "repo", {"repo": repo_url, "submittedBy": user["id"]})
    await enqueue("repo", str(sub["_id"]))
    return submission_view(sub)


@router.get("/submissions/{submission_id}/report")
async def repo_report(submission_id: str, user=Depends(auth_required)):
    sub = await submissions.find_one({"_id": oid(submission_id, "submission id")})
    if not sub:
        raise HTTPException(404, "Submission not found.")
    event = await get_event(sub["eventId"])
    team = await team_of(sub["eventId"], user["id"])
    is_member = team and str(team["_id"]) == str(sub.get("teamId"))
    if not is_member and str(event.get("organizerId")) != user["id"]:
        raise HTTPException(404, "Submission not found.")
    pdf_b64 = (sub.get("evaluation") or {}).get("report_pdf_base64")
    if not pdf_b64:
        raise HTTPException(404, "No report for this submission.")
    return StreamingResponse(
        io.BytesIO(base64.b64decode(pdf_b64)),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="code-report-{submission_id}.pdf"'},
    )


@router.get("/events/{event_id}/leaderboard")
async def event_leaderboard(event_id: str, user=Depends(auth_required)):
    return await leaderboard(await get_event(event_id))
