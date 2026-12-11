import { useState } from "react";
import { api } from "./api";
import { downloadFile, Empty, Icon, RequestTrace, Status, Track, useAction, useData } from "./ui";

function Request({ item, role, run }) {
  const { team, stage } = item;
  const [comment, setComment] = useState("");
  const [picked, setPicked] = useState([]);
  const usns = item.usns ? item.usns.split(",") : [];
  const decide = (decision) => run(() => api(`/approvals/${item.approval_id}/decide`,
    { decision, comment, reject_usns: decision === "reject" ? picked : [] }), "Decision saved");

  return (
    <section className="card">
      <div className="card-head">
        <div>
          <h2>{team.name} <Status value={item.status === "pending" ? team.status : item.status} /></h2>
          <p className="meta">
            {team.hackathon} · <strong>{team.start_date}</strong> to <strong>{team.end_date}</strong>
            {item.subjects && <> · Subjects: <strong>{item.subjects}</strong></>}
            {item.forwarded && <> · <strong>Forwarded (on leave)</strong></>}
          </p>
        </div>
        {team.brochure_ready && (
          <button className="plain sm" onClick={() => run(() => downloadFile(`/hackathons/${team.hackathon_id}/brochure`, `${team.hackathon}-brochure.pdf`))}>
            Brochure PDF
          </button>
        )}
      </div>

      <Track team={team} />

      {team.route === "slow" && ["tg", "ca", "hod"].includes(stage) && (
        <p className="msg warn">Slow route: flagged student(s) must meet in person before approval.</p>
      )}

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              {["tg", "ca"].includes(stage) && <th>Select</th>}
              <th>Student</th>
              <th>USN</th>
              <th>Contact</th>
              <th>Min Att.</th>
              <th>Status & Remarks</th>
            </tr>
          </thead>
          <tbody>
            {team.members.map((m) => (
              <tr key={m.usn}>
                {["tg", "ca"].includes(stage) && (
                  <td>
                    {usns.includes(m.usn) && m.status === "accepted" && (
                      <input
                        type="checkbox"
                        aria-label={`Select ${m.usn}`}
                        checked={picked.includes(m.usn)}
                        onChange={() => setPicked((p) => p.includes(m.usn) ? p.filter((x) => x !== m.usn) : [...p, m.usn])}
                      />
                    )}
                  </td>
                )}
                <td><strong>{m.name || m.usn}</strong></td>
                <td>{m.usn}</td>
                <td>{m.phone || "-"}<small>{m.email || ""}</small></td>
                <td>
                  {m.min_attendance != null ? (
                    <span className={`att-val ${m.min_attendance >= 85 ? "ok" : "low"}`}>{m.min_attendance}%</span>
                  ) : "N/A"}
                </td>
                <td>
                  <Status value={m.status} />
                  {role === "hod" && m.status === "rejected" && (
                    <button className="plain sm" style={{ marginLeft: 8 }}
                      onClick={() => run(() => api(`/teams/${team.id}/hod-override`, { usn: m.usn }), "Member allowed by HOD")}>
                      Allow anyway
                    </button>
                  )}
                  {m.reason && <small style={{ color: "var(--muted)", display: "block" }}>{m.reason}</small>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <label>
        Comment / Remarks
        <input value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Optional remark for student & approval trail" />
      </label>
      <div className="actions">
        <button onClick={() => decide("approve")}>Approve</button>
        <button className="danger" onClick={() => confirm(picked.length ? `Reject ${picked.join(", ")}?` : "Reject this request?") && decide("reject")}>
          {picked.length ? "Reject Selected" : "Reject"}
        </button>
        {stage !== "subject" && (
          <button className="plain" onClick={() => decide("meet_in_person")}>Meet in Person</button>
        )}
      </div>
    </section>
  );
}

function InstitutionalRequestCard({ req, run }) {
  const [comment, setComment] = useState("");
  const decide = (decision) =>
    run(() => api(`/requests/${req.id}/decide`, { decision, comment }), `Request marked ${decision}`);

  return (
    <section className="card">
      <div className="card-head">
        <div>
          <h2>{req.title} <Status value={req.status} /></h2>
          <p className="meta">
            Type: <strong>{req.category.replaceAll("_", " ")}</strong>
            {" · "}From: <strong>{req.requester_name}</strong> ({req.requester_usn || "Staff"})
            {req.amount ? <> · Amount: <strong>Rs. {req.amount}</strong></> : null}
          </p>
        </div>
      </div>
      <p style={{ margin: "6px 0 10px" }}>{req.description}</p>
      <p className="msg"><strong>Policy matched:</strong> {req.policy_matched}</p>
      <RequestTrace id={req.id} />
      {req.status === "pending" || req.status === "meet_in_person" ? (
        <>
          <label>
            Decision Comment
            <input value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Optional comment for requester & audit log" />
          </label>
          <div className="actions">
            <button onClick={() => decide("approve")}>Approve</button>
            <button className="danger" onClick={() => decide("reject")}>Reject</button>
            <button className="plain" onClick={() => decide("meet_in_person")}>Meet in Person</button>
          </div>
        </>
      ) : (
        req.decision_comment && <p className="msg warn"><strong>Remark:</strong> {req.decision_comment}</p>
      )}
    </section>
  );
}

export function Approver({ me }) {
  const [items, reload, error] = useData("/approvals/pending");
  const [instReqs, reloadReqs] = useData("/requests");
  const [staff] = useData("/staff");
  const [run, note] = useAction(() => Promise.all([reload(), reloadReqs()]));
  const [away, setAway] = useState(me.on_leave);
  const [subId, setSubId] = useState("");
  const pendingInst = instReqs.filter((r) => ["pending", "meet_in_person"].includes(r.status));

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Work</div>
          <h1>Approvals</h1>
          <p>Hackathon requests and institutional requests waiting for your decision.</p>
        </div>
      </div>

      <section className="card">
        <div className="row" style={{ alignItems: "center" }}>
          <label className="check" style={{ flex: "1 1 260px" }}>
            <input type="checkbox" checked={away} onChange={(e) => {
              const on = e.target.checked;
              run(async () => {
                await api("/me/leave", { on_leave: on, substitute_id: subId ? Number(subId) : null });
                setAway(on);
              }, on ? "Leave mode enabled — requests forwarded" : "Leave mode disabled");
            }} />
            I am on leave (forward pending & new requests)
          </label>
          <label style={{ flex: "0 1 260px", margin: 0 }}>
            Substitute Faculty (optional, defaults to HOD)
            <select value={subId} onChange={(e) => setSubId(e.target.value)}>
              <option value="">HOD (Default)</option>
              {staff.filter((s) => s.id !== me.id).map((s) => (
                <option key={s.id} value={s.id}>{s.name}</option>
              ))}
            </select>
          </label>
        </div>
      </section>

      {note}
      {error && <p className="msg bad">{error}</p>}
      {items.length === 0 && pendingInst.length === 0 && (
        <section className="card"><Empty icon="check">Nothing is waiting for you.</Empty></section>
      )}
      {items.map((i) => <Request key={i.approval_id} item={i} role={me.role} run={run} />)}
      {pendingInst.map((r) => <InstitutionalRequestCard key={`req-${r.id}`} req={r} run={run} />)}
    </>
  );
}

export function Attendance() {
  const [run, note] = useAction();
  const [errors, setErrors] = useState([]);
  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Work</div>
          <h1>Attendance upload</h1>
          <p>Upload subject-wise attendance so the Eligibility Agent can check every request.</p>
        </div>
      </div>
      <section className="card">
        <h2>Upload Subject Attendance (Excel)</h2>
        <p className="meta">Excel columns (row 1 header): <code>usn | subject_code | percent</code></p>
        {note}
        <div className="pdf-drop" style={{ marginTop: 12, marginBottom: 0 }}>
          <strong>Select Attendance .xlsx File</strong>
          <input type="file" accept=".xlsx" aria-label="Attendance file" onChange={(e) => {
            if (!e.target.files[0]) return;
            const body = new FormData();
            body.append("file", e.target.files[0]);
            run(async () => setErrors((await api("/admin/attendance/upload", body)).errors), "Attendance file processed");
            e.target.value = "";
          }} />
        </div>
        {errors.map((x) => <p key={x} className="msg bad">{x}</p>)}
      </section>
    </>
  );
}

export function Tracking({ role }) {
  const [teams, reload, error] = useData("/coordinator/teams");
  const [run, note] = useAction(reload);

  const totalStudents = teams.reduce((sum, t) => sum + t.members.length, 0);
  const certsReceived = teams.reduce((sum, t) => sum + t.members.filter((m) => m.certificate).length, 0);
  const completedCount = teams.filter((t) => t.status === "completed").length;

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Work</div>
          <h1>Approved teams</h1>
          <p>Track approved teams, download permission letters and collect certificates.</p>
        </div>
      </div>

      <div className="stats">
        <div className="stat"><span>Approved Teams</span><strong>{teams.length}</strong></div>
        <div className="stat"><span>Students Attending</span><strong>{totalStudents}</strong></div>
        <div className="stat"><span>Certificates Received</span><strong>{certsReceived} / {totalStudents}</strong></div>
        <div className="stat"><span>Completed Events</span><strong>{completedCount}</strong></div>
      </div>

      {note}
      {error && <p className="msg bad">{error}</p>}
      {teams.length === 0 && (
        <section className="card"><p className="meta">No HOD-approved teams yet.</p></section>
      )}

      {teams.map((t) => (
        <section className="card" key={t.id}>
          <div className="card-head">
            <div>
              <h2>{t.name} <Status value={t.status} /></h2>
              <p className="meta">{t.hackathon}{t.organizer ? ` · ${t.organizer}` : ""} · {t.start_date} to {t.end_date}</p>
            </div>
            <div className="actions" style={{ marginTop: 0 }}>
              {t.brochure_ready && (
                <button className="plain sm" onClick={() => run(() => downloadFile(`/hackathons/${t.hackathon_id}/brochure`, `${t.hackathon}-brochure.pdf`))}>
                  Brochure PDF
                </button>
              )}
              {t.letter_ready && (
                <button className="plain sm" onClick={() => run(() => downloadFile(`/teams/${t.id}/letter`, `${t.name}-letter.pdf`))}>
                  Permission Letter PDF
                </button>
              )}
              {role === "coordinator" && t.status === "approved" && (
                <button className="sm" onClick={() => run(() => api(`/coordinator/teams/${t.id}/complete`, null, "POST"), "Marked complete")}>
                  Mark Complete
                </button>
              )}
            </div>
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Student Name</th>
                  <th>USN</th>
                  <th>Contact</th>
                  <th>Min Att.</th>
                  <th>Certificate</th>
                </tr>
              </thead>
              <tbody>
                {t.members.map((m) => (
                  <tr key={m.usn}>
                    <td><strong>{m.name}</strong></td>
                    <td>{m.usn}</td>
                    <td>{m.phone || m.email}</td>
                    <td>
                      {m.min_attendance != null ? (
                        <span className={`att-val ${m.min_attendance >= 85 ? "ok" : "low"}`}>{m.min_attendance}%</span>
                      ) : "N/A"}
                    </td>
                    <td>
                      {m.certificate ? (
                        <button className="plain sm" onClick={() => run(() => downloadFile(`/teams/${t.id}/certificates/${m.usn}`, `${m.usn}-certificate.pdf`))}>
                          Download Certificate
                        </button>
                      ) : (
                        <Status value="needs_meeting" />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ))}
    </>
  );
}

function StudentRosterTable({ title, subtitle, rows }) {
  return (
    <section className="card">
      <div className="card-head">
        <div>
          <h2>{title} ({rows.length})</h2>
          <p className="meta">{subtitle}</p>
        </div>
      </div>
      {rows.length === 0 ? (
        <p className="meta">No students assigned to you under this role.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>USN</th>
                <th>Student Name</th>
                <th>Phone</th>
                <th>Email</th>
                <th>Min Attendance</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((s) => (
                <tr key={s.usn}>
                  <td><strong>{s.usn}</strong></td>
                  <td>{s.name}</td>
                  <td>{s.phone || "-"}</td>
                  <td>{s.email}</td>
                  <td>
                    {s.min_attendance != null ? (
                      <span className={`att-val ${s.min_attendance >= 85 ? "ok" : "low"}`}>{s.min_attendance}%</span>
                    ) : "N/A"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function Mentees() {
  const [data, reload, error] = useData("/me/mentees");
  const tg = data?.tg_students || [];
  const ca = data?.ca_students || [];

  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Work</div>
          <h1>My students</h1>
          <p>Students assigned to you as Teacher Guardian (TG) or Class Advisor (CA).</p>
        </div>
        <button className="plain sm" onClick={reload}><Icon name="refresh" size={14} /> Refresh</button>
      </div>
      {error && <p className="msg bad">{error}</p>}
      <div className="stats">
        <div className="stat"><span>TG Mentees Assigned</span><strong>{tg.length}</strong></div>
        <div className="stat"><span>CA Class Students</span><strong>{ca.length}</strong></div>
      </div>
      <StudentRosterTable
        title="Teacher Guardian (TG) Mentee List"
        subtitle="Students for whom you serve as Teacher Guardian"
        rows={tg}
      />
      <StudentRosterTable
        title="Class Advisor (CA) Student List"
        subtitle="Students in the section for which you serve as Class Advisor"
        rows={ca}
      />
    </>
  );
}

export function CoordinatorRequests() {
  const [reqs, reload, error] = useData("/requests");
  const [run, note] = useAction(reload);
  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Work</div>
          <h1>Requests</h1>
          <p>Purchase approvals, event permissions and student grievances assigned to you.</p>
        </div>
        <button className="plain sm" onClick={reload}><Icon name="refresh" size={14} /> Refresh</button>
      </div>
      {note}
      {error && <p className="msg bad">{error}</p>}
      {reqs.length === 0 && <section className="card"><Empty icon="inbox">No requests yet.</Empty></section>}
      {reqs.map((r) => <InstitutionalRequestCard key={r.id} req={r} run={run} />)}
    </>
  );
}

export function AuditAndPolicies() {
  const [logs, reloadLogs] = useData("/audit-logs");
  const [policies] = useData("/policies");
  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">Governance</div>
          <h1>Audit and policies</h1>
          <p>The rules the agents apply, and a record of everything they and you have done.</p>
        </div>
        <button className="plain sm" onClick={reloadLogs}><Icon name="refresh" size={14} /> Refresh</button>
      </div>

      <section className="card">
        <h2>Active policies</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Policy ID</th>
                <th>Category</th>
                <th>Rule Summary</th>
              </tr>
            </thead>
            <tbody>
              {policies.map((p) => (
                <tr key={p.id}>
                  <td><strong>{p.id}</strong></td>
                  <td><Status value={p.category} /></td>
                  <td><strong>{p.title}:</strong> {p.rule}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card">
        <h2>Audit trail ({logs.length})</h2>
        {logs.length === 0 ? (
          <p className="meta">No audit events recorded yet.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Agent</th>
                  <th>Actor</th>
                  <th>Action</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((l) => (
                  <tr key={l.id}>
                    <td style={{ whiteSpace: "nowrap" }}>{new Date(l.created_at + "Z").toLocaleString()}</td>
                    <td><span className="agent-chip">{l.agent_name}</span></td>
                    <td><strong>{l.actor_name}</strong></td>
                    <td>{l.action}</td>
                    <td>{l.details}</td>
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
