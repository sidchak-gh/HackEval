"""Celery app for HackEval's background evaluations.

Start a worker (from backend/, with the venv active):
    celery -A celery_app worker --loglevel=info --pool=solo      (Windows)
    celery -A celery_app worker --loglevel=info                  (macOS / Linux)

Needs REDIS_URL in backend/.env, e.g. redis://localhost:6379/0
"""
import os
import sys

from celery import Celery
from dotenv import load_dotenv

# The celery command only puts backend/ on the import path while it loads this
# file, then removes it; the tasks need it to import the app's modules
# (utils, graph, config...), so add it permanently.
BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.append(BACKEND_DIR)

load_dotenv(os.path.join(BACKEND_DIR, ".env"))

REDIS_URL = os.getenv("REDIS_URL", "").strip()

celery_app = Celery(
    "hackeval",
    broker=REDIS_URL or "redis://localhost:6379/0",
    include=["tasks.evaluations"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_ignore_result=True,          # results are written to MongoDB, not Redis
    task_acks_late=True,              # a job is re-queued if the worker dies mid-way
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,     # take one job at a time
    task_soft_time_limit=15 * 60,
    task_time_limit=16 * 60,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 20 * 60},
)
