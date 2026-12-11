import { useEffect, useState } from "react";
import { api } from "./api.js";
import Tracker from "./Tracker.jsx";

export default function Admin() {
  const [d, setD] = useState(null);
  useEffect(() => { api("/admin/overview/").then(setD); }, []);
  if (!d) return null;
  return (
    <div>
      <h2>Overview</h2>
      <div className="row">{Object.entries(d.counts).map(([k, v]) => <div className="card stat" key={k}><b>{v}</b><span>{k}</span></div>)}
        <div className="card stat"><b>{d.audit_chain_valid ? "✔" : "✘"}</b><span>Audit chain</span></div></div>
      <h3>Applications</h3>{d.applications.map((a) => <Tracker key={a.id} app={a} />)}
      <h3>Audit log</h3>
      <table className="small"><thead><tr><th>#</th><th>Time</th><th>Actor</th><th>Action</th><th>Entity</th></tr></thead>
        <tbody>{d.audit.map((r) => <tr key={r.id}><td>{r.id}</td><td>{new Date(r.ts).toLocaleString()}</td><td>{r.actor}</td><td>{r.action}</td><td>{r.entity} {r.entity_id}</td></tr>)}</tbody></table>
    </div>
  );
}
