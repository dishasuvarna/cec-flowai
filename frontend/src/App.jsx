import { useEffect, useState } from "react";
import { api, setToken } from "./api.js";
import Student from "./Student.jsx";
import Faculty from "./Faculty.jsx";
import Admin from "./Admin.jsx";

function Login({ onDone }) {
  const [u, setU] = useState(""), [p, setP] = useState(""), [err, setErr] = useState("");
  const go = async (e) => {
    e.preventDefault();
    try { const t = await api("/auth/token/", { method: "POST", body: { username: u, password: p } }); setToken(t.access); onDone(); }
    catch { setErr("Invalid credentials"); }
  };
  return (
    <form className="card login" onSubmit={go}>
      <h1>CEC FlowAI</h1><p className="muted">Canara Engineering College · Workflow Management</p>
      <input placeholder="USN / Employee ID" value={u} onChange={(e) => setU(e.target.value)} />
      <input type="password" placeholder="Password" value={p} onChange={(e) => setP(e.target.value)} />
      {err && <div className="err">{err}</div>}
      <button>Sign in</button>
      <p className="muted small">Demo: 4CB24CS001 / F001 / admin1 — password demo1234</p>
    </form>
  );
}

export default function App() {
  const [me, setMe] = useState(null), [ready, setReady] = useState(false);
  const load = () => api("/me/").then(setMe).catch(() => setMe(null)).finally(() => setReady(true));
  useEffect(() => { load(); }, []);
  if (!ready) return null;
  if (!me) return <Login onDone={load} />;
  const View = { STUDENT: Student, FACULTY: Faculty, ADMIN: Admin }[me.role];
  return (
    <>
      <header><b>CEC FlowAI</b><span>{me.name || me.username} · {me.role}
        <button className="link" onClick={() => { setToken(""); setMe(null); }}>Logout</button></span></header>
      <main><View me={me} /></main>
    </>
  );
}
