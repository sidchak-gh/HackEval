"""
HackEval: AI Powered Hackathon Evaluation Platform. Backend API.

Run with:
    uvicorn app:app --reload --port 8000
"""
import logging
import os

# Load backend/.env before anything else, so every module (including the
# Cloudinary SDK, which reads CLOUDINARY_URL on import) sees the settings.
from dotenv import load_dotenv

load_dotenv()

import openai
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from routes.ai_models.create_event import router as ai_router
from routes.auth import router as auth_router
from routes.dashboard import router as organizer_router
from routes.developer import router as participant_router
from routes.interview import router as interview_router
from routes.team import router as team_router
from utils.llm import ai_error_message

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")

app = FastAPI(
    title="HackEval API",
    description="HackEval: AI Powered Hackathon Evaluation Platform",
    version="1.0.0",
)

# Comma-separated list of frontend origins allowed to call the API.
origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(openai.APIError)
async def ai_error(request: Request, exc: openai.APIError):
    """AI provider failures (rate limits, bad key...) as a readable message, not a 500."""
    status = 429 if isinstance(exc, openai.RateLimitError) else 502
    return JSONResponse(status_code=status, content={"detail": ai_error_message(exc)})


app.include_router(auth_router, prefix="/api/auth", tags=["Auth"])
app.include_router(organizer_router, prefix="/api/org", tags=["Organizer"])
app.include_router(participant_router, prefix="/api/dev", tags=["Participant"])
app.include_router(team_router, prefix="/api/team", tags=["Teams & submissions"])
app.include_router(interview_router, prefix="/api/interview", tags=["Viva"])
app.include_router(ai_router, prefix="/api/ai-models", tags=["AI drafting"])


@app.get("/api/health", tags=["Health"])
async def health():
    """Also reports how evaluations run: "celery" (with Redis reachable?) or "in-process"."""
    from utils.queue import redis_reachable, using_celery

    info = {"status": "ok", "app": "HackEval", "evaluations": "celery" if using_celery() else "in-process"}
    if using_celery():
        info["redis"] = "up" if await redis_reachable() else "down"
    return info


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
