"""Autopilot switches. HOD can change them at runtime; env vars give the defaults.

autopilot:
  off   every step waits for a person (the original behaviour)
  safe  agents clear every routine step: subject/TG/CA stages of clean fast-route teams, small purchases,
        short sick leave with a certificate, certificate checks. HOD sign-off and anything flagged stay human.
  full  like safe, and the HOD stage of a clean team is also automatic
"""
import os
from typing import Dict

from sqlalchemy.orm import Session

from .models import AutomationSetting

MODES = ("off", "safe", "full")

# key -> (env name, default, caster, min, max)
SPEC = {
    "autopilot": ("AUTOPILOT", "safe", str, None, None),
    "purchase_auto_limit": ("PURCHASE_AUTO_LIMIT", "2000", float, 0, 10_000),
    "sick_leave_auto_days": ("SICK_LEAVE_AUTO_DAYS", "2", int, 0, 7),
    "digest_hour_utc": ("DIGEST_HOUR_UTC", "3", int, 0, 23),
}


def get(db: Session, key: str):
    env, default, cast, _, _ = SPEC[key]
    row = db.get(AutomationSetting, key)
    raw = row.value if row else os.getenv(env, default)
    try:
        val = cast(raw)
    except (TypeError, ValueError):
        val = cast(default)
    if key == "autopilot" and val not in MODES:
        val = "safe"
    return val


def all_settings(db: Session) -> Dict[str, object]:
    return {k: get(db, k) for k in SPEC}


def set_value(db: Session, key: str, value) -> object:
    if key not in SPEC:
        raise ValueError(f"Unknown setting: {key}")
    _, _, cast, lo, hi = SPEC[key]
    try:
        val = cast(value)
    except (TypeError, ValueError):
        raise ValueError(f"{key} has an invalid value")
    if key == "autopilot" and val not in MODES:
        raise ValueError("autopilot must be off, safe or full")
    if lo is not None and not (lo <= val <= hi):
        raise ValueError(f"{key} must be between {lo} and {hi}")
    row = db.get(AutomationSetting, key)
    if row:
        row.value = str(val)
    else:
        db.add(AutomationSetting(key=key, value=str(val)))
    db.flush()
    return val
