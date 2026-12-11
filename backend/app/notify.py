"""In-app notifications (saved in DB). Email/Telegram can be plugged in here later."""
from sqlalchemy.orm import Session

from .models import Notification, User


def notify(db: Session, user_id, message: str):
    if user_id:
        db.add(Notification(user_id=user_id, message=message))


def notify_usn(db: Session, usn: str, message: str):
    u = db.query(User).filter(User.usn == usn).first()
    if u:
        notify(db, u.id, message)
