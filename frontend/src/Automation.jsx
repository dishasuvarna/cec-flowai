import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { AgentTrace, Icon, Status, timeAgo, useAction } from "./ui";

// small loader for endpoints that return one object (useData assumes a list)
function useObj(path, enabled = true) {
  const [data, setData] = useState(null);
  const reload = useCallback(() => (enabled ? api(path).then(setData, () => setData(null)) : Promise.resolve()), [path, enabled]);
  useEffect(() => { reload(); }, [reload]);
  return [data, reload];
}

const MODES = {
  off: ["Off", "Every step waits for a person."],
  safe: ["Safe", "Agents clear routine steps. HOD sign-off and anything flagged stay with a person."],
  full: ["Full", "Like Safe, and the HOD stage of a clean team is automatic too."],
};

// ---------------------------------------------------------------- how much the agents did
export function AutomationRate() {
  const [m, reload] = useObj("/automation/metrics");
  if (!m) return null;
  const pct = m.decisions.percent;
  const reached = pct != null && pct >= m.target_percent;
  return (
    <section className="card">
      <div className="card-head">
        <div>
          <h2>Automation rate</h2>
          <p className="meta">Share of decisions made by agents without a person, last {m.days} days. Autopilot is <b>{MODES[m.mode]?.[0] || m.mode}</b>.</p>
        </div>
        <button className="plain sm" onClick={reload}><Icon name="refresh" size={14} /> Refresh</button>
      </div>
      <div className="rate">
        <div className="rate-num">{pct == null ? "No data yet" : `${pct}%`}</div>
        <div className="rate-bar" role="img" aria-label={`Automation ${pct ?? 0} percent, target ${m.target_percent} percent`}>
          <i style={{ width: `${pct ?? 0}%` }} className={reached ? "reached" : ""} />
          <span className="target" style={{ left: `${m.target_percent}%` }} title={`Target ${m.target_percent}%`} />
        </div>
        <p className="meta">
          {m.decisions.automatic} automatic, {m.decisions.human} by people. Target {m.target_percent}%.
          {" "}Across every logged step (routing, checks, reminders, delivery) agents did {m.process.percent ?? 0}% of the work.
        </p>
      </div>
      <table>
        <thead><tr><th>Work</th><th>Automatic</th><th>By a person</th><th>Automation</th></tr></thead>
        <tbody>
          {m.by_kind.map((k) => (
            <tr key={k.kind}><td>{k.kind}</td><td>{k.automatic}</td><td>{k.human}</td><td>{k.percent == null ? "-" : `${k.percent}%`}</td></tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

// ---------------------------------------------------------------- autopilot switches
export function AutopilotSettings({ me }) {
  const [s, reload] = useObj("/automation/settings");
  const [form, setForm] = useState(null);
  const [run, note, busy] = useAction(reload);
  useEffect(() => { if (s) setForm(s); }, [s]);
  if (!form) return null;
  const hod = me.role === "hod";
  const set = (k, v) => setForm({ ...form, [k]: v });
  return (
    <section className="card">
      <h2>Autopilot</h2>
      <p className="meta">Decides which routine steps agents may clear on their own. Every automatic decision is logged as "Auto-..." and can be audited. {hod ? "" : "Only the HOD can change these."}</p>
      <div className="mode-row" role="radiogroup" aria-label="Autopilot mode">
        {Object.entries(MODES).map(([k, [label, text]]) => (
          <button key={k} type="button" role="radio" aria-checked={form.autopilot === k} className={`mode ${form.autopilot === k ? "on" : ""}`}
            disabled={!hod} onClick={() => set("autopilot", k)}>
            <b>{label}</b><small>{text}</small>
          </button>
        ))}
      </div>
      <div className="row" style={{ marginTop: 14 }}>
        <label>Auto-approve purchases up to (Rs)
          <input type="number" min="0" max="10000" value={form.purchase_auto_limit} disabled={!hod} onChange={(e) => set("purchase_auto_limit", e.target.value)} />
        </label>
        <label>Auto-approve sick leave up to (days)
          <input type="number" min="0" max="7" value={form.sick_leave_auto_days} disabled={!hod} onChange={(e) => set("sick_leave_auto_days", e.target.value)} />
        </label>
        <label>Daily summary hour (UTC)
          <input type="number" min="0" max="23" value={form.digest_hour_utc} disabled={!hod} onChange={(e) => set("digest_hour_utc", e.target.value)} />
        </label>
        {hod && <button disabled={busy} onClick={() => run(() => api("/automation/settings", form, "PUT"), "Settings saved")}>Save</button>}
      </div>
      {note}
    </section>
  );
}

// ---------------------------------------------------------------- connections (HOD / coordinator)
export function Connections({ me }) {
  const [c] = useObj("/automation/connections");
  const [box, reloadBox] = useObj("/automation/outbox");
  const [res, setRes] = useState(null);
  const [run, note, busy] = useAction(reloadBox);
  const hod = me.role === "hod";
  if (!c) return null;
  const rows = [
    ["Email (SMTP)", c.email.configured, c.email.configured ? `Sending as ${c.email.from}` : "Set SMTP_HOST, SMTP_USER, SMTP_PASSWORD in backend/.env"],
    ["Telegram bot", c.telegram.configured, c.telegram.configured ? (c.telegram.bot ? `@${c.telegram.bot}` : "Connected") : "Set TELEGRAM_BOT_TOKEN"],
    ["Slack / Teams / Discord", c.webhook.configured, c.webhook.configured ? "Department channel connected" : "Set WEBHOOK_URL (an incoming webhook)"],
    ["AI model", c.llm.enabled, c.llm.enabled ? "LLM agents on" : "Running on rules; set ANTHROPIC_API_KEY for the LLM agents"],
    ["Event calendar feeds", c.event_feeds > 0, c.event_feeds ? `${c.event_feeds} feed(s) polled every 6 hours` : "Set EVENT_FEEDS to one or more .ics URLs"],
  ];
  return (
    <section className="card">
      <div className="card-head">
        <div><h2>Connections</h2><p className="meta">Where the agents can reach people and pick up work. Unconnected channels are skipped quietly.</p></div>
        {hod && (
          <div className="actions" style={{ margin: 0 }}>
            <button className="plain sm" disabled={busy} onClick={() => run(async () => setRes(await api("/automation/test", {})), "Test message sent")}>Send test</button>
            <button className="plain sm" disabled={busy} onClick={() => run(async () => setRes(await api("/automation/inbox/scan", {})), "Attendance inbox scanned")}>Scan attendance inbox</button>
            <button className="plain sm" disabled={busy} onClick={() => run(async () => setRes(await api("/agents/digest", {})), "Daily summaries sent")}>Send summaries now</button>
          </div>
        )}
      </div>
      {note}
      {res && <p className="meta">Result: {JSON.stringify(res)}</p>}
      <ul className="conn">
        {rows.map(([name, on, text]) => (
          <li key={name}><span className={`dot ${on ? "on" : ""}`} aria-hidden="true" /><b>{name}</b><span className="meta">{on ? "Connected" : "Not connected"} - {text}</span></li>
        ))}
        <li><span className="dot on" aria-hidden="true" /><b>Attendance inbox</b><span className="meta">Drop an .xlsx into {c.inbox} and it is imported within 5 minutes</span></li>
      </ul>
      {box && box.length > 0 && (
        <details>
          <summary>Recent outgoing messages ({box.length})</summary>
          <table>
            <thead><tr><th>Channel</th><th>To</th><th>Message</th><th>Status</th></tr></thead>
            <tbody>{box.map((o) => (
              <tr key={o.id}><td>{o.channel}</td><td>{o.to}</td><td>{o.body}<small>{timeAgo(o.created_at + "Z")}{o.error ? ` - ${o.error}` : ""}</small></td>
                <td><Status value={o.status === "sent" ? "approved" : o.status === "failed" ? "rejected" : "pending"} /></td></tr>
            ))}</tbody>
          </table>
        </details>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- add an event from a link or pasted text
export function EventDiscovery() {
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [out, setOut] = useState(null);
  const [run, note, busy] = useAction();
  const go = (path, body) => run(async () => setOut(await api(path, body)), "Done");
  return (
    <section className="card">
      <h2>Add an event automatically</h2>
      <p className="meta">Paste a link to a hackathon page or its announcement text. The Event Discovery Agent reads the name, organiser and dates, registers it once and tells every student.</p>
      <div className="row">
        <label style={{ flex: 1, minWidth: 240 }}>Event page link
          <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://..." />
        </label>
        <button disabled={busy || !url} onClick={() => go("/hackathons/from-url", { url })}>Read link</button>
      </div>
      <label style={{ display: "flex", flexDirection: "column", gap: 4, marginTop: 12 }}>Or paste the announcement
        <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder={"Name of the Event: ...\nDates: 2027-02-10 to 2027-02-11"} />
      </label>
      <div className="actions"><button className="plain" disabled={busy || text.length < 20} onClick={() => go("/hackathons/from-text", { text })}>Read text</button></div>
      {note}
      {out && <p className="msg">{out.created ? "Added" : "Already registered"}: <b>{out.name}</b>, {out.start_date} to {out.end_date}</p>}
    </section>
  );
}

// ---------------------------------------------------------------- my channels + calendar
export function MyChannels() {
  const [ch, reload] = useObj("/me/channels");
  const [link, setLink] = useState(null);
  const [cal, setCal] = useState(null);
  const [run, note, busy] = useAction(reload);
  if (!ch) return null;
  const copy = (t) => navigator.clipboard?.writeText(t);
  return (
    <section className="card">
      <h2>My channels</h2>
      <p className="meta">Get alerts where you will actually see them, and put approved events in your calendar.</p>
      <ul className="conn">
        <li>
          <span className={`dot ${ch.email.available ? "on" : ""}`} aria-hidden="true" /><b>Email</b>
          <span className="meta">{ch.email.available ? ch.email.address : "Not set up by the college yet"}</span>
          {ch.email.available && (
            <label className="inline"><input type="checkbox" checked={ch.email.enabled} onChange={(e) => run(() => api("/me/channels", { email: e.target.checked }, "PUT"))} /> Send me email</label>
          )}
        </li>
        <li>
          <span className={`dot ${ch.telegram.linked ? "on" : ""}`} aria-hidden="true" /><b>Telegram</b>
          <span className="meta">{!ch.telegram.available ? "Not set up by the college yet" : ch.telegram.linked ? "Connected. You can also ask the bot questions." : "Not connected"}</span>
          {ch.telegram.available && !ch.telegram.linked && (
            <button className="plain sm" disabled={busy} onClick={() => run(async () => setLink(await api("/me/channels/telegram/link", {})))}>Get code</button>
          )}
          {ch.telegram.linked && (
            <label className="inline"><input type="checkbox" checked={ch.telegram.enabled} onChange={(e) => run(() => api("/me/channels", { telegram: e.target.checked }, "PUT"))} /> Send alerts</label>
          )}
        </li>
        <li>
          <span className="dot on" aria-hidden="true" /><b>Calendar</b>
          <span className="meta">A private link for Google Calendar, Outlook or Apple Calendar</span>
          <button className="plain sm" onClick={() => run(async () => setCal((await api("/me/calendar-link")).url))}>Show link</button>
        </li>
      </ul>
      {link && <p className="msg">{link.instruction}</p>}
      {cal && (
        <p className="msg">Add this as "from URL" in your calendar app. Keep it private; anyone with it can see your approved events.<br />
          <code style={{ wordBreak: "break-all" }}>{cal}</code> <button className="plain sm" onClick={() => copy(cal)}>Copy</button></p>
      )}
      {note}
    </section>
  );
}

// ---------------------------------------------------------------- assistant
export function Assistant({ onFiled }) {
  const [log, setLog] = useState([{ who: "bot", text: "Ask me about your attendance, team, leave, requests or any policy. You can also describe something you need and I will help file it." }]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [log]);

  const push = (m) => setLog((l) => [...l, m]);
  const send = async (e) => {
    e.preventDefault();
    const q = text.trim();
    if (!q) return;
    setText(""); push({ who: "me", text: q }); setBusy(true);
    try { push({ who: "bot", ...(await api("/assistant/chat", { message: q })) }); }
    catch (err) { push({ who: "bot", text: err.message, bad: true }); }
    setBusy(false);
  };
  const file = async (p, i) => {
    setBusy(true);
    try {
      const r = await api("/requests", { title: p.title, description: p.description, category: p.category, amount: p.amount });
      setLog((l) => l.map((m, j) => (j === i ? { ...m, proposed: null } : m)));
      push({ who: "bot", text: `Filed as #${r.id} and sent to ${r.assigned_to_name}. Status: ${r.status.replace("_", " ")}.`, trace: r.agent_trace });
      onFiled?.();
    } catch (err) { push({ who: "bot", text: err.message, bad: true }); }
    setBusy(false);
  };

  return (
    <section className="card">
      <h2>Ask the assistant</h2>
      <div className="chat" aria-live="polite">
        {log.map((m, i) => (
          <div key={i} className={`bubble ${m.who} ${m.bad ? "bad" : ""}`}>
            <p>{m.text}</p>
            {m.citations?.length > 0 && <small>Source: {m.citations.map((c) => `${c.code} cl.${c.clause_no}`).join(", ")}</small>}
            {m.proposed && (
              <div className="proposal">
                <b>{m.proposed.category.replaceAll("_", " ")}</b>{m.proposed.amount ? ` - Rs.${m.proposed.amount}` : ""}
                <p className="meta">{m.proposed.description}</p>
                <button className="sm" disabled={busy} onClick={() => file(m.proposed, i)}>File this request</button>
              </div>
            )}
            {m.trace && <AgentTrace steps={m.trace} title="What the agents did" />}
          </div>
        ))}
        <div ref={end} />
      </div>
      <form className="chat-input" onSubmit={send}>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. What is my attendance?" aria-label="Message" maxLength={1000} />
        <button disabled={busy || !text.trim()}>Send</button>
      </form>
    </section>
  );
}
