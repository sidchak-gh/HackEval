# HackEval: AI Powered Hackathon Evaluation Platform

HackEval runs the judging side of a hackathon. Organizers create an event and choose its rounds. Teams register and submit. Every submission is scored and given written feedback automatically, and organizers can override any score. Both sides see the same live leaderboard.

## What it does

**Organizers**
- Create an event (name, dates, prize, team limits, rounds), or let AI draft the form from a few notes
- See every team and its members, and remove a team
- Open any submission to read the AI feedback, and set their own score (0–100) in place of the AI's
- Follow the leaderboard; delete the event when it's over

**Participants**
- Browse events, create a team or ask to join one (the team leader accepts or declines)
- Submit each round the event uses and read the feedback
- Follow the leaderboard

## Rounds

| Round | Team submits | How it's scored |
|---|---|---|
| Pitch deck | A `.pptx` file, up to 10 slides | **60% measured from the file:** words per slide, readability, font sizes, font/colour consistency, visuals, slide titles and key sections (problem, solution, market, competition, business model, tech, demo, impact, team, roadmap). **40% AI:** one Gemini call for the whole deck rates storytelling, clarity and relevance and writes slide-by-slide feedback. |
| Code repository | A public Git repository URL | **75% measured by tools:** duplicated code (jscpd), complexity and function length (lizard, 20+ languages), Python lint (ruff), README quality, dependency file, tests, CI, Docker, and commit history (commits during the event, number of commits, contributors; projects built before the event are flagged). **25% AI:** one Gemini call reviews 8 key source files for logic, relevance and style. Includes a written review, suggested changes and a PDF report. |
| AI viva | Nothing to upload, just 5 spoken answers | Gemini writes 5 questions from the README of the team's repository. Answers are transcribed locally with Whisper while the next question is shown. **50% measured:** answer length and speaking time, pace and pauses, and how many of the README's own terms come up in the answers. **50% AI:** one Gemini call marks each answer out of 10 (the introduction only on clarity) and writes a summary. |

All scores are out of 100. A team's overall score is the average over all of the event's rounds, and a round that hasn't been scored counts as 0. Every result shows which part was measured and which part came from AI. If an organizer sets a score, it replaces the automatic score everywhere.

## Tech stack

- **Frontend:** React 19, Vite, Tailwind CSS 4, React Router
- **Backend:** FastAPI, Motor (async MongoDB), JWT auth (python-jose, bcrypt)
- **AI:** Gemini (`gemini-3.5-flash-lite` through the OpenAI-compatible API) for scoring and feedback; Groq (`openai/gpt-oss-20b`) for drafting events; OpenAI Whisper running locally for speech-to-text
- **Storage:** MongoDB Atlas (data), Cloudinary (uploaded decks and PDFs)
- **Background jobs:** Celery with Redis for deck and repository evaluations

## Getting started

### Prerequisites

- Python **3.12** (torch and Whisper may not install on newer versions)
- Node.js 18+ and npm
- Git and **ffmpeg** on your PATH (Whisper needs ffmpeg)
- `npm install -g jscpd` (duplicated-code check)
- Docker Desktop, to run Redis (optional, see below)

### Accounts (all have free tiers)

| Service | Used for | Where to get the key |
|---|---|---|
| MongoDB Atlas | Database | Atlas → Connect → Drivers → connection string (allow your IP under Network Access) |
| Gemini | Scoring and feedback | https://aistudio.google.com/apikey |
| Groq | "Draft with AI" on the new-event form (optional) | https://console.groq.com/keys |
| Cloudinary | Storing uploaded decks and PDFs | Dashboard → API environment variable |

### Backend

```bash
cd backend
py -3.12 -m venv venv            # macOS/Linux: python3.12 -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env           # macOS/Linux: cp .env.example .env, then fill it in
uvicorn app:app --reload --port 8000
```

API docs: http://localhost:8000/docs

### Redis and the Celery worker

Deck and repository evaluations run as background jobs. The API saves the submission as "processing", hands the job to a Celery worker through Redis, and returns at once. The page polls until the result is ready.

1. Start Redis once (Docker Desktop must be running; it restarts with Docker):

   ```bash
   docker run -d --name hackeval-redis -p 6379:6379 --restart unless-stopped redis:7-alpine
   ```

2. Set `REDIS_URL=redis://localhost:6379/0` in `backend/.env`.
3. In a second terminal, start the worker (with the venv activated, from `backend/`):

   ```bash
   celery -A celery_app worker --loglevel=info --pool=solo   # macOS/Linux can drop --pool=solo
   ```

Check http://localhost:8000/api/health: it should show `"evaluations": "celery"` and `"redis": "up"`.

**Without Redis:** leave `REDIS_URL` empty and skip the worker. Evaluations then run inside the API process in the background. This is fine for local use, but a job in progress is lost if the API restarts.

### Frontend

```bash
cd frontend
npm install
copy .env.example .env           # macOS/Linux: cp .env.example .env
npm run dev
```

Open http://localhost:5173, create an organizer account, and create an event. Then use a second browser (or a private window) to sign up as a participant.

### Environment variables (`backend/.env`)

| Variable | Required | Purpose |
|---|---|---|
| `MONGODB_URI` | yes | MongoDB connection string |
| `MONGODB_DB` | no | Database name (default `hackeval`) |
| `GEMINI_API_KEY` | yes | Gemini key |
| `GEMINI_MODEL` | no | Default `gemini-3.5-flash-lite` (the free tier of `gemini-3.5-flash` allows only 20 requests a day) |
| `GEMINI_FALLBACK_MODELS` | no | Backup models, comma-separated (default `gemini-3.1-flash-lite`). Used when the main model is out of quota, rate limited or overloaded. Each model has its own free-tier limits, so this roughly doubles capacity |
| `GROQ_API_KEY` | no | Turns on "Draft with AI" |
| `GROQ_MODEL` | no | Default `openai/gpt-oss-20b` |
| `CLOUDINARY_URL` | yes | `cloudinary://key:secret@cloud_name` |
| `JWT_SECRET` | yes | Long random string used to sign login tokens |
| `REDIS_URL` | no | Redis for the Celery worker, e.g. `redis://localhost:6379/0`. Empty = evaluations run inside the API |
| `CORS_ORIGINS` | no | Allowed frontend origins, comma-separated (default `http://localhost:5173`) |

`frontend/.env` has one variable: `VITE_API_URL` (default `http://localhost:8000/api`).

### Notes

- Submitting returns at once and the result shows up when it's ready. If an evaluation fails (for example, a private repository), the team sees the reason and can submit again. A deck takes about 1–3 minutes depending on slide count (slides are sent one at a time to stay inside Gemini's free-tier rate limit), and a repository takes about 1–3 minutes.
- The first viva answer takes longer because Whisper downloads its model (~460 MB) the first time.
- On the free tier (15 requests a minute and 500 a day per model), one team doing all three rounds uses about 30 requests, so the main model plus one backup covers roughly 30 teams a day. Check usage in AI Studio → Rate limit, or set up billing for bigger events.
- If Google or Groq retire a model, change `GEMINI_MODEL` / `GROQ_MODEL` in `.env`.

## Project structure

```
backend/
  app.py                     FastAPI app and router registration
  celery_app.py              Celery app (Redis broker)
  tasks/evaluations.py       Celery task that runs an evaluation
  config/db.py               MongoDB connection
  controllers/auth.py        Password hashing, JWT
  middlewares/auth_required.py  Login and role checks
  routes/
    auth.py                  Sign up, log in, current user
    dashboard.py             Organizer: events, teams, submissions, score overrides
    developer.py             Participant: browse events
    team.py                  Teams, join requests, deck/repo submissions, leaderboard
    interview.py             AI viva (Whisper + Gemini)
    ai_models/create_event.py  Groq event drafting
  graph/
    ppt_evaluator.py         Deck: measured checks + one AI review
    repo_measures.py         Repository: tool checks, commit history + one AI review
    github.py                Cloning, file selection, written review, PDF report
  utils/
    common.py                Shared event/team/score logic
    evaluations.py           Runs a deck/repo evaluation and saves the result
    queue.py                 Sends jobs to Celery, or runs them in-process without Redis
    llm.py                   Gemini client
    readme.py                Fetches a repository's README for the viva
    viva_measures.py         Viva: measured answer checks
    scoring.py               Combines measured checks and AI into one score
frontend/src/
  App.jsx, main.jsx          Routes and app entry
  lib/                       Auth state, data fetching, formatting
  ui/                        Layout and UI components
  views/                     Pages (landing, auth, participant/, organizer/, shared/)
  utils/api.js               API client
```

## 👥 Team & Contributions

<table>
<tr>
<td align="center" width="50%">

### Siddharth Chakraborty
**ID:** `2319636` · **[@sidchak-gh](https://github.com/sidchak-gh)**

**Project Lead & Backend Core**

Architected the FastAPI backend, MongoDB database layer, JWT authentication, and core organizer/participant API routes along with project configuration and deployment setup.

**Key Systems:**
- FastAPI App & Core Routes (`app.py`, `auth.py`, `dashboard.py`, `team.py`)
- MongoDB Connection & Auth Middleware
- Interview / Viva API Endpoints
- Project Setup & Deployment Config

</td>
<td align="center" width="50%">

### Ashutosh Bisht
**ID:** `2318541` · **[@Floackit](https://github.com/Floackit)**

**AI Evaluation & Async Pipeline**

Built the automated evaluation pipeline covering GitHub repository metrics, PPT deck analysis, LLM scoring, Celery/Redis background job execution, and viva assessment measures.

**Key Systems:**
- Repository & PPT Evaluators (`graph/`)
- Celery Worker & Task Queue (`celery_app.py`, `tasks/`)
- LLM & Scoring Utilities (`utils/llm.py`, `scoring.py`)
- Viva Scoring Measures (`viva_measures.py`)

</td>
</tr>
<tr>
<td align="center" width="50%">

### Aksh Kothiyal
**ID:** `2318264`

**Frontend Architecture & UI**

Designed and built the React 19 + Vite frontend including shared layout components, organizer event management, participant team/submission flows, AI viva UI, and live leaderboards.

**Key Systems:**
- React + Vite App & API Client
- Shared UI Kit, Auth & Data Hooks
- Organizer & Participant Dashboards
- Viva Interface & Live Leaderboard

</td>
<td align="center" width="50%">

### Akshay Purohit
**ID:** `2318290` · **[@akshaypurohit04](https://github.com/akshaypurohit04)**

**System Integration, QA & Documentation**

Coordinated end-to-end integration across backend evaluation flows and frontend views, testing rubric edge cases, environment setup verification, and project documentation.

**Key Systems:**
- End-to-End Flow Testing & QA
- Rubric & Scoring Validation
- Environment & Setup Verification
- Project Documentation

</td>
</tr>
</table>

