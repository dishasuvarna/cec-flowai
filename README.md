# CEC FlowAI — Starter (HST-01 external event permission)

Multi-agent institutional workflow prototype. **AI advises; deterministic rules decide.**

## Run
```bash
docker compose up -d db                      # PostgreSQL (pgvector image)
cd backend && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py makemigrations accounts academics ims events workflow policies agents notifications audit
python manage.py migrate && python manage.py seed_mock
python manage.py test                        # eligibility + workflow tests
python manage.py runserver                   # :8000
cd ../frontend && npm install && npm run dev # :5173
```
Demo logins (password `demo1234`, run `python manage.py seed_mock --roster` to print every faculty login):
- Students: `4CB24CS001` (V-A, lead), `4CB24CS025` (V-A, different mentor), `4CB24CS066` (V-B → adds a second Class Advisor),
  `4CB24CS030` is attendance-ineligible (60% < 85%, blocked at step 2), `4CB23CS001` (VII-A), `4CB25CS001` (III-A).
- Faculty: `F001` HOD, `F002` Technical Coordinator, `F003` Dean, `F004` Principal (all **placeholders**, see below), `F101…F121` timetable faculty,
  `F201…F222` mentors from the allotment list, `F900` unrelated faculty. Class Advisors: III-A `F101`, III-B `F108`, V-A `F114`, V-B `F106`, VII-A `F120`, VII-B `F115`. Admin `admin1`.
- Demo flow: log in as `4CB24CS001`, submit an event on a **Monday** (e.g. 2026-12-14; subject faculty are picked from the timetable weekday),
  tick financial support to trigger Dean + Principal, add `4CB24CS066` to see two Class Advisors. Then log in as the approvers shown in the tracker, in order.

## Dataset (`backend/apps/academics/seed_data.py`)
`seed_mock` loads the CEC documents: six Form-4A time tables (sem III/V/VII, sections A and B, AY 2026-27) → sections, class advisors, subjects,
instructors and 212 timetable slots; and the mentor/mentee allotment list → mentor lookup by USN range (`mentor_for_usn`). Assumptions:
- The time tables say *Information Science & Engineering*, the mentor list and USNs are *CSE*; everything is attached to one department (`DEPT`) so HOD / Tech Coordinator routing works. Change `DEPT` if needed.
- Every instructor listed for a course is routed for that course's slots (theory and lab). Remedial, Mentoring (TG), activities, NSS/PE/Yoga/Music and "SET" (no instructor listed) create no approval.
- HOD, Technical Coordinator, Dean and Principal are not named in the documents → placeholders. Replace via `/django-admin/` (RoleAssignment).
- C sections (and sem I/II/IV/VI/VIII) have no time table or advisor in the dataset, so a team from them fails with "No Class Advisor mapped".
- Only 6 demo students are seeded (names are generic); the allotment list gives USN ranges but not student names or sections, so a full roster still has to be imported.

## Approval flow (9 steps)
| # | Step | Type |
|---|------|------|
| 1 | Student submits one team application | system |
| 2 | Automatic attendance verification through IMS (ineligible members block submission) | system |
| 3 | Academic Advisor / Class Advisor (CA) – verifies all participating students (one approval per distinct advisor, so mixed-section teams work) | human |
| 4 | Subject-wise faculty – chosen from the timetable for the event dates | human |
| 5 | Technical Coordinator | human |
| 6 | Mentor | human |
| 7 | HOD – final departmental approval | human |
| 8 | Dean / Principal – only when financial support or other special requirements apply (`special_approval_reasons` in `workflow/service.py`) | human, conditional |
| 9 | Final notification (students + parents) and hash-chained audit record (`APPLICATION_FINALIZED`) | system |

Each step waits for the previous one; parallel approvers inside a step (several advisors/faculty/mentors) must all approve. A rejection
(remarks mandatory) skips the rest and goes straight to step 9. The API returns the timeline as `flow` on every application; the UI renders it in `Tracker.jsx`.

## Status (honest)
Written without a runnable Django env, so **not executed yet**: run `makemigrations` and `test` first and fix any small errors.
- Implemented: auth/RBAC, USN verify, mock IMS behind `IMSProvider`, eligibility, timetable-based routing, sequential workflow
  with conditional Dean/Principal, AI pipeline + guard, keyword RAG, parent notifications (stub), hash-chained audit, 3 dashboards.
- Placeholders to confirm from HST-01: `POLICY` values in `config/settings.py` (85% overall from the request form; per-subject 85% unconfirmed, financial limits, team size); policy chunks in `seed_mock` are MOCK text.
- TODO: pgvector embeddings in `policies/retriever.py`, real IMS provider, email/SMS gateway, DB trigger for audit immutability,
  document upload, permission-letter PDF, admin CRUD for mappings (use `/django-admin/` meanwhile), reminders/escalation, refresh-token handling.
- Security notes: set `SECRET_KEY`, `DEBUG=0`, restrict CORS/hosts in production; JWT is kept in sessionStorage (move to httpOnly cookies for production).
