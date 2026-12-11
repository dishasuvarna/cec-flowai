import { useEffect, useState } from "react";
import { api } from "./api";
import { AgentTrace, Icon, timeAgo, useAction, useData } from "./ui";

const PIPELINE = [
  ["Intake", false], ["Classification", false], ["Policy", false], ["Eligibility", false],
  ["Routing", false], ["Notification", false], ["Human checkpoint", true],
];

export default function AgentCenter({ me }) {
  const [agents, reloadAgents] = useData("/agents");
  const [feed, reloadFeed] = useData("/audit-logs");
  const [sweep, setSweep] = useState(null);
  const [run, note, busy] = useAction(() => Promise.all([reloadAgents(), reloadFeed()]));
  const canSweep = ["hod", "coordinator"].includes(me.role);

  // live feed: refresh every 15 seconds while this page is open
  useEffect(() => {
    const t = setInterval(() => { reloadAgents(); reloadFeed(); }, 15000);
    return () => clearInterval(t);
  }, [reloadAgents, reloadFeed]);

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Automation</div>
          <h1>Agent center</h1>
          <p>Eight specialised agents classify, check, route and chase requests. People stay in charge of every final decision.</p>
        </div>
        <div className="actions" style={{ margin: 0 }}>
          <span className="live">Live</span>
          {canSweep && (
            <button disabled={busy} onClick={() => run(async () => setSweep(await api("/agents/sweep", null, "POST")), "Escalation Agent finished its sweep")}>
              <Icon name="play" size={14} /> Run escalation sweep
            </button>
          )}
        </div>
      </div>

      {note}
      {sweep && <section className="card"><AgentTrace steps={sweep} title="Escalation sweep result" /></section>}

      <section className="card">
        <h3>How a request moves</h3>
        <div className="flow">
          {PIPELINE.map(([name, human], i) => (
            <span key={name} style={{ display: "contents" }}>
              <span className={`node ${human ? "human" : ""}`}><i>{i + 1}</i>{name}</span>
              {i < PIPELINE.length - 1 && <span className="arrow"><Icon name="arrow" size={14} /></span>}
            </span>
          ))}
        </div>
        <p className="meta">Agents 1 to 6 run in seconds when a request is submitted. Step 7 waits for a person. The Escalation Agent runs every 30 minutes in the background and moves anything overdue to the HOD.</p>
      </section>

      <div className="agent-grid" style={{ marginBottom: 16 }}>
        {agents.map((a) => (
          <div className="agent-card" key={a.name}>
            <h3><Icon name="cpu" size={16} /> {a.name}</h3>
            <p>{a.job}</p>
            <div className="foot"><span><b>{a.actions}</b>actions</span><span>{a.last_active ? timeAgo(a.last_active) : "no activity yet"}</span></div>
          </div>
        ))}
      </div>

      <section className="card">
        <div className="card-head">
          <div><h2>Recent activity</h2><p className="meta">{me.role === "student" ? "Actions agents took on your requests and teams" : "Latest actions across the department"}</p></div>
          <button className="plain sm" onClick={reloadFeed}><Icon name="refresh" size={14} /> Refresh</button>
        </div>
        {feed.length === 0
          ? <p className="meta">Nothing yet. Submit a request and watch the agents work.</p>
          : <AgentTrace steps={feed.slice(0, 12)} title={`Last ${Math.min(12, feed.length)} actions`} />}
      </section>
    </>
  );
}
