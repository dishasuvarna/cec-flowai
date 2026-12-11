export default function Tracker({ app }) {
  return (
    <div className="card">
      <div className="row"><b>{app.event_name}</b><span className={`badge ${app.status}`}>{app.status}</span></div>
      <p className="muted small">{app.team_name} · {app.start_date} → {app.end_date}</p>
      <ol className="steps">
        {(app.steps || []).map((s) => (
          <li key={s.id} className={s.status}>
            <b>{s.role.replace("_", " ")}</b> {s.context && <i>({s.context})</i>} — {s.approver}
            <span className="badge">{s.status}</span>{s.remarks && <div className="small">“{s.remarks}”</div>}
          </li>))}
      </ol>
      {app.ai_advisory?.summary && (
        <details><summary>AI advisory (not a decision)</summary>
          <p>{app.ai_advisory.summary}</p>
          <p className="small">Type: {app.ai_advisory.event_type}</p>
          <ul>{(app.ai_advisory.policy_citations || []).map((c) => <li key={c.chunk_id} className="small">{c.source} {c.section}</li>)}</ul>
          <ul>{(app.ai_advisory.suggested_tasks || []).map((t, i) => <li key={i} className="small">{t}</li>)}</ul>
        </details>)}
    </div>
  );
}
