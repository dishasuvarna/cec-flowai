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
Demo logins (password `demo1234`): student `1CE22CS001` (lead), team members `1CE22CS002/003`, `1CE22CS004` is attendance-ineligible;
faculty `F001` Advisor, `F002/F003` Subject, `F004` Tech Coord, `F005` Mentor, `F006` HOD, `F007` Dean, `F008` Principal; admin `admin1`.
Demo flow: student submits (tick financial support to trigger Dean+Principal) → log in as F001…F008 in order → approve.

## Status (honest)
Written without a runnable Django env, so **not executed yet**: run `makemigrations` and `test` first and fix any small errors.
- Implemented: auth/RBAC, USN verify, mock IMS behind `IMSProvider`, eligibility, timetable-based routing, sequential workflow
  with conditional Dean/Principal, AI pipeline + guard, keyword RAG, parent notifications (stub), hash-chained audit, 3 dashboards.
- Placeholders to confirm from HST-01: `POLICY` values in `config/settings.py` (75% thresholds, financial limits, team size); policy chunks in `seed_mock` are MOCK text.
- TODO: pgvector embeddings in `policies/retriever.py`, real IMS provider, email/SMS gateway, DB trigger for audit immutability,
  document upload, permission-letter PDF, admin CRUD for mappings (use `/django-admin/` meanwhile), reminders/escalation, refresh-token handling.
- Security notes: set `SECRET_KEY`, `DEBUG=0`, restrict CORS/hosts in production; JWT is kept in sessionStorage (move to httpOnly cookies for production).
