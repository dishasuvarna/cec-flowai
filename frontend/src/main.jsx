import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, token } from "./api";
import { Avatar, Empty, Icon, useAction, useData } from "./ui";
import Student, { StudentLeave, StudentRequests } from "./Student";
import { Approver, Attendance, CoordinatorRequests, LeaveRequests, Mentees, SubjectAttendanceView, Tracking } from "./Staff";
import Profile, { ROLE_LABELS } from "./Profile";
import { DEMO_GROUPS, DEMO_PASSWORD } from "./demoAccounts";
import "./style.css";

function Alerts() {
  const [list, reload] = useData("/notifications");
  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Inbox</div>
          <h1>Notifications</h1>
          <p>Approvals, date changes and certificates</p>
        </div>
        <button className="plain sm" onClick={reload}><Icon name="refresh" size={14} /> Refresh</button>
      </div>
      <section className="card">
        {list.length === 0 && <Empty icon="bell">You are all caught up.</Empty>}
        <ul className="notif">
          {list.map((n) => (
            <li key={n.id}>
              <span>{n.message}</span>
              <small>{new Date(n.created_at + "Z").toLocaleString()}</small>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

const DEMO_ON = import.meta.env.VITE_DEMO_LOGINS !== "false";

function Login({ onDone }) {
  const [mode, setMode] = useState("student"); // student | faculty
  const [run, note, busy] = useAction();
  const [loginId, setLoginId] = useState("");
  const [aadhaar, setAadhaar] = useState("");

  const submit = (e) => {
    e.preventDefault();
    run(async () => {
      token.set((await api("/auth/login", { login: loginId, aadhaar })).token);
      await onDone();
    });
  };
  const pick = (m) => { setMode(m); setLoginId(""); setAadhaar(""); };
  const demoLogin = (id) => run(async () => {
    token.set((await api("/auth/login", { login: id, password: DEMO_PASSWORD })).token);
    await onDone();
  });

  return (
    <div className="login-wrap">
      <main className="login-card">
        <div className="login-brand">
          <div className="sb-logo">CEC</div>
          <div><strong>FlowAI</strong><small>Canara Engineering College</small></div>
        </div>
        <h1>Sign in</h1>
        <p className="sub">Use your college ID and Aadhaar number.</p>
        <div className="seg" role="group" aria-label="Login role">
          <button type="button" aria-pressed={mode === "student"} onClick={() => pick("student")}>Student</button>
          <button type="button" aria-pressed={mode === "faculty"} onClick={() => pick("faculty")}>Faculty</button>
        </div>
        <form onSubmit={submit}>
          <div className="row">
            <label>
              {mode === "student" ? "USN" : "VTU ID"}
              <input value={loginId} onChange={(e) => setLoginId(e.target.value)} autoComplete="username"
                placeholder={mode === "student" ? "e.g. 4CB24CS041" : "e.g. 4JKIS0016209"} required />
            </label>
            <label>
              Aadhaar number
              <input value={aadhaar} onChange={(e) => setAadhaar(e.target.value)} inputMode="numeric"
                placeholder="12 digits, spaces optional" required />
            </label>
          </div>
          <div className="actions">
            <button style={{ width: "100%", padding: "10px 15px" }} disabled={busy}>
              {busy ? "Verifying..." : "Continue"}
            </button>
          </div>
        </form>
        {note}
        {DEMO_ON && (
          <section className="demo-box" aria-label="Demo accounts">
            <div className="demo-head">Demo accounts <small>one-click sign in</small></div>
            {DEMO_GROUPS.map((g) => (
              <details className="demo-group" key={g.title} open={g.items.length <= 4}>
                <summary className="demo-title">{g.title}</summary>
                <div className="demo-list">
                  {g.items.map((d) => (
                    <button type="button" className="demo-chip" key={g.title + d.id} disabled={busy} onClick={() => demoLogin(d.id)}>
                      <strong>{d.name}</strong><small>{d.tag}</small>
                    </button>
                  ))}
                </div>
              </details>
            ))}
          </section>
        )}
        <p className="login-foot">Department of Computer Science and Engineering</p>
      </main>
    </div>
  );
}

// [label, icon, element]; section headings are plain strings
function buildTabs(me) {
  const approver = [["Approvals", "check", <Approver me={me} />], ["My students", "users", <Mentees />], ["Subject attendance", "file", <SubjectAttendanceView />], ["Leave requests", "inbox", <LeaveRequests me={me} />]];
  const byRole = {
    student: ["Work", ["Hackathons", "flag", <Student me={me} />], ["Requests", "inbox", <StudentRequests />], ["Leave", "user", <StudentLeave />]],
    teacher: ["Work", ...approver],
    tg: ["Work", ...approver],
    ca: ["Work", ...approver],
    hod: ["Work", ...approver, ["Approved teams", "flag", <Tracking role="hod" />], ["Attendance upload", "upload", <Attendance />]],
    coordinator: ["Work", ["Approved teams", "flag", <Tracking role="coordinator" />], ["Requests", "inbox", <CoordinatorRequests />]],
  };
  return [...byRole[me.role], "Account", ["Notifications", "bell", <Alerts />], ["Profile", "user", <Profile />]];
}

function App() {
  const [me, setMe] = useState(null);
  const [active, setActive] = useState(null);
  const [waiting, setWaiting] = useState(0);
  const load = () => api("/me").then(setMe);
  useEffect(() => { if (token.get()) load().catch(() => {}); }, []);
  const staff = me && ["teacher", "tg", "ca", "hod"].includes(me.role);
  useEffect(() => {
    if (!staff) return undefined;
    const count = () => Promise.all([api("/approvals/pending"), api("/requests")])
      .then(([a, r]) => setWaiting(a.length + r.filter((x) => ["pending", "meet_in_person"].includes(x.status)).length), () => {});
    count();
    const t = setInterval(count, 10000);
    return () => clearInterval(t);
  }, [staff]);
  if (!me) return <Login onDone={load} />;

  const items = buildTabs(me);
  const pages = items.filter((x) => Array.isArray(x));
  const current = pages.find((p) => p[0] === active) || pages[0];

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="sb-brand">
          <div className="sb-logo">CEC</div>
          <div>
            <strong>FlowAI</strong>
            <small>Dept. of CSE</small>
          </div>
        </div>
        <nav className="sb-nav" aria-label="Main">
          {items.map((it) => typeof it === "string"
            ? <div className="sb-label" key={it}>{it}</div>
            : (
              <button key={it[0]} aria-current={it[0] === current[0]} onClick={() => setActive(it[0])}>
                <Icon name={it[1]} /> {it[0]}
                {it[0] === "Approvals" && waiting > 0 && <span className="count-badge">{waiting}</span>}
              </button>
            ))}
        </nav>
        <div className="sb-user">
          <button className="who" onClick={() => setActive("Profile")} title="Open profile">
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <Avatar name={me.name} />
              <div style={{ minWidth: 0 }}>
                <strong>{me.name}</strong>
                <small>{me.usn || ROLE_LABELS[me.role]}</small>
              </div>
            </div>
          </button>
          <button className="icon-btn" title="Sign out" aria-label="Sign out" onClick={() => { token.set(null); location.reload(); }}>
            <Icon name="logout" size={17} />
          </button>
        </div>
      </aside>
      <main className="content" key={current[0]}>{current[2]}</main>
    </div>
  );
}

createRoot(document.getElementById("root")).render(<StrictMode><App /></StrictMode>);
