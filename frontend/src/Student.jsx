import { useState } from "react";
import { api } from "./api";
import { AgentTrace, downloadFile, Empty, Form, Icon, RequestTrace, Status, Track, useAction, useData, SubjectAttendance } from "./ui";

export default function Student({ me }) {
  const [teams, reloadTeams, error] = useData("/me/teams");
  const [invites, reloadInvites] = useData("/me/invites");
  const [showNew, setShowNew] = useState(false);
  const [pdfFile, setPdfFile] = useState(null);
  const [teamName, setTeamName] = useState("");
  const [eventName, setEventName] = useState("");
  const [organizer, setOrganizer] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [traces, setTraces] = useState({});
  const [warnings, setWarnings] = useState([]);
  const [run, note, busy] = useAction(() => Promise.all([reloadTeams(), reloadInvites()]));

  const onPickPdf = (file) => {
    if (!file) return;
    setPdfFile(file);
    setWarnings([]);
    const body = new FormData();
    body.append("file", file);
    run(async () => {
      const meta = await api("/hackathons/preview-pdf", body);
      setEventName(meta.name || "");
      setOrganizer(meta.organizer || "");
      setStartDate(meta.start_date || "");
      setEndDate(meta.end_date || meta.start_date || "");
      setWarnings(meta.warnings || []);
    }, "Details read from the file — please check them against the brochure before creating the team");
  };

  const createTeamFromPdf = (e) => {
    e.preventDefault();
    if (!pdfFile) return;
    run(async () => {
      const body = new FormData();
      body.append("file", pdfFile);
      body.append("name", eventName);
      body.append("organizer", organizer);
      body.append("start_date", startDate);
      body.append("end_date", endDate);
      const hack = await api("/hackathons/from-pdf", body);
      await api("/teams", { name: teamName, hackathon_id: hack.id });
      setShowNew(false);
      setPdfFile(null);
      setTeamName("");
      setEventName("");
      setOrganizer("");
      setStartDate("");
      setEndDate("");
      setWarnings([]);
    }, "Team created! Now invite your teammates by USN.");
  };

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Hackathons</div>
          <h1>Permission requests</h1>
          <p>Upload the brochure, invite teammates by USN and follow every approval stage.</p>
        </div>
        <button onClick={() => setShowNew((s) => !s)}>
          {showNew ? "Close form" : "New request"}
        </button>
      </div>

      {note}
      {error && <p className="msg bad">{error}</p>}

      {invites.map((i) => (
        <section className="card" key={i.team_id}>
          <div className="card-head">
            <div>
              <h2>Team Invite: {i.team}</h2>
              <p className="meta">Leader: <strong>{i.leader_usn}</strong> · {i.start_date} to {i.end_date}</p>
            </div>
            <Status value="invited" />
          </div>
          <p className="meta">Approving this invite automatically attaches your USN, name, email, phone, and subject attendance.</p>
          <div className="actions">
            <button onClick={() => run(() => api(`/teams/${i.team_id}/respond`, { accept: true }), "Invite accepted")}>Accept Invite</button>
            <button className="plain" onClick={() => run(() => api(`/teams/${i.team_id}/respond`, { accept: false }), "Invite declined")}>Decline</button>
          </div>
        </section>
      ))}

      {showNew && (
        <section className="card">
          <div className="card-head">
            <div>
              <h2>New Hackathon Permission Request</h2>
              <p className="meta">Upload the hackathon brochure or invitation (PDF, or a photo / screenshot of the poster) to auto-fill event details</p>
            </div>
          </div>

          <div className="pdf-drop">
            <strong>1. Upload Hackathon Brochure / Invitation (PDF or image)</strong>
            <p>{pdfFile ? `Selected: ${pdfFile.name}` : "Event name, organizer, and dates are extracted automatically."}</p>
            <input
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp,application/pdf,image/*"
              aria-label="Hackathon brochure (PDF or image)"
              required
              onChange={(e) => onPickPdf(e.target.files[0])}
            />
          </div>

          {warnings.map((w) => <p key={w} className="msg bad">{w}</p>)}
          <form onSubmit={createTeamFromPdf}>
            <div className="grid-2">
              <label>
                Team Name
                <input value={teamName} onChange={(e) => setTeamName(e.target.value)} placeholder="e.g. TechSiege Squad" required />
              </label>
              <label>
                Hackathon / Event Name
                <input value={eventName} onChange={(e) => setEventName(e.target.value)} placeholder="Auto-filled from the file" required />
              </label>
              <label>
                Organizing Institution
                <input value={organizer} onChange={(e) => setOrganizer(e.target.value)} placeholder="Auto-filled from the file" />
              </label>
              <div className="row" style={{ margin: 0 }}>
                <label>
                  Start Date
                  <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} required />
                </label>
                <label>
                  End Date
                  <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} required />
                </label>
              </div>
            </div>
            <div className="actions">
              <button disabled={!pdfFile || busy}>{busy ? "Creating..." : "Create Team"}</button>
              <button type="button" className="plain" onClick={() => setShowNew(false)}>Cancel</button>
            </div>
          </form>
        </section>
      )}

      {teams.length === 0 && !showNew && (
        <section className="card">
          <Empty icon="flag">No hackathon teams yet. Choose <strong>New request</strong> to start one.</Empty>
        </section>
      )}

      {teams.map((t) => {
        const leader = t.leader_usn === me.usn;
        const mine = t.members.find((m) => m.usn === me.usn);
        return (
          <section className="card" key={t.id}>
            <div className="card-head">
              <div>
                <h2>{t.name} <Status value={t.status} /></h2>
                <p className="meta">
                  {t.hackathon}{t.organizer ? ` · ${t.organizer}` : ""} · <strong>{t.start_date}</strong> to <strong>{t.end_date}</strong>
                </p>
              </div>
              <div className="actions" style={{ marginTop: 0 }}>
                {t.brochure_ready && (
                  <button className="plain sm" onClick={() => run(() => downloadFile(`/hackathons/${t.hackathon_id}/brochure`, `${t.hackathon}-brochure.pdf`))}>
                    Brochure PDF
                  </button>
                )}
                {t.letter_ready && (
                  <button className="sm" onClick={() => run(() => downloadFile(`/teams/${t.id}/letter`, `${t.name}-permission-letter.pdf`), "2-page permission letter downloaded")}>
                    Permission letter (PDF)
                  </button>
                )}
              </div>
            </div>

            <Track team={t} />

            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Student</th>
                    <th>USN</th>
                    <th>Contact</th>
                    <th>Attendance by subject</th>
                    <th>Status & Eligibility</th>
                  </tr>
                </thead>
                <tbody>
                  {t.members.map((m) => (
                    <tr key={m.usn}>
                      <td><strong>{m.name || m.usn}</strong>{m.usn === t.leader_usn ? " (Leader)" : ""}</td>
                      <td>{m.usn}</td>
                      <td>{m.phone || "-"}<small>{m.email || ""}</small></td>
                      <td><SubjectAttendance items={m.attendance} /></td>
                      <td>
                        <Status value={m.status} />
                        {m.flag && m.flag !== "ok" && <> <Status value={m.flag} /></>}
                        {m.reason && <small style={{ color: "var(--muted)", display: "block" }}>{m.reason}</small>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {traces[t.id] && <AgentTrace steps={traces[t.id]} />}

            {t.approvals.filter((a) => a.comment || a.status === "meet_in_person").map((a) => (
              <p key={a.id} className={a.status === "meet_in_person" ? "msg warn" : "msg"}>
                <strong>{a.stage.toUpperCase()}:</strong> {a.status === "meet_in_person" ? "Meet in person requested. " : ""}{a.comment}
              </p>
            ))}

            {leader && t.status === "draft" && (
              <>
                <Form
                  label="Send Invite"
                  fields={[["usn", "Invite Teammate by USN (e.g. 4CB24CS023)"]]}
                  onSubmit={(v, form) => run(async () => { await api(`/teams/${t.id}/invite`, v); form.reset(); }, "Invite sent to teammate's dashboard")}
                />
                <div className="actions">
                  <button onClick={() => confirm("Submit for approval? Pending invites will be dropped.") &&
                    run(async () => {
                      const v = await api(`/teams/${t.id}/submit`, null, "POST");
                      setTraces((x) => ({ ...x, [t.id]: v.agent_trace }));
                    }, "Submitted. The agents have checked eligibility and routed it.")}>
                    Submit for Approval
                  </button>
                </div>
              </>
            )}

            {leader && !["completed", "rejected"].includes(t.status) && (
              <details>
                <summary>Change hackathon dates (restarts approvals & alerts CA, TG & subject teachers)</summary>
                <Form
                  label="Update Dates"
                  fields={[["start_date", "New Start Date", "date"], ["end_date", "New End Date", "date"]]}
                  onSubmit={(v) => run(() => api(`/teams/${t.id}/dates`, v, "PATCH"), "Dates updated and faculty alerted")}
                />
              </details>
            )}

            {t.status === "approved" && mine?.status === "accepted" && (
              <div className="pdf-drop" style={{ marginTop: 14, marginBottom: 0 }}>
                <strong>Upload Post-Event Hackathon Certificate</strong>
                <p>Submit your certificate so the Technical Coordinator can mark this hackathon completed.</p>
                <input
                  type="file"
                  accept=".pdf,.png,.jpg,.jpeg"
                  onChange={(e) => {
                    if (!e.target.files[0]) return;
                    const body = new FormData();
                    body.append("file", e.target.files[0]);
                    run(() => api(`/teams/${t.id}/certificates`, body), "Certificate sent to Technical Coordinator");
                    e.target.value = "";
                  }}
                />
              </div>
            )}
          </section>
        );
      })}
    </>
  );
}

export function StudentRequests() {
  const [requests, reload, error] = useData("/requests");
  const [run, note, busy] = useAction(reload);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [category, setCategory] = useState("");
  const [amount, setAmount] = useState("");
  const [last, setLast] = useState(null);

  const submitRequest = (e) => {
    e.preventDefault();
    run(async () => {
      setLast(await api("/requests", {
        title,
        description,
        category: category || null,
        amount: amount ? Number(amount) : null,
      }));
      setTitle("");
      setDescription("");
      setCategory("");
      setAmount("");
    }, "Submitted. Your request was classified and routed.");
  };

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Requests</div>
          <h1>Grievances, purchases and events</h1>
          <p>Describe what you need. The agents classify it, apply the right policy and send it to the right reviewer.</p>
        </div>
      </div>

      {note}
      {error && <p className="msg bad">{error}</p>}

      <section className="card">
        <h2>New request</h2>
        <p className="meta">Leave the category on automatic and the Classification Agent will decide.</p>
        <form onSubmit={submitRequest} style={{ marginTop: 12 }}>
          <div className="grid-2">
            <label>
              Request Title
              <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Lab WiFi issue or Raspberry Pi purchase" required />
            </label>
            <label>
              Category (optional)
              <select value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="">Automatic (recommended)</option>
                <option value="student_grievance">Student Grievance</option>
                <option value="purchase_approval">Purchase / Reimbursement Approval</option>
                <option value="event_permission">Event Permission</option>
              </select>
            </label>
            <label>
              Estimated Amount (Rs., if purchase)
              <input type="number" min="0" step="1" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="Optional" />
            </label>
          </div>
          <label style={{ marginTop: 8 }}>
            Description
            <textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Describe your grievance, purchase justification, or event details..." required />
          </label>
          <div className="actions">
            <button disabled={busy}>{busy ? "Agents are working..." : "Submit request"}</button>
          </div>
        </form>
        {last && <AgentTrace steps={last.agent_trace} title={`Routed to ${last.assigned_to_name}`} />}
      </section>

      {requests.length === 0 && <section className="card"><Empty icon="inbox">Requests you raise will appear here.</Empty></section>}
      {requests.map((r) => (
        <section className="card" key={r.id}>
          <div className="card-head">
            <div>
              <h2>{r.title} <Status value={r.status} /></h2>
              <p className="meta">
                Category: <strong>{r.category.replaceAll("_", " ")}</strong>
                {r.amount ? <> · Amount: <strong>Rs. {r.amount}</strong></> : null}
                {" · "}Assigned to: <strong>{r.assigned_to_name}</strong> ({r.assigned_to_role?.toUpperCase()})
              </p>
            </div>
          </div>
          <p style={{ margin: "6px 0 10px" }}>{r.description}</p>
          <p className="msg"><strong>Policy applied:</strong> {r.policy_matched}</p>
          {r.decision_comment && (
            <p className="msg warn"><strong>Reviewer comment:</strong> {r.decision_comment}</p>
          )}
          <RequestTrace id={r.id} />
        </section>
      ))}
    </>
  );
}


const fmtDate = (d) => new Date(d).toLocaleDateString("en-GB");

export function StudentLeave() {
  const [leaves, reload, error] = useData("/leaves");
  const [run, note, busy] = useAction(reload);
  const today = new Date().toISOString().slice(0, 10);
  const [f, setF] = useState({ leave_type: "sick", start_date: today, end_date: today, reason: "" });
  const [file, setFile] = useState(null);

  const submit = (e) => {
    e.preventDefault();
    const fd = new FormData();
    Object.entries(f).forEach(([k, v]) => fd.append(k, v));
    if (file) fd.append("file", file);
    run(async () => { await api("/leaves", fd); setF({ ...f, reason: "" }); setFile(null); },
      "Leave request sent to your reviewer");
  };

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Leave</div>
          <h1>Sick and function leave</h1>
          <p>Sick leave goes to your Teacher Guardian and function leave to your Class Advisor. Approved leave is shown to your subject teachers next to your attendance. Approved hackathon teams add function leave for you automatically.</p>
        </div>
      </div>
      {note}
      {error && <p className="msg bad">{error}</p>}
      <section className="card">
        <h2>Apply for leave</h2>
        <form onSubmit={submit}>
          <div className="grid-2">
            <label>Type
              <select value={f.leave_type} onChange={(e) => setF({ ...f, leave_type: e.target.value })}>
                <option value="sick">Sick leave</option>
                <option value="function">Function leave (college function / event)</option>
              </select>
            </label>
            <label>From<input type="date" value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value, end_date: e.target.value > f.end_date ? e.target.value : f.end_date })} required /></label>
            <label>To<input type="date" min={f.start_date} value={f.end_date} onChange={(e) => setF({ ...f, end_date: e.target.value })} required /></label>
          </div>
          <label>{f.leave_type === "sick" ? "Reason" : "Function name and reason"}
            <textarea rows={3} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} required
              placeholder={f.leave_type === "sick" ? "Fever, doctor advised rest" : "Volunteering at Tech Fest"} />
          </label>
          <label>{f.leave_type === "sick" ? "Medical certificate (optional, PDF/JPG/PNG)" : "Invitation or proof (optional)"}
            <input type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={(e) => setFile(e.target.files[0])} />
          </label>
          <div className="actions"><button disabled={busy}>Send request</button></div>
        </form>
      </section>
      <section className="card">
        <h2>My leave</h2>
        {leaves.length === 0 ? <Empty icon="inbox">No leave requests yet.</Empty> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Type</th><th>Dates</th><th>Reason</th><th>Reviewer</th><th>Status</th></tr></thead>
              <tbody>
                {leaves.map((l) => (
                  <tr key={l.id}>
                    <td><strong>{l.label}</strong>{l.source === "hackathon" && <small>Auto from hackathon team</small>}</td>
                    <td>{fmtDate(l.start_date)}{l.end_date !== l.start_date ? ` to ${fmtDate(l.end_date)}` : ""}</td>
                    <td>{l.reason}{l.decision_comment && <small>Remark: {l.decision_comment}</small>}</td>
                    <td>{l.assigned_to_name || "-"}</td>
                    <td><Status value={l.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
