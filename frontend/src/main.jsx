import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, token } from "./api";
import { useAction, useData } from "./ui";
import Student, { StudentRequests } from "./Student";
import { Approver, Attendance, AuditAndPolicies, CoordinatorRequests, Mentees, Tracking } from "./Staff";
import "./style.css";

const ROLE_LABELS = {
  student: "Student",
  teacher: "Subject Teacher",
  tg: "Teacher Guardian",
  ca: "Class Advisor",
  hod: "Head of Department",
  coordinator: "Technical Coordinator",
};

function Alerts() {
  const [list, reload] = useData("/notifications");
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Notifications</h1>
          <p>Real-time updates on approvals, date changes, and certificates</p>
        </div>
        <button className="plain sm" onClick={reload}>Refresh</button>
      </div>
      <section className="card">
        {list.length === 0 && <p className="meta">No notifications yet.</p>}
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

  return (
    <div className="login-wrap">
      <div className="login-card">
        <div className="login-badge">Canara Engineering College · Dept. of CSE</div>
        <h1>Institutional Workflow Portal</h1>
        <p className="sub">Multi-Agent AI system for hackathon permissions, grievances, and purchase approvals.</p>

        <div className="seg" role="group" aria-label="Login role">
          <button type="button" aria-pressed={mode === "student"} onClick={() => { setMode("student"); setLoginId(""); setAadhaar(""); }}>
            Student Login
          </button>
          <button type="button" aria-pressed={mode === "faculty"} onClick={() => { setMode("faculty"); setLoginId(""); setAadhaar(""); }}>
            Faculty Login
          </button>
        </div>

        <form onSubmit={submit}>
          <div className="row">
            <label>
              {mode === "student" ? "Student USN" : "Faculty VTU ID"}
              <input
                value={loginId}
                onChange={(e) => setLoginId(e.target.value)}
                placeholder={mode === "student" ? "e.g. 4CB24CS041" : "e.g. 4JKIS0016209 or HODCSE001"}
                required
              />
            </label>
            <label>
              Dummy Aadhaar Number (12 digits)
              <input
                value={aadhaar}
                onChange={(e) => setAadhaar(e.target.value)}
                placeholder="12-digit Aadhaar (spaces optional)"
                required
              />
            </label>
          </div>
          <div className="actions">
            <button style={{ width: "100%" }} disabled={busy}>
              {busy ? "Verifying Aadhaar..." : `Sign in as ${mode === "student" ? "Student" : "Faculty"}`}
            </button>
          </div>
        </form>
        {note}
      </div>
    </div>
  );
}

function initials(name = "") {
  return name.split(" ").filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("") || "U";
}

function App() {
  const [me, setMe] = useState(null);
  const [tab, setTab] = useState(0);
  const load = () => api("/me").then(setMe);
  useEffect(() => { if (token.get()) load().catch(() => {}); }, []);
  if (!me) return <Login onDone={load} />;

  const tabs = {
    student: [
      ["Hackathon Permissions", <Student me={me} />],
      ["Grievances & Purchases", <StudentRequests />],
    ],
    teacher: [
      ["Pending Approvals", <Approver me={me} />],
      ["My TG & CA Students", <Mentees />],
      ["Audit Logs & Policies", <AuditAndPolicies />],
    ],
    tg: [
      ["Pending Approvals", <Approver me={me} />],
      ["My TG & CA Students", <Mentees />],
      ["Audit Logs & Policies", <AuditAndPolicies />],
    ],
    ca: [
      ["Pending Approvals", <Approver me={me} />],
      ["My TG & CA Students", <Mentees />],
      ["Audit Logs & Policies", <AuditAndPolicies />],
    ],
    hod: [
      ["Pending Approvals", <Approver me={me} />],
      ["My TG & CA Students", <Mentees />],
      ["Approved Teams", <Tracking role="hod" />],
      ["Attendance Upload", <Attendance />],
      ["Audit Logs & Policies", <AuditAndPolicies />],
    ],
    coordinator: [
      ["Approved Teams", <Tracking role="coordinator" />],
      ["Pending Requests", <CoordinatorRequests />],
      ["Audit Logs & Policies", <AuditAndPolicies />],
    ],
  }[me.role].concat([["Notifications", <Alerts />]]);

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="sb-brand">
          <div className="sb-logo">CEC</div>
          <div>
            <strong>CSE Workflow</strong>
            <small>Hackathon Portal</small>
          </div>
        </div>
        <nav className="sb-nav">
          {tabs.map(([name], i) => (
            <button key={name} aria-current={i === tab} onClick={() => setTab(i)}>{name}</button>
          ))}
        </nav>
        <div className="sb-user">
          <div className="avatar">{initials(me.name)}</div>
          <div className="sb-user-info">
            <strong>{me.name}</strong>
            <small>{me.usn || me.vtu_id || ROLE_LABELS[me.role] || me.role}</small>
          </div>
          <button className="logout-btn" onClick={() => { token.set(null); location.reload(); }}>Exit</button>
        </div>
      </aside>
      <main className="content">{tabs[tab][1]}</main>
    </div>
  );
}

createRoot(document.getElementById("root")).render(<StrictMode><App /></StrictMode>);
