from datetime import datetime

from sqlalchemy import (Boolean, Column, Date, DateTime, Float, ForeignKey,
                        Integer, String, Text, UniqueConstraint)

from .db import Base


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    usn = Column(String(20), unique=True, nullable=True)
    vtu_id = Column(String(30), unique=True, nullable=True)
    aadhaar = Column(String(20), nullable=True)
    alt_aadhaar = Column(String(20), nullable=True)
    name = Column(String(100), nullable=False)
    email = Column(String(120), unique=True, nullable=False)
    phone = Column(String(20))
    # student | teacher | tg | ca | hod | coordinator
    role = Column(String(20), nullable=False)
    password_hash = Column(String(200), nullable=False)
    tg_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    ca_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    on_leave = Column(Boolean, default=False)
    substitute_id = Column(Integer, ForeignKey("users.id"), nullable=True)


class Subject(Base):
    __tablename__ = "subjects"
    id = Column(Integer, primary_key=True)
    code = Column(String(20), unique=True, nullable=False)
    name = Column(String(100), nullable=False)
    teacher_id = Column(Integer, ForeignKey("users.id"))


class Timetable(Base):
    """Which weekday (0=Mon ... 6=Sun) a subject has class."""
    __tablename__ = "timetable"
    id = Column(Integer, primary_key=True)
    subject_id = Column(Integer, ForeignKey("subjects.id"), nullable=False)
    weekday = Column(Integer, nullable=False)


class Attendance(Base):
    __tablename__ = "attendance"
    id = Column(Integer, primary_key=True)
    usn = Column(String(20), nullable=False, index=True)
    subject_id = Column(Integer, ForeignKey("subjects.id"), nullable=False)
    percent = Column(Float, nullable=False)
    __table_args__ = (UniqueConstraint("usn", "subject_id"),)


class Hackathon(Base):
    __tablename__ = "hackathons"
    id = Column(Integer, primary_key=True)
    name = Column(String(150), nullable=False)
    organizer = Column(String(150))
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    semester = Column(String(20), nullable=False)  # e.g. "2026-ODD"
    brochure_path = Column(String(300), nullable=True)


class Team(Base):
    __tablename__ = "teams"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    leader_usn = Column(String(20), nullable=False)
    hackathon_id = Column(Integer, ForeignKey("hackathons.id"), nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    # draft | in_review | approved | completed | rejected
    status = Column(String(20), default="draft")
    route = Column(String(10))          # fast | slow
    stage_index = Column(Integer, default=0)
    letter_path = Column(String(300))
    created_at = Column(DateTime, default=datetime.utcnow)


class TeamMember(Base):
    __tablename__ = "team_members"
    id = Column(Integer, primary_key=True)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=False)
    usn = Column(String(20), nullable=False)
    # invited | accepted | declined | rejected
    status = Column(String(20), default="invited")
    flag = Column(String(20), default="ok")   # ok | needs_meeting | blocked
    reason = Column(Text, default="")
    hod_override = Column(Boolean, default=False)
    __table_args__ = (UniqueConstraint("team_id", "usn"),)


class Approval(Base):
    __tablename__ = "approvals"
    id = Column(Integer, primary_key=True)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=False)
    stage = Column(String(10), nullable=False)   # subject | tg | ca | hod
    assignee_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    original_assignee_id = Column(Integer, ForeignKey("users.id"))
    subjects = Column(Text, default="")          # for subject stage, e.g. "CS501, CS502"
    usns = Column(Text, default="")              # for tg/ca stage, comma separated
    # pending | approved | rejected | meet_in_person | cancelled
    status = Column(String(20), default="pending")
    comment = Column(Text, default="")
    decided_at = Column(DateTime)


class Certificate(Base):
    __tablename__ = "certificates"
    id = Column(Integer, primary_key=True)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=False)
    usn = Column(String(20), nullable=False)
    filename = Column(String(200))
    path = Column(String(300))


class Notification(Base):
    __tablename__ = "notifications"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    message = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    is_read = Column(Boolean, default=False)


class InstitutionalRequest(Base):
    __tablename__ = "institutional_requests"
    id = Column(Integer, primary_key=True)
    requester_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    # event_permission | student_grievance | purchase_approval
    category = Column(String(40), nullable=False)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    amount = Column(Float, nullable=True)
    policy_matched = Column(Text, nullable=False)
    assigned_to_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    # pending | approved | rejected | meet_in_person
    status = Column(String(20), default="pending")
    decision_comment = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    decided_at = Column(DateTime, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    actor_name = Column(String(120), nullable=False)
    agent_name = Column(String(80), nullable=False)
    action = Column(String(120), nullable=False)
    entity_type = Column(String(40), nullable=False)
    entity_id = Column(Integer, nullable=True)
    details = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class PolicyClause(Base):
    """One retrievable clause of an institutional policy (the RAG knowledge base)."""
    __tablename__ = "policy_clauses"
    id = Column(Integer, primary_key=True)
    policy_code = Column(String(40), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    category = Column(String(40), nullable=False, index=True)
    clause_no = Column(Integer, nullable=False)
    text = Column(Text, nullable=False)
    version = Column(Integer, default=1)
    active = Column(Boolean, default=True)
    source = Column(String(200), default="built-in")
    created_at = Column(DateTime, default=datetime.utcnow)


class AgentInsight(Base):
    """Advisory output of the Reviewer Copilot / Auditor for one request (never a decision)."""
    __tablename__ = "agent_insights"
    id = Column(Integer, primary_key=True)
    request_id = Column(Integer, ForeignKey("institutional_requests.id"), nullable=False, index=True)
    agent = Column(String(80), nullable=False)
    summary = Column(Text, default="")
    suggestion = Column(String(30), default="")     # approve | reject | meet_in_person | review
    confidence = Column(Float, nullable=True)
    flags = Column(Text, default="[]")              # JSON list of strings
    citations = Column(Text, default="[]")          # JSON list of {code, clause_no}
    source = Column(String(10), default="rules")    # llm | rules
    needs_attention = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class Leave(Base):
    """Sick leave or function (on-duty) leave of a student for a date range."""
    __tablename__ = "leaves"
    id = Column(Integer, primary_key=True)
    usn = Column(String(20), nullable=False, index=True)
    requester_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    leave_type = Column(String(10), nullable=False)          # sick | function
    reason = Column(Text, default="")
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    # pending | approved | rejected
    status = Column(String(10), default="pending")
    assigned_to_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    decision_comment = Column(Text, default="")
    doc_path = Column(String(300), nullable=True)            # e.g. medical certificate
    source = Column(String(12), default="student")           # student | hackathon (auto-created)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    decided_at = Column(DateTime, nullable=True)


# ---------------------------------------------------------------- automation layer (new tables only,
# so existing databases pick them up through create_all without any migration)
class AutomationSetting(Base):
    """HOD-editable switches for the Autopilot (key/value, falls back to env defaults)."""
    __tablename__ = "automation_settings"
    key = Column(String(60), primary_key=True)
    value = Column(String(200), nullable=False)


class ChannelLink(Base):
    """A user's connection to an outside channel (Telegram chat) or their email preference."""
    __tablename__ = "channel_links"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    channel = Column(String(20), nullable=False)       # email | telegram
    address = Column(String(200), default="")          # telegram chat id (email uses User.email)
    enabled = Column(Boolean, default=True)
    verified = Column(Boolean, default=False)
    link_code = Column(String(20), nullable=True, index=True)
    __table_args__ = (UniqueConstraint("user_id", "channel"),)


class Outbox(Base):
    """Every outside message (email / Telegram / Slack-Teams webhook). Sent by the Delivery Agent."""
    __tablename__ = "outbox"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    channel = Column(String(20), nullable=False)       # email | telegram | webhook
    address = Column(String(300), default="")
    subject = Column(String(200), default="")
    body = Column(Text, nullable=False)
    attachments = Column(Text, default="[]")           # JSON list of file paths
    status = Column(String(10), default="pending", index=True)   # pending | sent | failed
    attempts = Column(Integer, default=0)
    error = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    sent_at = Column(DateTime, nullable=True)


class CertificateCheck(Base):
    """Result of the Certificate Verification Agent for one uploaded certificate."""
    __tablename__ = "certificate_checks"
    id = Column(Integer, primary_key=True)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=False, index=True)
    usn = Column(String(20), nullable=False)
    verified = Column(Boolean, default=False)
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
