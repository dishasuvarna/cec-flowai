"""Attendance Watch Agent: ingests attendance files and warns people before it becomes a problem.

* apply_rows() is the single place attendance is written (the HOD upload endpoint and the inbox folder
  both use it).
* watch_inbox() picks up any .xlsx dropped into data/inbox/attendance/ (for example by a shared drive sync
  or an email-to-folder rule), ingests it and moves it to processed/.
* After every ingest, students under the minimum are told which subjects, and their TG gets one summary.
"""
from __future__ import annotations

import io
import shutil
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Iterable, List, Optional, Tuple

from openpyxl import load_workbook
from sqlalchemy.orm import Session

from .agents import Step, log_step
from .config import ATTENDANCE_MIN, INBOX_DIR
from .models import Attendance, AuditLog, Subject, User
from .notify import notify

AGENT = "Attendance Watch Agent"


def apply_rows(db: Session, rows: Iterable[tuple]) -> Tuple[int, List[str], set]:
    """rows: (usn, subject_code, percent). Returns (rows saved, errors, usns touched)."""
    subjects = {s.code: s.id for s in db.query(Subject).all()}
    done, errors, touched = 0, [], set()
    for i, row in enumerate(rows, start=2):
        if not row or not row[0]:
            continue
        usn, code, pct = str(row[0]).strip().upper(), str(row[1]).strip(), row[2]
        if code not in subjects:
            errors.append(f"row {i}: unknown subject {code}")
            continue
        try:
            pct = float(pct)
        except (TypeError, ValueError):
            errors.append(f"row {i}: bad percent {pct}")
            continue
        rec = db.query(Attendance).filter_by(usn=usn, subject_id=subjects[code]).first()
        if rec:
            rec.percent = pct
        else:
            db.add(Attendance(usn=usn, subject_id=subjects[code], percent=pct))
        touched.add(usn)
        done += 1
    db.flush()
    return done, errors, touched


def rows_from_xlsx(raw: bytes):
    wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    return list(wb.active.iter_rows(min_row=2, values_only=True))


def alert_low_attendance(db: Session, usns: set, now: Optional[datetime] = None) -> List[Step]:
    """Tell each low-attendance student (and their TG once) which subjects are under the minimum."""
    now = now or datetime.utcnow()
    steps: List[Step] = []
    by_tg = defaultdict(list)
    for usn in sorted(usns):
        st = db.query(User).filter(User.usn == usn).first()
        if not st:
            continue
        low = [(db.get(Subject, r.subject_id).code, r.percent) for r in db.query(Attendance).filter_by(usn=usn)
               if r.percent < ATTENDANCE_MIN]
        if not low:
            continue
        recent = db.query(AuditLog).filter(AuditLog.agent_name == AGENT, AuditLog.entity_type == "user",
                                           AuditLog.entity_id == st.id,
                                           AuditLog.created_at > now - timedelta(hours=24)).first()
        if recent:
            continue
        txt = ", ".join(f"{c} {p:g}%" for c, p in low)
        notify(db, st.id, f"Attendance warning: below {ATTENDANCE_MIN:g}% in {txt}. "
                          f"You will need to meet your TG and CA before a hackathon is approved.")
        if st.tg_id:
            by_tg[st.tg_id].append(f"{st.name} ({usn})")
        s = Step(AGENT, f"Warned {st.name}", txt, status="warn")
        log_step(db, None, s, "user", st.id)
        steps.append(s)
    for tg_id, names in by_tg.items():
        shown = ", ".join(names[:8]) + (f" and {len(names) - 8} more" if len(names) > 8 else "")
        notify(db, tg_id, f"{len(names)} of your mentees are below {ATTENDANCE_MIN:g}% attendance: {shown}")
    return steps


def watch_inbox(db: Session) -> dict:
    """Ingest every .xlsx waiting in data/inbox/attendance. Bad files go to failed/ with the reason logged."""
    folder = INBOX_DIR / "attendance"
    done_dir, bad_dir = folder / "processed", folder / "failed"
    out = {"files": 0, "rows": 0, "errors": 0}
    for f in sorted(folder.glob("*.xlsx")):
        try:
            n, errs, touched = apply_rows(db, rows_from_xlsx(f.read_bytes()))
            alert_low_attendance(db, touched)
            s = Step(AGENT, f"Imported {f.name}", f"{n} rows saved, {len(errs)} row error(s)",
                     status="warn" if errs else "ok")
            log_step(db, None, s, "system", None)
            out["files"] += 1
            out["rows"] += n
            out["errors"] += len(errs)
            target = done_dir
        except Exception as e:
            log_step(db, None, Step(AGENT, f"Could not import {f.name}", str(e)[:200], status="warn"), "system", None)
            target = bad_dir
        target.mkdir(exist_ok=True)
        shutil.move(str(f), str(target / f"{datetime.utcnow():%Y%m%d%H%M%S}_{f.name}"))
    return out
