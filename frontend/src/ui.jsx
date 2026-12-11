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

export const Status = ({ value }) => (
  <span className={`pill ${value}`}>{(value || "").replaceAll("_", " ")}</span>
);

export async function downloadFile(path, filename) {
  const url = URL.createObjectURL(await api(path));
  Object.assign(document.createElement("a"), { href: url, download: filename }).click();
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
        {team.route === "fast" ? "Fast Route (>=85% attendance)" : "Slow Route (Meet TG & CA in person first)"}
      </div>
      <ol className="track">
        {stages.map((s, i) => (
          <li key={s} className={i < done ? "done" : i === done ? "now" : ""}>{NAMES[s]}</li>
        ))}
      </ol>
    </div>
  );
}
