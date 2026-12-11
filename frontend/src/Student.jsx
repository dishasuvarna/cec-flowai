import { useEffect, useState } from "react";
import { api } from "./api.js";
import Tracker from "./Tracker.jsx";

const blank = { team_name: "", event_name: "", organizer: "", event_type: "OTHER", mode: "OFFLINE", venue: "",
  start_date: "", end_date: "", description: "", financial_support_requested: false, amount_requested: "" };

export default function Student({ me }) {
  const [apps, setApps] = useState([]), [f, setF] = useState(blank), [members, setMembers] = useState([]);
  const [usn, setUsn] = useState(""), [msg, setMsg] = useState(null);
  const load = () => api("/events/").then(setApps);
  useEffect(() => { load(); }, []);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  const addMember = async () => {
    try {
      const r = await api(`/events/verify-usn/?usn=${encodeURIComponent(usn)}`);
      if (r.usn === me.usn || members.some((m) => m.usn === r.usn)) return setMsg({ err: "Already in team" });
      setMembers([...members, r]); setUsn(""); setMsg(null);
    } catch { setMsg({ err: "USN not found" }); }
  };
  const submit = async (e) => {
    e.preventDefault();
    try {
      await api("/events/", { method: "POST", body: { ...f, member_usns: members.map((m) => m.usn) } });
      setF(blank); setMembers([]); setMsg({ ok: "Application submitted" }); load();
    } catch (er) {
      const x = er.data?.ineligible;
      setMsg({ err: er.message + (x ? ": " + Object.entries(x).map(([u, r]) => `${u} (${r.join("; ")})`).join(" | ") : "") });
    }
  };
  return (
    <div className="grid">
      <form className="card" onSubmit={submit}>
        <h2>New external event application</h2>
        <input placeholder="Team name" value={f.team_name} onChange={set("team_name")} required />
        <input placeholder="Event name" value={f.event_name} onChange={set("event_name")} required />
        <input placeholder="Organizer" value={f.organizer} onChange={set("organizer")} required />
        <div className="row"><input type="date" value={f.start_date} onChange={set("start_date")} required />
          <input type="date" value={f.end_date} onChange={set("end_date")} required /></div>
        <div className="row"><select value={f.mode} onChange={set("mode")}><option>OFFLINE</option><option>ONLINE</option></select>
          <input placeholder="Venue" value={f.venue} onChange={set("venue")} /></div>
        <textarea placeholder="Description" value={f.description} onChange={set("description")} />
        <label><input type="checkbox" checked={f.financial_support_requested} onChange={set("financial_support_requested")} /> Request financial support</label>
        {f.financial_support_requested && <input type="number" placeholder="Amount (₹)" value={f.amount_requested} onChange={set("amount_requested")} />}
        <h3>Team (you are the lead: {me.usn})</h3>
        <div className="row"><input placeholder="Member USN" value={usn} onChange={(e) => setUsn(e.target.value)} />
          <button type="button" onClick={addMember}>Verify & add</button></div>
        <ul>{members.map((m) => <li key={m.usn}>{m.usn} — {m.name} ({m.class})</li>)}</ul>
        {msg?.err && <div className="err">{msg.err}</div>}{msg?.ok && <div className="ok">{msg.ok}</div>}
        <button>Submit application</button>
      </form>
      <div><h2>My applications</h2>{apps.length ? apps.map((a) => <Tracker key={a.id} app={a} />) : <p className="muted">None yet.</p>}</div>
    </div>
  );
}
