import { useState } from "react";
import { api } from "./api";
import { Avatar, Icon, Status, useAction, useData } from "./ui";

export const ROLE_LABELS = {
  student: "Student",
  teacher: "Subject Teacher",
  tg: "Teacher Guardian",
  ca: "Class Advisor",
  hod: "Head of Department",
  coordinator: "Technical Coordinator",
};

function Contact({ person, role }) {
  if (!person) return null;
  return (
    <div className="contact">
      <Avatar name={person.name} size={38} />
      <div className="who">
        <div className="role">{role}</div>
        <strong>{person.name}</strong>
        <small>{person.email}</small>
      </div>
      {person.phone && <a className="icon-btn" href={`tel:${person.phone}`} title={`Call ${person.phone}`}><Icon name="phone" size={16} /></a>}
      <a className="icon-btn" href={`mailto:${person.email}`} title="Email"><Icon name="mail" size={16} /></a>
    </div>
  );
}

function PhoneEditor({ phone, onSaved }) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(phone || "");
  const [run, note, busy] = useAction();
  if (!editing) {
    return (
      <span className="edit-row">
        {phone || "Not added"}
        <button className="ghost sm" onClick={() => setEditing(true)}>{phone ? "Change" : "Add"}</button>
      </span>
    );
  }
  return (
    <>
      <span className="edit-row">
        <input value={value} onChange={(e) => setValue(e.target.value)} placeholder="10-digit mobile" autoFocus />
        <button className="sm" disabled={busy} onClick={() => run(async () => {
          const p = await api("/me/profile", { phone: value }, "PATCH");
          onSaved(p); setEditing(false);
        }, "Phone number updated")}>Save</button>
        <button className="plain sm" onClick={() => { setEditing(false); setValue(phone || ""); }}>Cancel</button>
      </span>
      {note}
    </>
  );
}

function Attendance({ att }) {
  if (!att.subjects.length) return <p className="meta">No attendance has been uploaded for you yet.</p>;
  return (
    <>
      {att.subjects.map((s) => (
        <div className="att-row" key={s.code}>
          <div className="top">
            <div><strong>{s.code}</strong> <span>{s.name}{s.faculty ? ` · ${s.faculty}` : ""}</span></div>
            <strong className="att-val">{s.percent}%</strong>
          </div>
          <div className="bar"><i style={{ width: `${Math.min(100, s.percent)}%` }} /></div>
        </div>
      ))}
    </>
  );
}

export default function Profile() {
  const [p, reload, error] = useData("/me/profile");
  const [local, setLocal] = useState(null);
  const me = local || (p && p.id ? p : null);
  if (error) return <p className="msg bad">{error}</p>;
  if (!me) return <p className="meta">Loading profile...</p>;

  const st = me.student, sf = me.staff;
  const pips = st ? Array.from({ length: st.hackathon_limit }, (_, i) => i < st.hackathons_this_sem) : [];

  return (
    <>
      <div className="page-head">
        <div><div className="eyebrow">Account</div><h1>My profile</h1></div>
        <button className="plain sm" onClick={() => { setLocal(null); reload(); }}><Icon name="refresh" size={14} /> Refresh</button>
      </div>

      <section className="card">
        <div className="profile-hero">
          <Avatar name={me.name} size={72} />
          <div className="info">
            <h1>{me.name}</h1>
            <div className="chips">
              <span className="chip brand">{ROLE_LABELS[me.role]}</span>
              <span className="chip">Dept. of CSE</span>
              {me.on_leave && <span className="chip" style={{ background: "var(--warn-bg)", color: "var(--warn)" }}>On leave</span>}
            </div>
          </div>
        </div>
        <dl className="kv">
          <div><dt>{me.usn ? "USN" : "VTU ID"}</dt><dd>{me.usn || me.vtu_id || "-"}</dd></div>
          <div><dt>Email</dt><dd>{me.email}</dd></div>
          <div><dt>Phone</dt><dd><PhoneEditor phone={me.phone} onSaved={setLocal} /></dd></div>
          <div><dt>Requests raised</dt><dd>{me.requests.total} total · {me.requests.pending} pending</dd></div>
        </dl>
      </section>

      {st && (
        <>
          <div className="split" style={{ marginBottom: 16 }}>
            <section className="card">
              <h3>Your mentors</h3>
              <Contact person={st.teacher_guardian} role="Teacher Guardian" />
              <Contact person={st.class_advisor} role="Class Advisor" />
              {!st.teacher_guardian && !st.class_advisor && <p className="meta">No mentors assigned yet.</p>}
            </section>
            <section className="card">
              <h3>Hackathon quota</h3>
              <div className="pips">{pips.map((on, i) => <i key={i} className={on ? (st.hackathons_this_sem >= st.hackathon_limit ? "full" : "on") : ""} />)}</div>
              <p className="meta"><strong>{st.hackathons_this_sem} of {st.hackathon_limit}</strong> approved hackathons used this semester.
                {st.hackathons_this_sem >= st.hackathon_limit && " A further request needs TG and CA to meet you first."}</p>
              {st.teams.length > 0 && (
                <>
                  <h3 style={{ marginTop: 18 }}>My teams</h3>
                  {st.teams.map((t) => <div key={t.id} className="contact"><div className="who"><strong>{t.name}</strong></div><Status value={t.status} /></div>)}
                </>
              )}
            </section>
          </div>
          <section className="card">
            <h3>Attendance by subject</h3>
            <Attendance att={st.attendance} />
          </section>
          {st.leaves?.length > 0 && (
            <section className="card">
              <h3>Recent leave</h3>
              {st.leaves.map((l) => (
                <div key={l.id} className="contact">
                  <div className="who"><strong>{l.label}</strong> <span className="meta">{new Date(l.start_date).toLocaleDateString("en-GB")}{l.end_date !== l.start_date ? ` to ${new Date(l.end_date).toLocaleDateString("en-GB")}` : ""}</span></div>
                  <Status value={l.status} />
                </div>
              ))}
            </section>
          )}
        </>
      )}

      {sf && (
        <>
          <div className="stats">
            <div className="stat"><span>Pending approvals</span><strong>{sf.pending_approvals}</strong></div>
            <div className="stat"><span>Requests to review</span><strong>{sf.pending_requests}</strong></div>
            <div className="stat"><span>TG mentees</span><strong>{sf.tg_students}</strong></div>
            <div className="stat"><span>CA students</span><strong>{sf.ca_students}</strong></div>
            <div className="stat"><span>Decisions made</span><strong>{sf.decisions_made}</strong></div>
          </div>
          <div className="split">
            <section className="card">
              <h3>Subjects you teach</h3>
              {sf.subjects.length === 0 ? <p className="meta">No subjects assigned to you.</p> : (
                <div className="chips" style={{ marginTop: 0 }}>{sf.subjects.map((s) => <span className="chip" key={s.code} title={s.name}><strong>{s.code}</strong> {s.name}</span>)}</div>
              )}
            </section>
            <section className="card">
              <h3>Availability</h3>
              {me.on_leave ? (
                <p className="meta">You are on leave. New approvals are forwarded to <strong>{me.substitute?.name || "the HOD"}</strong>.</p>
              ) : <p className="meta">You are available. Use the leave switch on the Approvals page to forward requests while you are away.</p>}
            </section>
          </div>
        </>
      )}
    </>
  );
}
