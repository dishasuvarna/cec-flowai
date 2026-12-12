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

## Demo logins on the sign-in page
One-click **Demo accounts** panel: students 4CB24CS028/071/129/130, their CAs, TGs, every subject teacher of Sec 5A/5B/5C, HOD and Technical Coordinator. Edit `frontend/src/demoAccounts.js` to change it; set `VITE_DEMO_LOGINS=false` to hide it.

Every approval waits for the named person (`python seed.py` turns automatic approval off). Order: subject teachers, then TG, then CA, then HOD. A rejection needs a written reason that the student sees. Teachers see a red count on **Approvals** when something is waiting for them.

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

## HST-01: Multi-agent institutional workflow (`backend/app/agents.py`)
Event permissions, student grievances and purchase approvals run through one pipeline. Agents share a `Context`, an `Orchestrator` runs them, and every step is written to the audit log.

| # | Agent | Job | AI |
|---|---|---|---|
| 1 | Intake | Cleans text, detects urgency and missing detail | rules |
| 2 | Classification | Category + confidence; LLM first, keyword rules as cross-check and fallback | LLM |
| 3 | Policy Retrieval (RAG) | BM25 retrieval of policy clauses, cites `POL-xxx cl.N`, applies thresholds | retrieval |
| 4 | Eligibility | Attendance and hackathon limits | rules |
| 5 | Routing | Reviewer choice, leave forwarding, no self-review | rules |
| 6 | Notification | Alerts reviewer and requester | rules |
| 7 | Reviewer Copilot | Brief for the approver: summary, risks, citations, suggested decision | LLM |
| 8 | Auditor | Independent check of the brief: injection, missing evidence, threshold/routing mismatch, policy conflicts | LLM + rules |
| 9 | Human Checkpoint | Records every approve / reject / meet-in-person | human |
| - | Escalation | Overdue items go to HOD every 30 min or `POST /agents/sweep` | rules |

**Design rules:** the LLM interprets and drafts, rules decide eligibility and thresholds, and a human makes every final decision. Requester text is treated as untrusted data (prompt-injection guard in `llm.py` plus an Auditor check). With no `ANTHROPIC_API_KEY` set, every agent runs on its deterministic fallback, so the app works offline.

**Enable the LLM agents:** set `LLM_API_KEY` in `backend/.env` (Groq free tier by default, see `.env.example`), or `ANTHROPIC_API_KEY` with `LLM_PROVIDER=anthropic`.

**Brochure reading (PDF or image):** `POST /hackathons/preview-pdf` and `/hackathons/from-pdf` accept a PDF, PNG, JPG or WEBP (max 15 MB). Text PDFs are read directly; scanned PDFs and pictures go through OCR, which needs the Tesseract program on the server (`apt install tesseract-ocr`, or `brew install tesseract`). Name, organizer and event dates are read by rules, and checked by the LLM if a key is set. Anything that cannot be found comes back empty with a warning, so the student types it in instead of a wrong value being saved.

**Policy knowledge base (RAG):** policies are stored as clauses in `policy_clauses`. HOD uploads text or a PDF at `POST /admin/policies` (same code again = new version, old clauses kept inactive). `GET /policies/search?q=...` shows what the retrieval agent would find.

Endpoints: `GET /agents`, `POST /agents/sweep`, `GET /requests/{id}/trace`, `GET /requests/{id}/insights` (reviewer, HOD, coordinator only; students never see the AI brief), `GET /policies`, `GET /policies/search`, `POST /admin/policies`.

## Sick leave and function leave (`backend/app/leaves.py`)
- **Student** applies at `POST /leaves` (type `sick` or `function`, dates, reason, optional medical certificate / proof). Overlapping leave of the same type is refused.
- **Routing:** sick leave goes to the TG (then CA, then HOD); function leave goes to the CA (then TG, then HOD). A reviewer who is on leave is forwarded to the substitute or HOD.
- **Decision:** the assigned reviewer (or HOD) approves or rejects at `POST /leaves/{id}/decide`. Everything is written to the audit log.
- **Hackathons:** when a team is fully approved, every active member automatically gets an approved function leave for the team's dates. If the team's dates change, those leaves are removed and recreated on re-approval.
- **Subject teachers** are notified when leave is approved, and `GET /me/subject-attendance?on=YYYY-MM-DD` shows each student's attendance with the sick or function leave that covers that date.
- Leave is shown beside attendance; it does not change the stored attendance percentages.

## Profiles
`GET /me/profile` works for every role. Students see mentors, attendance per subject, hackathon quota and teams. Staff see subjects taught, mentee counts, pending work and leave status. `PATCH /me/profile` updates the phone number.

## Tests
```bash
cd backend
python -m pytest -q
```

## Automation layer (autopilot + connected channels)
Goal: people only handle what needs judgement. Agent center shows the **automation rate** (share of decisions made without a person, target 95%).

| Agent | What it automates |
|---|---|
| Autopilot | Clean fast-route teams clear Subject, TG and CA stages by themselves; purchases up to Rs 2,000 with an invoice; event requests with clear attendance; sick leave up to 2 days with a certificate; teams complete when every certificate is verified |
| Chaser | Unanswered invites, draft teams close to the event, missing certificates (then coordinator), idle leave requests |
| Attendance Watch | Upload or drop an .xlsx in `data/inbox/attendance/`; warns low-attendance students and their TG |
| Certificate Verification | Reads the PDF, checks student and event name |
| Calendar | `.ics` attached to the approval email, `GET /teams/{id}/calendar.ics`, private subscription link `GET /me/calendar-link` |
| Event Discovery | `POST /hackathons/from-url`, `/from-text`, and `EVENT_FEEDS` calendars; dedupes and announces |
| Digest | One daily summary per approver (no email when nothing is waiting) |
| Assistant | `POST /assistant/chat` and the Telegram bot: own attendance, team, leave, requests, policy answers with citations; proposes a request, never files one itself |
| Delivery | Outbox for email (SMTP), Telegram, Slack/Teams/Discord webhook; retries 3 times |

**Guard rails:** slow (in-person) route, flagged members, grievances, anything the Auditor questions, low classification confidence and prompt injection are never automatic. Every automatic decision is logged as `Auto-...`; `POST /requests/{id}/reopen` takes back an automatic request approval. HOD sign-off stays human unless `AUTOPILOT=full`. Set `AUTOPILOT=off` for the old fully manual behaviour.

**Setup:** copy the new variables from `backend/.env.example`. Channels you leave blank are skipped. For Telegram: create a bot with BotFather, set `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME`, a public https `API_PUBLIC_URL`, then HOD calls `POST /automation/telegram/register`. Change `SECRET_KEY`: the Telegram webhook secret derives from it. New tables are created automatically; no existing table changed.

## Not built yet
Poster image generation, WhatsApp, and re-checking teams already in review when attendance changes.
