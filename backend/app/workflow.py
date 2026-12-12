"""The approval engine: routing, stages, decisions, date changes."""
from datetime import datetime

from sqlalchemy.orm import Session

from .config import LETTER_DIR
from .models import Approval, Hackathon, Subject, Team, TeamMember, User
from . import autopilot, leaves
from .notify import notify, notify_usn
from .pdf import generate_letter
from .rules import affected_subject_ids, find_overlap, member_check

FAST = ["subject", "tg", "ca", "hod"]
SLOW = ["tg", "ca", "subject", "hod"]   # TG & CA meet in person first


def stages(team: Team):
    return FAST if team.route == "fast" else SLOW


def current_stage(team: Team):
    return stages(team)[team.stage_index]


def active_members(db: Session, team: Team):
    return db.query(TeamMember).filter(TeamMember.team_id == team.id,
                                       TeamMember.status == "accepted").all()


def get_hod(db: Session) -> User:
    return db.query(User).filter(User.role == "hod").first()


def effective_assignee(db: Session, user_id: int) -> int:
    """If the teacher is on leave, request goes to their substitute (or HOD)."""
    u = db.get(User, user_id)
    if u and u.on_leave:
        if u.substitute_id:
            return u.substitute_id
        hod = get_hod(db)
        if hod and hod.id != u.id:
            return hod.id
    return user_id


def add_approval(db, team, stage, approver_id, subjects="", usns=""):
    db.add(Approval(team_id=team.id, stage=stage, assignee_id=effective_assignee(db, approver_id),
                    original_assignee_id=approver_id, subjects=subjects, usns=usns))
    if not autopilot.will_auto(db, team, stage):    # no point pinging someone for a step the Autopilot clears
        notify(db, effective_assignee(db, approver_id),
               f"New {stage.upper()} approval request: team '{team.name}'")


# ---------------------------------------------------------------- submit
def submit_team(db: Session, team: Team):
    """Run eligibility for every member and start the approval chain."""
    members = active_members(db, team)
    for m in members:
        flag, reasons, _ = member_check(db, m.usn, team)
        m.flag, m.reason = flag, "; ".join(reasons)
        if flag == "blocked":
            m.status = "rejected"
            notify_usn(db, m.usn, f"You were not allowed in team '{team.name}': {m.reason}")

    active = active_members(db, team)
    if not active:
        team.status = "rejected"
        return
    team.route = "slow" if any(m.flag == "needs_meeting" for m in active) else "fast"
    team.status = "in_review"
    team.stage_index = 0
    start_stage(db, team)


def start_stage(db: Session, team: Team):
    stage = current_stage(team)
    members = active_members(db, team)
    created = 0

    if stage == "subject":
        by_teacher = {}
        for m in members:
            _, _, sids = member_check(db, m.usn, team)
            for sid in sids:
                s = db.get(Subject, sid)
                if s and s.teacher_id:
                    by_teacher.setdefault(s.teacher_id, set()).add(s.code)
        for tid, codes in by_teacher.items():
            add_approval(db, team, "subject", tid, subjects=", ".join(sorted(codes)))
            created += 1

    elif stage in ("tg", "ca"):
        # fast route: leader's TG/CA is informed; slow route: TG/CA of flagged members must meet them
        chosen = [m for m in members if m.flag == "needs_meeting"] if team.route == "slow" \
            else [m for m in members if m.usn == team.leader_usn] or members[:1]
        by_approver = {}
        for m in chosen:
            u = db.query(User).filter(User.usn == m.usn).first()
            aid = (u.tg_id if stage == "tg" else u.ca_id) if u else None
            aid = aid or get_hod(db).id
            by_approver.setdefault(aid, []).append(m.usn)
        for aid, usns in by_approver.items():
            add_approval(db, team, stage, aid, usns=",".join(usns))
            created += 1

    elif stage == "hod":
        add_approval(db, team, "hod", get_hod(db).id)
        created += 1

    for m in members:
        notify_usn(db, m.usn, f"Team '{team.name}' moved to {stage.upper()} stage")

    if created == 0:   # nothing to approve at this stage (e.g. no classes on those days)
        advance(db, team)
    else:
        autopilot.run_team_stage(db, team)


def advance(db: Session, team: Team):
    team.stage_index += 1
    if team.stage_index >= len(stages(team)):
        finalize(db, team)
    else:
        start_stage(db, team)


def finalize(db: Session, team: Team):
    team.status = "approved"
    team.letter_path = generate_letter(db, team)
    leaves.sync_function_leave(db, team)      # approved hackathon = function leave for every active member
    from .calendar_ics import build_ics          # Calendar Agent: .ics goes out with the letter
    ics_path = LETTER_DIR / f"team{team.id}.ics"
    ics_path.write_text(build_ics([team], db, team.name), encoding="utf-8")
    files = [p for p in (team.letter_path, str(ics_path)) if p]
    for m in active_members(db, team):
        notify_usn(db, m.usn, f"Team '{team.name}' is fully approved. Letter is ready.",
                   subject=f"Approved: {team.name}", attachments=files)
    # CA/TG get the letter, coordinator gets the team for tracking
    for m in active_members(db, team):
        u = db.query(User).filter(User.usn == m.usn).first()
        if u:
            notify(db, u.tg_id, f"Letter ready for approved team '{team.name}'")
            notify(db, u.ca_id, f"Letter ready for approved team '{team.name}'")
    for c in db.query(User).filter(User.role == "coordinator").all():
        notify(db, c.id, f"Team '{team.name}' approved for hackathon")


# ---------------------------------------------------------------- decisions
def decide(db: Session, team: Team, ap: Approval, decision: str, comment: str, reject_usns):
    now = datetime.utcnow()
    ap.comment = comment or ""
    ap.decided_at = now

    if decision == "meet_in_person":
        ap.status = "meet_in_person"
        for m in active_members(db, team):
            notify_usn(db, m.usn, f"{ap.stage.upper()} wants to meet team '{team.name}' in person")
        return

    if decision == "reject":
        if ap.stage in ("tg", "ca"):
            targets = reject_usns or [u for u in ap.usns.split(",") if u]
            for m in active_members(db, team):
                if m.usn in targets:
                    m.status = "rejected"
                    m.reason = f"Rejected by {ap.stage.upper()}: {comment or 'no reason given'}"
                    notify_usn(db, m.usn, m.reason)
            ap.status = "approved" if len(targets) < len(ap.usns.split(",")) else "rejected"
            if not active_members(db, team):
                team.status = "rejected"
                cancel_pending(db, team)
                return
        else:   # subject teacher / HOD reject the whole team
            ap.status = "rejected"
            team.status = "rejected"
            cancel_pending(db, team)
            for m in active_members(db, team):
                notify_usn(db, m.usn, f"Team '{team.name}' rejected by {ap.stage.upper()}: {comment}")
            return
    else:
        ap.status = "approved"

    # HOD approving finishes it; other stages need every approval of the stage done
    pending = db.query(Approval).filter(Approval.team_id == team.id, Approval.stage == ap.stage,
                                        Approval.status.in_(["pending", "meet_in_person"])).count()
    if pending == 0 and team.status == "in_review":
        advance(db, team)


def cancel_pending(db: Session, team: Team):
    for a in db.query(Approval).filter(Approval.team_id == team.id,
                                       Approval.status.in_(["pending", "meet_in_person"])).all():
        a.status = "cancelled"


def hod_override(db: Session, team: Team, usn: str):
    m = db.query(TeamMember).filter(TeamMember.team_id == team.id, TeamMember.usn == usn).first()
    if not m or m.status != "rejected":
        raise ValueError("Member is not rejected")
    m.status, m.hod_override = "accepted", True
    notify_usn(db, usn, f"HOD approved you to join team '{team.name}'")


# ---------------------------------------------------------------- date change
def change_dates(db: Session, team: Team, start, end):
    for m in db.query(TeamMember).filter(TeamMember.team_id == team.id,
                                         TeamMember.status.in_(["invited", "accepted"])).all():
        clash = find_overlap(db, m.usn, start, end, exclude_team_id=team.id)
        if clash:
            raise ValueError(f"{m.usn} is already in team '{clash.name}' on overlapping dates")

    # remember who was involved so we can alert them (incl. teachers of subjects on the OLD dates)
    involved = {a.assignee_id for a in db.query(Approval).filter(Approval.team_id == team.id).all()}
    for sid in affected_subject_ids(db, team.start_date, team.end_date):
        subj = db.get(Subject, sid)
        if subj and subj.teacher_id:
            involved.add(effective_assignee(db, subj.teacher_id))
    for m in db.query(TeamMember).filter(TeamMember.team_id == team.id).all():
        u = db.query(User).filter(User.usn == m.usn).first()
        if u:
            involved.update(x for x in (u.tg_id, u.ca_id) if x)

    team.start_date, team.end_date = start, end
    msg = f"Dates of team '{team.name}' changed to {start:%d-%m-%Y} - {end:%d-%m-%Y}"

    if team.status in ("in_review", "approved"):
        cancel_pending(db, team)
        for a in db.query(Approval).filter(Approval.team_id == team.id,
                                           Approval.status == "approved").all():
            a.status = "cancelled"
        for m in db.query(TeamMember).filter(TeamMember.team_id == team.id,
                                             TeamMember.status == "rejected").all():
            m.status = "accepted"    # re-evaluated from scratch with the new dates
        team.letter_path = None
        leaves.remove_team_leave(db, team)    # recreated when the team is approved again
        submit_team(db, team)
        msg += ". Approval process restarted."

    for uid in involved:
        notify(db, uid, msg)
    for m in db.query(TeamMember).filter(TeamMember.team_id == team.id).all():
        notify_usn(db, m.usn, msg)


# ---------------------------------------------------------------- leave
def reroute_for_leave(db: Session, user: User):
    """Call after a teacher turns leave on/off."""
    for a in db.query(Approval).filter(Approval.status.in_(["pending", "meet_in_person"]),
                                       Approval.original_assignee_id == user.id).all():
        new = effective_assignee(db, user.id)
        if new != a.assignee_id:
            a.assignee_id = new
            notify(db, new, f"{a.stage.upper()} approval request forwarded to you")
