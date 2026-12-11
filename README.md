# Hackathon Permission Portal

FastAPI backend + React frontend. PostgreSQL (Neon) or local SQLite. No Docker, Celery or Redis.

## Folder layout
```
hackathon-permission/
├── backend/    FastAPI + PostgreSQL (Neon) or SQLite
└── frontend/   React + Vite
```

## Run it (two terminals)

**Terminal 1 – backend**
```bash
cd backend
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # paste your Neon DATABASE_URL, or delete that line to use local SQLite
python seed.py              # real CEC CSE students, faculty, timetables, attendance (password for all: password123)
uvicorn app.main:app --reload
```
API: http://localhost:8000 (Swagger docs at http://localhost:8000/docs)

**Terminal 2 – frontend**
```bash
cd frontend
npm install
npm run dev
```
App: http://localhost:5173

## Seeded logins (password `password123`)
| Who | Login |
|---|---|
| Students (571 CSE students) | USN e.g. `4CB24CS041` (Disha G), `4CB24CS001`, `4CB23CS001`, `4CB25CS001` |
| Faculty (31 CSE lecturers: Subject / TG / CA) | `<first>.<last>@canaraengineering.in` e.g. `aruna.kumari@canaraengineering.in`, `verdine.noronha@canaraengineering.in`, `rakshith.md@canaraengineering.in` |
| HOD / Technical coordinator | `hod@canaraengineering.in`, `coord@canaraengineering.in` |

Seeded real data includes:
- All 571 CSE students across Sem III, V, VII (Sections A, B, C) with real TG & CA mappings
- 31 CSE faculty members with section-wise subject & weekly timetable allocations
- Real attendance records for Sem V (A, B, C) and Sem VII (A, B, C)
- Real event & approved team: `TechSiege 2026` (04-05 Dec 2026, Alva's Institute of Engineering & Technology) with Disha G (`4CB24CS041`), Bhagyashree Nayak K (`4CB24CS023`), Suhas S Pai (`4CB24CS155`)
- Upcoming events: `CEC CodeFest 2026` (18-19 Dec 2026), `Mangalore TechSprint 2027` (08-09 Jan 2027)

## Real attendance upload
HOD uploads an Excel via `POST /admin/attendance/upload` with columns `usn | subject_code | percent`
(see `backend/data/real_attendance.xlsx`). Subject codes and timetable must exist in the DB first.

## How the rules work (all in `backend/app/rules.py`)
- Attendance must be 85% or more in each subject that has a class on any hackathon day.
- Max 2 hackathons per semester (counts approved or completed teams).
- Low attendance OR 2 hackathons done: that member must meet TG and CA first (slow route).
- Low attendance AND 2 hackathons done: auto-rejected (HOD can override).
- A student can be in two teams only if the dates do not overlap.
- If a member is rejected, the rest of the team continues.

## Approval routes
- Fast: Subject teachers, then TG, then CA, then HOD
- Slow: TG, then CA (flagged members only, in person), then Subject teachers, then HOD
- HOD can approve, reject, or choose `meet_in_person` (and approve later).
- Teacher on leave: `POST /me/leave` forwards pending and new requests to the substitute (or HOD).
- Date change: `PATCH /teams/{id}/dates` re-checks overlap, restarts approvals and alerts everyone involved.
- On final approval, the 2-page PDF letter is generated: `GET /teams/{id}/letter`.
- Approved teams show on `GET /coordinator/teams`. Students upload certificates, coordinator completes.

## Multi-agent automation (`backend/app/agents.py`)
Eight single-purpose agents share one context and an `Orchestrator` runs them in order. Every step is written to the audit log, so the UI can replay what happened.

| Agent | Job |
|---|---|
| Intake | Cleans the request, detects urgency and missing detail |
| Classification | Keyword scoring picks grievance / purchase / event, with a confidence |
| Policy | Retrieves the matching policy and applies thresholds (e.g. Rs. 10,000 limit) |
| Eligibility | Checks attendance and hackathon limits (single requester or whole team) |
| Routing | Picks the reviewer, honours leave forwarding, avoids self-review |
| Notification | Alerts reviewer and requester |
| Human Checkpoint | Records every approve / reject / meet-in-person decision |
| Escalation | Runs every 30 min (or `POST /agents/sweep`): overdue requests go to HOD, slow approvers get a nudge |

New endpoints: `GET /agents`, `POST /agents/sweep`, `GET /requests/{id}/trace`. `POST /requests` and `POST /teams/{id}/submit` now return an `agent_trace`. Students only see audit entries for their own requests and teams.
The agents are rule-based (fast, deterministic, testable). To use an LLM, replace `ClassificationAgent.run`.

## Profiles
`GET /me/profile` works for every role. Students see mentors, attendance per subject, hackathon quota and teams. Staff see subjects taught, mentee counts, pending work and leave status. `PATCH /me/profile` updates the phone number.

## Tests
```bash
cd backend
python -m pytest -q
```

## Not built yet
Poster image and email/Telegram sending (notifications are in-app only).
