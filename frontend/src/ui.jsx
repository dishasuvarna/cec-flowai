import { useCallback, useEffect, useState } from "react";
import { api } from "./api";

export function useData(path) {
  const [data, setData] = useState([]);
  const [error, setError] = useState("");
  const reload = useCallback(() => api(path).then(setData, (e) => setError(e.message)), [path]);
  useEffect(() => { reload(); }, [reload]);
  return [data, reload, error];
}

export function useAction(after) {
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn, ok) => {
    setBusy(true); setMsg(null);
    try { await fn(); if (ok) setMsg({ text: ok }); await after?.(); }
    catch (e) { setMsg({ text: e.message, bad: true }); }
    setBusy(false);
  };
  const note = msg?.text && <p role="status" className={msg.bad ? "msg bad" : "msg"}>{msg.text}</p>;
  return [run, note, busy];
}

export function Form({ fields, label, onSubmit }) {
  return (
    <form className="row" onSubmit={(e) => { e.preventDefault(); onSubmit(Object.fromEntries(new FormData(e.target)), e.target); }}>
      {fields.map(([name, text, type = "text"]) => (
        <label key={name}>{text}<input name={name} type={type} required /></label>
      ))}
      <button>{label}</button>
    </form>
  );
}

const sentence = (v = "") => {
  const t = v.replaceAll("_", " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
};

export const Status = ({ value }) => (
  <span className={`pill ${value}`}>{sentence(value)}</span>
);

export async function downloadFile(path, filename) {
  const blob = await api(path);
  const url = URL.createObjectURL(blob);
  const ext = { "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp" }[blob.type];
  Object.assign(document.createElement("a"), { href: url, download: ext ? filename.replace(/\.pdf$/i, ext) : filename }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const ROUTES = { fast: ["subject", "tg", "ca", "hod"], slow: ["tg", "ca", "subject", "hod"] };
const NAMES = { subject: "Subject Teachers", tg: "Teacher Guardian", ca: "Class Advisor", hod: "HOD" };

export function Track({ team }) {
  if (!team.route) return null;
  const stages = ROUTES[team.route];
  const done = ["approved", "completed"].includes(team.status) ? 4 : stages.indexOf(team.stage);
  return (
    <div className="route-box">
      <div className="route-badge">
        {team.route === "fast" ? "Fast route · attendance 85% or above" : "Slow route · TG and CA meet flagged students first"}
      </div>
      <ol className="track">
        {stages.map((s, i) => (
          <li key={s} className={i < done ? "done" : i === done ? "now" : ""}>{NAMES[s]}</li>
        ))}
      </ol>
    </div>
  );
}

// ---------------------------------------------------------------- icons
const PATHS = {
  user: <><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" /><circle cx="12" cy="7" r="4" /></>,
  users: <><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" /><circle cx="9" cy="7" r="4" /><path d="M22 21v-2a4 4 0 0 0-3-3.87" /><path d="M16 3.13a4 4 0 0 1 0 7.75" /></>,
  bell: <><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9" /><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" /></>,
  flag: <><path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z" /><line x1="4" x2="4" y1="22" y2="15" /></>,
  inbox: <><polyline points="22 12 16 12 14 15 10 15 8 12 2 12" /><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z" /></>,
  check: <><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" /><polyline points="22 4 12 14.01 9 11.01" /></>,
  tick: <polyline points="20 6 9 17 4 12" />,
  alert: <><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" /><line x1="12" x2="12" y1="9" y2="13" /><line x1="12" x2="12.01" y1="17" y2="17" /></>,
  upload: <><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><polyline points="17 8 12 3 7 8" /><line x1="12" x2="12" y1="3" y2="15" /></>,
  shield: <path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z" />,
  cpu: <><rect x="4" y="4" width="16" height="16" rx="2" /><rect x="9" y="9" width="6" height="6" /><path d="M15 2v2M15 20v2M2 15h2M2 9h2M20 15h2M20 9h2M9 2v2M9 20v2" /></>,
  logout: <><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" /><polyline points="16 17 21 12 16 7" /><line x1="21" x2="9" y1="12" y2="12" /></>,
  refresh: <><path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8" /><path d="M21 3v5h-5" /><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16" /><path d="M8 16H3v5" /></>,
  play: <polygon points="6 3 20 12 6 21 6 3" />,
  mail: <><rect x="2" y="4" width="20" height="16" rx="2" /><path d="m22 7-10 5L2 7" /></>,
  phone: <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.13.96.36 1.9.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.91.34 1.85.57 2.81.7A2 2 0 0 1 22 16.92z" />,
  arrow: <><line x1="5" x2="19" y1="12" y2="12" /><polyline points="12 5 19 12 12 19" /></>,
  file: <><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><polyline points="14 2 14 8 20 8" /><line x1="16" x2="8" y1="13" y2="13" /><line x1="16" x2="8" y1="17" y2="17" /></>,
};

export function Icon({ name, size = 18 }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{PATHS[name]}</svg>
  );
}

export function initials(name = "") {
  const words = name.replace(/^(Dr|Mr|Ms|Mrs)\.?\s+/i, "").split(" ").filter(Boolean);
  return words.slice(0, 2).map((w) => w[0].toUpperCase()).join("") || "U";
}

export function Avatar({ name, size = 34 }) {
  let h = 0;
  for (const c of name || "") h = (h * 31 + c.charCodeAt(0)) % 360;
  return <div className="avatar" style={{ "--h": h, "--s": `${size}px` }}>{initials(name)}</div>;
}

export function Empty({ icon = "inbox", children }) {
  return <div className="empty"><Icon name={icon} size={28} /><div>{children}</div></div>;
}

export function timeAgo(iso) {
  if (!iso) return "never";
  const secs = Math.max(0, (Date.now() - new Date(iso + (iso.endsWith("Z") ? "" : "Z")).getTime()) / 1000);
  if (secs < 60) return "just now";
  if (secs < 3600) return `${Math.floor(secs / 60)} min ago`;
  if (secs < 86400) return `${Math.floor(secs / 3600)} h ago`;
  return `${Math.floor(secs / 86400)} d ago`;
}

// ---------------------------------------------------------------- multi-agent trace
// Accepts live steps ({agent, action, detail, confidence, ms, status}) or audit rows ({agent_name, action, details}).
export function normalizeStep(x) {
  if (x.agent) return x;
  const m = (x.details || "").match(/\s*\[(\d+)% confident\]$/);
  return {
    agent: x.agent_name, action: x.action,
    detail: (x.details || "").replace(/\s*\[\d+% confident\]$/, ""),
    confidence: m ? Number(m[1]) / 100 : null, ms: null,
    status: /below|short|No attendance|overdue|Escalated|Nudged|need a meeting/i.test(`${x.action} ${x.details}`) ? "warn" : "ok",
  };
}

export function AgentTrace({ steps, title = "What the agents did" }) {
  if (!steps?.length) return null;
  return (
    <div className="trace-card">
      <h3><Icon name="cpu" size={15} /> {title}</h3>
      <ol className="trace">
        {steps.map(normalizeStep).map((s, i) => (
          <li key={i} className={s.status}>
            <span className="node"><Icon name={s.status === "ok" ? "tick" : "alert"} size={12} /></span>
            <div>
              <div className="head">
                <span className="agent-chip">{s.agent}</span>
                <b>{s.action}</b>
                {s.confidence != null && (
                  <span className="conf">
                    <span className="meter"><i style={{ width: `${Math.round(s.confidence * 100)}%` }} /></span>
                    {Math.round(s.confidence * 100)}%
                  </span>
                )}
                {s.ms != null && <span className="ms">{s.ms} ms</span>}
              </div>
              {s.detail && <div className="detail">{s.detail}</div>}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

// lazily loads the saved audit trail of one request
export function RequestTrace({ id }) {
  const [steps, setSteps] = useState(null);
  return (
    <details onToggle={(e) => { if (e.target.open && !steps) api(`/requests/${id}/trace`).then(setSteps, () => setSteps([])); }}>
      <summary>View agent trail</summary>
      {steps && <AgentTrace steps={steps} title="Agent trail" />}
    </details>
  );
}


// AI brief for the reviewer: Copilot summary + suggestion, Auditor second opinion, cited policy clauses.
export function ReviewerBrief({ id }) {
  const [items, setItems] = useState(null);
  useEffect(() => { api(`/requests/${id}/insights`).then(setItems, () => setItems([])); }, [id]);
  if (!items || items.length === 0) return null;
  const cop = items.find((i) => i.agent === "Reviewer Copilot");
  const aud = items.find((i) => i.agent === "Auditor Agent");
  return (
    <div className={`brief ${aud?.needs_attention ? "attention" : ""}`}>
      <div className="brief-head"><Icon name="cpu" size={15} /> AI brief <span className="meta">advisory only, you decide</span></div>
      {cop && (
        <p><strong>Copilot suggests: {cop.suggestion.replaceAll("_", " ")}.</strong> {cop.summary}
          {cop.source === "llm" && <span className="tag">LLM</span>}</p>
      )}
      {[...(cop?.flags || []), ...(aud?.flags || [])].length > 0 && (
        <ul className="brief-flags">
          {(cop?.flags || []).map((f, i) => <li key={`c${i}`}>{f}</li>)}
          {(aud?.flags || []).map((f, i) => <li key={`a${i}`} className="auditor"><b>Auditor:</b> {f}</li>)}
        </ul>
      )}
      {aud && !aud.needs_attention && <p className="meta">Auditor agrees: no conflicts found.</p>}
      {cop?.citations?.length > 0 && (
        <details><summary>Policy clauses used ({cop.citations.length})</summary>
          {cop.citations.map((c, i) => <p key={i} className="meta"><strong>{c.code} cl.{c.clause_no}</strong>: {c.text}</p>)}
        </details>
      )}
    </div>
  );
}


// Raw per-subject attendance as small chips. No minimum, average or pass/fail colouring.
export function SubjectAttendance({ items }) {
  if (!items || items.length === 0) return <span className="meta">No attendance uploaded</span>;
  return (
    <div className="att-chips">
      {items.map((a) => <span key={a.code} className="chip" title={a.name || a.code}>{a.code} <strong>{a.percent}%</strong></span>)}
    </div>
  );
}
