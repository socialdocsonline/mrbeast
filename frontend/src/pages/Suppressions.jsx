import { useEffect, useState } from "react";
import { api } from "../api";

// The permanent do-not-send list. Unsubscribes land here automatically; you can also
// add or remove addresses by hand.
export default function Suppressions() {
  const [rows, setRows] = useState([]);
  const [email, setEmail] = useState("");
  const [err, setErr] = useState("");

  const load = () => api.listSuppressions().then(setRows).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);

  const add = async () => {
    setErr("");
    try { await api.addSuppression({ email, reason: "manual" }); setEmail(""); load(); }
    catch (e) { setErr(e.message); }
  };
  const remove = async (id) => { await api.deleteSuppression(id); load(); };

  return (
    <div className="grid" style={{ gap: 16 }}>
      <div className="card">
        <label>Add an address to never contact</label>
        <div className="row">
          <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="someone@example.com" style={{ flex: 1 }} />
          <button className="btn" onClick={add} disabled={!email.includes("@")}>Add</button>
        </div>
        {err && <div className="err">{err}</div>}
      </div>

      <div style={{ marginTop: 16 }}>
        {rows.length === 0 && <div className="card" style={{ color: "var(--muted)" }}>No suppressed addresses yet.</div>}
        {rows.map((r) => (
          <div key={r.id} className="card" style={{ marginBottom: 8 }}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div>
                <strong>{r.email}</strong>
                <span className="pill" style={{ marginLeft: 10 }}>{r.reason}</span>
              </div>
              <button className="btn ghost" onClick={() => remove(r.id)}>Remove</button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
