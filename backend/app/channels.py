"""Outside channels: email (SMTP), Telegram bot and a Slack/Teams/Discord webhook.

notify() writes the in-app notification and, when a channel is configured for the user, queues a row in
the Outbox. The Delivery Agent (dispatch_outbox) sends queued rows in the background, retries failures
up to 3 times and records the result, so a slow mail server never slows a request down.
An unconfigured channel is skipped silently, so the app still works with nothing set up.
"""
from __future__ import annotations

import json
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from typing import List, Optional

import httpx
from sqlalchemy.orm import Session

from . import config
from .models import ChannelLink, Outbox, User

MAX_ATTEMPTS = 3


# ------------------------------------------------------------------ configuration
def email_configured() -> bool:
    return bool(config.SMTP_HOST and config.SMTP_FROM)


def telegram_configured() -> bool:
    return bool(config.TELEGRAM_BOT_TOKEN)


def webhook_configured() -> bool:
    return bool(config.WEBHOOK_URL)


def status() -> dict:
    """What is connected (never returns a secret)."""
    return {
        "email": {"configured": email_configured(), "from": config.SMTP_FROM or None},
        "telegram": {"configured": telegram_configured(), "bot": config.TELEGRAM_BOT_USERNAME or None},
        "webhook": {"configured": webhook_configured()},
        "event_feeds": len(config.EVENT_FEEDS),
    }


# ------------------------------------------------------------------ senders (monkeypatched in tests)
def send_email(address: str, subject: str, body: str, attachments: Optional[List[str]] = None) -> None:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = config.SMTP_FROM, address, subject or "FlowAI notification"
    msg.set_content(f"{body}\n\n--\nFlowAI, Canara Engineering College\n{config.APP_BASE_URL}")
    for p in attachments or []:
        path = Path(p)
        if path.is_file():
            kind = {"pdf": ("application", "pdf"), "ics": ("text", "calendar")}.get(
                path.suffix.lstrip(".").lower(), ("application", "octet-stream"))
            msg.add_attachment(path.read_bytes(), maintype=kind[0], subtype=kind[1], filename=path.name)
    if config.SMTP_PORT == 465:
        with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=20,
                              context=ssl.create_default_context()) as s:
            if config.SMTP_USER:
                s.login(config.SMTP_USER, config.SMTP_PASSWORD)
            s.send_message(msg)
    else:
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as s:
            s.starttls(context=ssl.create_default_context())
            if config.SMTP_USER:
                s.login(config.SMTP_USER, config.SMTP_PASSWORD)
            s.send_message(msg)


def send_telegram(chat_id: str, text: str) -> None:
    r = httpx.post(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage",
                   json={"chat_id": chat_id, "text": text[:4000]}, timeout=15)
    r.raise_for_status()


def send_webhook(url: str, text: str) -> None:
    # "text" is read by Slack and Teams, "content" by Discord
    r = httpx.post(url, json={"text": text, "content": text[:2000]}, timeout=15)
    r.raise_for_status()


# ------------------------------------------------------------------ queueing
def _pref(db: Session, user_id: int, channel: str) -> Optional[ChannelLink]:
    return db.query(ChannelLink).filter_by(user_id=user_id, channel=channel).first()


def enqueue_for_user(db: Session, user_id: int, message: str, subject: str = "",
                     attachments: Optional[List[str]] = None) -> int:
    """Queue the message on every channel this user has connected. Returns how many rows were queued."""
    if not (email_configured() or telegram_configured()):
        return 0
    n = 0
    user = db.get(User, user_id)
    if not user:
        return 0
    if email_configured() and user.email:
        pref = _pref(db, user_id, "email")
        if pref is None or pref.enabled:
            db.add(Outbox(user_id=user_id, channel="email", address=user.email, subject=subject or message[:80],
                          body=message, attachments=json.dumps(attachments or [])))
            n += 1
    if telegram_configured():
        link = _pref(db, user_id, "telegram")
        if link and link.verified and link.enabled and link.address:
            db.add(Outbox(user_id=user_id, channel="telegram", address=link.address, body=message))
            n += 1
    return n


def enqueue_broadcast(db: Session, message: str) -> int:
    """Department channel (Slack / Teams / Discord) for events everyone in staff should see."""
    if not webhook_configured():
        return 0
    db.add(Outbox(user_id=None, channel="webhook", address="webhook", body=message))
    return 1


# ------------------------------------------------------------------ Delivery Agent
def dispatch_outbox(db: Session, limit: int = 50) -> dict:
    """Send queued messages. Safe to call repeatedly; each row is tried at most MAX_ATTEMPTS times."""
    rows = (db.query(Outbox).filter(Outbox.status == "pending", Outbox.attempts < MAX_ATTEMPTS)
            .order_by(Outbox.id).limit(limit).all())
    sent = failed = 0
    for r in rows:
        r.attempts += 1
        try:
            if r.channel == "email":
                send_email(r.address, r.subject, r.body, json.loads(r.attachments or "[]"))
            elif r.channel == "telegram":
                send_telegram(r.address, r.body)
            elif r.channel == "webhook":
                send_webhook(config.WEBHOOK_URL, r.body)
            else:
                raise ValueError(f"unknown channel {r.channel}")
            r.status, r.sent_at, r.error = "sent", datetime.utcnow(), ""
            sent += 1
        except Exception as e:   # one bad address must not stop the rest
            r.error = str(e)[:300]
            if r.attempts >= MAX_ATTEMPTS:
                r.status = "failed"
                failed += 1
    return {"attempted": len(rows), "sent": sent, "failed": failed}
