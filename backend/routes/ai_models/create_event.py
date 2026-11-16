"""Groq-powered helper that drafts the "new event" form from a rough description."""
import json
import os
import re
from datetime import date

from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException
from langchain_groq import ChatGroq
from pydantic import BaseModel

from middlewares.auth_required import organizer_required

load_dotenv()

router = APIRouter(tags=["AI Models"])
_llm = None


def get_llm():
    """Create the Groq client on first use so the app starts without GROQ_API_KEY."""
    global _llm
    if _llm is None:
        key = os.getenv("GROQ_API_KEY")
        if not key:
            raise HTTPException(503, "AI drafting is off: GROQ_API_KEY is not set in backend/.env.")
        _llm = ChatGroq(api_key=key, model=os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"))
    return _llm


class EventDetails(BaseModel):
    event_details: str


PROMPT = """You help a hackathon organizer fill in an event form.
Today is {today}. Organizer's notes:

{notes}

Return ONLY a JSON object with exactly these keys:
{{"name": "", "summary": "", "description": "", "date": "YYYY-MM-DD",
  "registrationDeadline": "YYYY-MM-DD", "prize": "", "maxTeams": 0,
  "minMembers": 0, "maxMembers": 0}}

Rules:
- Use facts from the notes; only invent what is missing, and keep it plausible.
- summary: one sentence.
- description: 100-180 words of plain text (no markdown), covering the goal, who can take part, and what teams submit.
- date and registrationDeadline in the future, deadline on or before date.
- prize: short text such as "50,000 INR".
- Numbers must be integers, minMembers <= maxMembers."""


def _extract_json(text: str) -> dict:
    match = re.search(r"\{.*\}", text or "", re.S)
    if not match:
        raise ValueError("no JSON object in reply")
    return json.loads(match.group(0))


@router.post("/create-event-ai")
async def create_event_ai(data: EventDetails, user=Depends(organizer_required)):
    notes = data.event_details.strip()
    if not notes:
        raise HTTPException(400, "Describe the event first.")
    prompt = PROMPT.format(today=date.today().isoformat(), notes=notes)
    for _ in range(2):  # one retry if the model returns malformed JSON
        reply = (await get_llm().ainvoke(prompt)).content
        try:
            return {"event": _extract_json(reply)}
        except (ValueError, json.JSONDecodeError):
            continue
    raise HTTPException(502, "The AI reply couldn't be read. Try again.")
