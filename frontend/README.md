# Frontend (React + Vite)

Start the backend first, then:

```bash
cd frontend
npm install
cp .env.example .env     # optional; defaults to http://localhost:8000
npm run dev              # http://localhost:5173
```

`VITE_API_URL` in `.env` points the app at the backend. Change it if the backend is deployed elsewhere.

Production build: `npm run build` (output in `dist/`).
