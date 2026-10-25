"""Participant routes: browse events."""
from fastapi import APIRouter, Depends

from middlewares.auth_required import auth_required
from utils.common import event_view, events, get_event, teams

router = APIRouter()


@router.get("/events")
async def all_events(user=Depends(auth_required)):
    docs = await events.find({}).sort("date", -1).to_list(None)
    mine = {
        t["eventId"]
        for t in await teams.find({"members.userId": user["id"]}, {"eventId": 1}).to_list(None)
    }
    out = []
    for e in docs:
        eid = str(e["_id"])
        view = event_view(e, team_count=await teams.count_documents({"eventId": eid}))
        view["registered"] = eid in mine
        out.append(view)
    return out


@router.get("/events/{event_id}")
async def one_event(event_id: str, user=Depends(auth_required)):
    event = await get_event(event_id)
    return event_view(event, team_count=await teams.count_documents({"eventId": event_id}))
