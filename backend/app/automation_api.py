"""HTTP endpoints for the automation layer: settings, metrics, channels, calendar, discovery, assistant."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import date, datetime, timedelta
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import (assistant, attendance_sync, autopilot, calendar_ics, channels, config, digest, discovery,
               settings_store)
from .agents import Step, log_step
from .db import get_db
from .models import (AuditLog, ChannelLink, Hackathon, InstitutionalRequest, Outbox, Team, TeamMember, User)
from .notify import notify
from .security import current_user, require

router = APIRouter()
TARGET_PCT = 95


# ------------------------------------------------------------------ settings
class SettingsIn(BaseModel):
    autopilot: Optional[str] = None
    purchase_auto_limit: Optional[float] = None
    sick_leave_auto_days: Optional[int] = None
    digest_hour_utc: Optional[int] = None


@router.get("/automation/settings")
def get_settings(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return settings_store.all_settings(db)


@router.put("/automation/settings")
def put_settings(body: SettingsIn, u: User = Depends(require("hod")), db: Session = Depends(get_db)):
    changed = []
    for k, v in body.model_dump(exclude_none=True).items():
        try:
            settings_store.set_value(db, k, v)
        except ValueError as e:
            db.rollback()
            raise HTTPException(400, str(e))
        changed.append(f"{k}={v}")
    if changed:
        db.add(AuditLog(actor_id=u.id, actor_name=u.name, agent_name=autopilot.AGENT,
                        action="Automation settings changed", entity_type="system", details=", ".join(changed)))
    db.commit()
    return settings_store.all_settings(db)


# ------------------------------------------------------------------ metrics
@router.get("/automation/metrics")
def metrics(days: int = 30, _: User = Depends(current_user), db: Session = Depends(get_db)):
    """How much of the work the agents did. Headline = share of decisions made without a person."""
    days = max(1, min(days, 365))
    since = datetime.utcnow() - timedelta(days=days)
    base = db.query(AuditLog).filter(AuditLog.created_at >= since)

    def by_kind(q):
        return {k: n for k, n in q.with_entities(AuditLog.entity_type, func.count()).group_by(AuditLog.entity_type)}

    auto = by_kind(base.filter(AuditLog.agent_name == autopilot.AGENT, AuditLog.action.like("Auto-%")))
    human = by_kind(base.filter(AuditLog.agent_name == "Human Checkpoint Agent"))
    labels = {"request": "Requests", "team": "Hackathon approvals", "leave": "Leave"}
    kinds = []
    for key, label in labels.items():
        a, h = auto.get(key, 0), human.get(key, 0)
        kinds.append({"kind": label, "automatic": a, "human": h,
                      "percent": round(100 * a / (a + h)) if a + h else None})
    A, H = sum(auto.values()), sum(human.values())
    total_rows = base.count()
    human_rows = base.filter(AuditLog.agent_name == "Human Checkpoint Agent").count()
    outbox = {f"{c}_{s}": n for c, s, n in db.query(Outbox.channel, Outbox.status, func.count())
              .group_by(Outbox.channel, Outbox.status)}
    return {
        "days": days, "target_percent": TARGET_PCT, "mode": autopilot.mode(db),
        "decisions": {"automatic": A, "human": H, "percent": round(100 * A / (A + H)) if A + H else None},
        "by_kind": kinds,
        "process": {"agent_actions": total_rows - human_rows, "human_actions": human_rows,
                    "percent": round(100 * (total_rows - human_rows) / total_rows) if total_rows else None},
        "outbox": outbox,
    }


# ------------------------------------------------------------------ connections (HOD / coordinator)
@router.get("/automation/connections")
def connections(_: User = Depends(require("hod", "coordinator"))):
    from . import llm
    return {**channels.status(), "llm": {"enabled": llm.enabled()}, "inbox": "data/inbox/attendance"}


@router.get("/automation/outbox")
def outbox(_: User = Depends(require("hod", "coordinator")), db: Session = Depends(get_db)):
    rows = db.query(Outbox).order_by(Outbox.id.desc()).limit(40).all()
    return [{"id": r.id, "channel": r.channel, "to": r.address if r.channel != "webhook" else "department channel",
             "subject": r.subject, "body": r.body[:160], "status": r.status, "attempts": r.attempts,
             "error": r.error, "created_at": r.created_at} for r in rows]


@router.post("/automation/dispatch")
def dispatch(u: User = Depends(require("hod")), db: Session = Depends(get_db)):
    out = deliver(db)
    db.commit()
    return out


def deliver(db: Session) -> dict:
    """Delivery Agent run: sends queued messages and records it when something was attempted."""
    out = channels.dispatch_outbox(db)
    if out["attempted"]:
        log_step(db, None, Step("Delivery Agent", f"Delivered {out['sent']} of {out['attempted']} message(s)",
                                f"{out['failed']} failed for good" if out["failed"] else "",
                                status="warn" if out["failed"] else "ok"), "system", None)
    return out


@router.post("/automation/test")
def send_test(u: User = Depends(require("hod")), db: Session = Depends(get_db)):
    """Queues a test message to the HOD on every connected channel and sends it right now."""
    n = channels.enqueue_for_user(db, u.id, "FlowAI test message: your connection works.", "FlowAI test")
    n += channels.enqueue_broadcast(db, "FlowAI test message to the department channel.")
    if n == 0:
        raise HTTPException(409, "No channel is connected. Set SMTP, Telegram or WEBHOOK_URL in backend/.env and restart.")
    out = deliver(db)
    db.commit()
    return {"queued": n, **out}


@router.post("/automation/inbox/scan")
def scan_inbox(u: User = Depends(require("hod")), db: Session = Depends(get_db)):
    out = attendance_sync.watch_inbox(db)
    db.commit()
    return out


@router.post("/agents/digest")
def send_digest(u: User = Depends(require("hod")), db: Session = Depends(get_db)):
    steps = digest.run_daily_digest(db, force=True)
    db.commit()
    return [{"agent": s.agent, "action": s.action, "detail": s.detail, "status": s.status} for s in steps]


# ------------------------------------------------------------------ my channels
class ChannelPrefsIn(BaseModel):
    email: Optional[bool] = None
    telegram: Optional[bool] = None


def _link(db: Session, user_id: int, channel: str) -> Optional[ChannelLink]:
    return db.query(ChannelLink).filter_by(user_id=user_id, channel=channel).first()


@router.get("/me/channels")
def my_channels(u: User = Depends(current_user), db: Session = Depends(get_db)):
    em, tg = _link(db, u.id, "email"), _link(db, u.id, "telegram")
    return {
        "email": {"available": channels.email_configured(), "address": u.email, "enabled": em.enabled if em else True},
        "telegram": {"available": channels.telegram_configured(), "bot": config.TELEGRAM_BOT_USERNAME or None,
                     "linked": bool(tg and tg.verified), "enabled": bool(tg and tg.enabled),
                     "pending_code": tg.link_code if tg and not tg.verified else None},
    }


@router.put("/me/channels")
def set_channels(body: ChannelPrefsIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    for ch, val in (("email", body.email), ("telegram", body.telegram)):
        if val is None:
            continue
        row = _link(db, u.id, ch)
        if row is None:
            row = ChannelLink(user_id=u.id, channel=ch, enabled=val)
            db.add(row)
        row.enabled = val
    db.commit()
    return my_channels(u, db)


@router.post("/me/channels/telegram/link")
def telegram_link(u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Gives a one-time code. The user sends `/start CODE` to the bot to connect their chat."""
    if not channels.telegram_configured():
        raise HTTPException(409, "Telegram is not connected on this server yet")
    row = _link(db, u.id, "telegram")
    if row is None:
        row = ChannelLink(user_id=u.id, channel="telegram", enabled=True)
        db.add(row)
    row.link_code, row.verified, row.address = secrets.token_hex(4).upper(), False, ""
    db.commit()
    return {"code": row.link_code, "bot": config.TELEGRAM_BOT_USERNAME or None,
            "instruction": f"Open the bot in Telegram and send: /start {row.link_code}"}


def telegram_secret() -> str:
    return hmac.new(config.SECRET_KEY.encode(), b"telegram-webhook", hashlib.sha256).hexdigest()[:32]


@router.post("/automation/telegram/register")
def telegram_register(u: User = Depends(require("hod"))):
    """Points the bot at this server (needs API_PUBLIC_URL to be a public https address)."""
    if not channels.telegram_configured():
        raise HTTPException(409, "TELEGRAM_BOT_TOKEN is not set")
    if not config.API_PUBLIC_URL.startswith("https://"):
        raise HTTPException(409, "API_PUBLIC_URL must be a public https address for Telegram")
    r = httpx.post(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/setWebhook", timeout=15,
                   json={"url": f"{config.API_PUBLIC_URL}/integrations/telegram/webhook/{telegram_secret()}"})
    return {"ok": r.status_code == 200, "telegram": r.json() if r.content else {}}


@router.post("/integrations/telegram/webhook/{secret}")
async def telegram_webhook(secret: str, request: Request, db: Session = Depends(get_db)):
    if not hmac.compare_digest(secret, telegram_secret()):
        raise HTTPException(403, "Bad secret")
    update = await request.json()
    msg = update.get("message") or {}
    chat_id, text = str((msg.get("chat") or {}).get("id", "")), (msg.get("text") or "").strip()
    if not chat_id or not text:
        return {"ok": True}

    def say(t: str):
        db.add(Outbox(user_id=None, channel="telegram", address=chat_id, body=t))

    if text.startswith("/start"):
        code = text.split(" ", 1)[1].strip().upper() if " " in text else ""
        row = db.query(ChannelLink).filter_by(channel="telegram", link_code=code).first() if code else None
        if row:
            row.address, row.verified, row.enabled, row.link_code = chat_id, True, True, None
            who = db.get(User, row.user_id)
            say(f"Connected. Hello {who.name}! You will now get FlowAI alerts here. " + assistant.HELP)
        else:
            say("Send /start CODE using the code shown in FlowAI > Agent center > My channels.")
    else:
        row = db.query(ChannelLink).filter_by(channel="telegram", address=chat_id, verified=True).first()
        if not row:
            say("This chat is not connected yet. Open FlowAI > Agent center > My channels to get a code.")
        else:
            out = assistant.reply(db, db.get(User, row.user_id), text)
            extra = "\nOpen FlowAI to confirm and file it." if out.get("proposed") else ""
            say(out["reply"] + extra)
    db.commit()
    deliver(db)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ calendar
@router.get("/teams/{team_id}/calendar.ics")
def team_calendar(team_id: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    t = db.get(Team, team_id)
    if not t:
        raise HTTPException(404, "Team not found")
    if u.role == "student" and not db.query(TeamMember).filter_by(team_id=t.id, usn=u.usn).first():
        raise HTTPException(403, "Not your team")
    return Response(calendar_ics.build_ics([t], db, t.name), media_type="text/calendar",
                    headers={"Content-Disposition": f'attachment; filename="{t.name}.ics"'})


@router.get("/me/calendar-link")
def calendar_link(u: User = Depends(current_user)):
    """A private subscription URL: add it once in Google Calendar / Outlook and approved events appear by themselves."""
    return {"url": f"{config.API_PUBLIC_URL}/calendar/{calendar_ics.feed_token(u.id)}.ics"}


@router.get("/calendar/{token}.ics")
def calendar_feed(token: str, db: Session = Depends(get_db)):
    u = calendar_ics.user_from_feed_token(db, token)
    if not u:
        raise HTTPException(404, "Unknown calendar")
    return Response(calendar_ics.build_ics(calendar_ics.teams_for_user(db, u), db, f"FlowAI: {u.name}"),
                    media_type="text/calendar")


# ------------------------------------------------------------------ event discovery
class FromUrlIn(BaseModel):
    url: str


class FromTextIn(BaseModel):
    text: str
    name: Optional[str] = None


def _register_and_view(db: Session, u: User, meta: dict, source: str):
    if meta["end_date"] < meta["start_date"]:
        raise HTTPException(400, "End date is before start date")
    h, created = discovery.register(db, meta)
    if created:
        discovery.announce(db, h)
        log_step(db, u, Step(discovery.AGENT, f"Added '{h.name}'", f"From {source}"), "hackathon", h.id)
    db.commit()
    return {"id": h.id, "name": h.name, "organizer": h.organizer, "start_date": h.start_date,
            "end_date": h.end_date, "semester": h.semester, "created": created}


@router.post("/hackathons/from-url")
def hackathon_from_url(body: FromUrlIn, u: User = Depends(require("hod", "coordinator")), db: Session = Depends(get_db)):
    try:
        text = discovery.html_to_text(discovery.fetch_text(body.url))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except httpx.HTTPError:
        raise HTTPException(502, "Could not download that page")
    return _register_and_view(db, u, discovery.extract(text), body.url)


@router.post("/hackathons/from-text")
def hackathon_from_text(body: FromTextIn, u: User = Depends(require("hod", "coordinator")), db: Session = Depends(get_db)):
    if len(body.text.strip()) < 20:
        raise HTTPException(400, "Paste the announcement text")
    meta = discovery.extract(body.text)
    if body.name and body.name.strip():
        meta["name"] = body.name.strip()
    return _register_and_view(db, u, meta, "pasted text")


# ------------------------------------------------------------------ assistant + reopen
class ChatIn(BaseModel):
    message: str


@router.post("/assistant/chat")
def chat(body: ChatIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if not body.message.strip():
        raise HTTPException(400, "Ask a question")
    out = assistant.reply(db, u, body.message[:1000])
    log_step(db, u, Step(assistant.AGENT, f"Answered ({out['intent']})", body.message[:100]), "user", u.id)
    db.commit()
    return out


@router.post("/requests/{req_id}/reopen")
def reopen(req_id: int, u: User = Depends(require("teacher", "tg", "ca", "hod", "coordinator")),
           db: Session = Depends(get_db)):
    r = db.get(InstitutionalRequest, req_id)
    if not r:
        raise HTTPException(404, "Request not found")
    if r.assigned_to_id != u.id and u.role != "hod":
        raise HTTPException(403, "This request is not assigned to you")
    try:
        autopilot.reopen_request(db, r, u)
    except ValueError as e:
        raise HTTPException(409, str(e))
    notify(db, r.assigned_to_id, f"'{r.title}' was reopened and is waiting for your decision.")
    db.commit()
    return {"id": r.id, "status": r.status}
