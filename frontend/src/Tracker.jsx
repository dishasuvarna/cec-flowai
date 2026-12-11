export default function Tracker({ app }) {
  return (
    <div className="card">
      <div className="row"><b>{app.event_name}</b><span className={`badge ${app.status}`}>{app.status}</span></div>
      <p className="muted small">{app.team_name} · {app.start_date} → {app.end_date}</p>
      <ol className="steps flow">
        {(app.flow || []).map((f) => (
          <li key={f.step} className={f.status}>
            <b>{f.step}. {f.label}</b><span className="badge">{f.status.replace("_", " ")}</span>
            {f.detail && <div className="small muted">{f.detail}</div>}
            {f.approvals.length > 0 && (
              <ul className="small">
                {f.approvals.map((s) => (
                  <li key={s.id} className={s.status}>
                    {s.role.replace("_", " ")} {s.context && <i>({s.context})</i>} — {s.approver}
                    <span className="badge">{s.status}</span>{s.remarks && <div>“{s.remarks}”</div>}
                  </li>))}
              </ul>)}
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
