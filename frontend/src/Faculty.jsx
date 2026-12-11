import { useEffect, useState } from "react";
import { api } from "./api.js";

export default function Faculty() {
  const [items, setItems] = useState([]), [remarks, setRemarks] = useState({}), [err, setErr] = useState("");
  const load = () => api("/approvals/inbox/").then(setItems);
  useEffect(() => { load(); }, []);
  const act = async (id, decision) => {
    try { await api(`/approvals/${id}/act/`, { method: "POST", body: { decision, remarks: remarks[id] || "" } }); setErr(""); load(); }
    catch (e) { setErr(e.message); }
  };
  return (
    <div><h2>Pending approvals</h2>{err && <div className="err">{err}</div>}
      {!items.length && <p className="muted">Nothing pending.</p>}
      {items.map(({ step_id, role, flow_step, context, application: a }) => (
        <div className="card" key={step_id}>
          <div className="row"><b>{a.event_name}</b><span className="badge">Step {flow_step}/9 · {role.replace("_", " ")}</span></div>
          <p className="small">{a.team_name} · {a.organizer} · {a.start_date} → {a.end_date} {context && `· ${context}`}</p>
          {a.financial_support_requested && <p className="small">Financial support: ₹{a.amount_requested}</p>}
          <table className="small"><thead><tr><th>USN</th><th>Name</th><th>Overall %</th><th>Eligible</th></tr></thead>
            <tbody>{a.members.map((m) => <tr key={m.usn}><td>{m.usn}</td><td>{m.name}{m.is_lead && " (lead)"}</td>
              <td>{m.attendance?.overall}</td><td>{m.eligible ? "✔" : "✘"}</td></tr>)}</tbody></table>
          {a.ai_advisory?.summary && <p className="small muted">AI summary (advisory): {a.ai_advisory.summary}</p>}
          <input placeholder="Remarks (required to reject)" value={remarks[step_id] || ""} onChange={(e) => setRemarks({ ...remarks, [step_id]: e.target.value })} />
          <div className="row"><button onClick={() => act(step_id, "APPROVE")}>Approve</button>
            <button className="danger" onClick={() => act(step_id, "REJECT")}>Reject</button></div>
        </div>))}
    </div>
  );
}
