# Backend (FastAPI)

```bash
cd backend
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # Windows: copy .env.example .env
python seed.py                    # demo data, password for all: password123
uvicorn app.main:app --reload     # http://localhost:8000  (API docs at /docs)
```

To use local SQLite instead of Neon, delete the `DATABASE_URL` line in `.env` (a `dev.db` file is created).

Tests: `python -m pytest -q`

Attendance upload: HOD calls `POST /admin/attendance/upload` with an Excel file of columns
`usn | subject_code | percent` (see `data/dummy_attendance.xlsx`).
