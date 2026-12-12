"""Notifications: always saved in-app, and also pushed to email / Telegram when those are connected."""
from typing import List, Optional

from sqlalchemy.orm import Session

from . import channels
from .models import Notification, User


def notify(db: Session, user_id, message: str, push: bool = True, subject: str = "",
           attachments: Optional[List[str]] = None):
    """push=False keeps a message in-app only (use it for mass announcements and minor FYIs)."""
    if not user_id:
        return
    db.add(Notification(user_id=user_id, message=message))
    if push:
        channels.enqueue_for_user(db, user_id, message, subject, attachments)


def notify_usn(db: Session, usn: str, message: str, **kw):
    u = db.query(User).filter(User.usn == usn).first()
    if u:
        notify(db, u.id, message, **kw)
