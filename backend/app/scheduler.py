"""Background loops. Each one runs in a worker thread with its own DB session and can never crash the server.

  delivery   every 30 s     send queued email / Telegram / webhook messages
  sweep      every 30 min   Escalation Agent + Chaser Agent
  digest     every 10 min   Digest Agent (sends once per person per day, at the configured hour)
  inbox      every 5 min    Attendance Watch Agent picks up files dropped in data/inbox/attendance
  feeds      every 6 h      Event Discovery Agent reads EVENT_FEEDS calendars (only when configured)
"""
import asyncio
import logging
from typing import Callable

from . import agents, attendance_sync, chaser, config, digest, discovery
from .db import SessionLocal

log = logging.getLogger("flowai.scheduler")


def _job_delivery(db):
    from .automation_api import deliver
    return deliver(db)


def _job_sweep(db):
    return agents.run_escalation_sweep(db, log_idle=False) + chaser.run_chaser_sweep(db)


def _job_digest(db):
    return digest.run_daily_digest(db)


def _job_inbox(db):
    return attendance_sync.watch_inbox(db)


def _job_feeds(db):
    return discovery.poll_feeds(db)


def _run_once(job: Callable):
    with SessionLocal() as db:
        job(db)
        db.commit()


async def _loop(name: str, seconds: int, job: Callable):
    while True:
        await asyncio.sleep(seconds)
        try:
            await asyncio.to_thread(_run_once, job)
        except Exception:                      # keep the loop alive whatever happens
            log.exception("background job %s failed", name)


def start():
    loops = [("delivery", 30, _job_delivery), ("sweep", 1800, _job_sweep), ("digest", 600, _job_digest),
             ("inbox", 300, _job_inbox)]
    if config.EVENT_FEEDS:
        loops.append(("feeds", 6 * 3600, _job_feeds))
    return [asyncio.create_task(_loop(*l)) for l in loops]
