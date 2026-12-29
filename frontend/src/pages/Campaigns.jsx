import { useEffect, useState } from "react";
import { api } from "../api";

export default function Campaigns({ go }) {
  const [rows, setRows] = useState([]);
  useEffect(() => { api.listCampaigns().then(setRows).catch(() => {}); }, []);

  if (rows.length === 0) {
    return (
      <div className="card">
        <div className="empty">
          <div className="big">🚀</div>
          No campaigns yet.
          <div style={{ marginTop: 14 }}><button className="btn" onClick={() => go("compose")}>Create a campaign</button></div>
        </div>
      </div>
    );
  }

  return (
    <div className="card">
      <table className="tbl">
        <thead><tr><th>Campaign</th><th>Mode</th><th>Sent</th><th>Failed</th><th>Skipped</th><th>Status</th></tr></thead>
        <tbody>
          {rows.map((c) => (
            <tr key={c.id}>
              <td><strong>{c.name}</strong><div className="muted" style={{ fontSize: 12 }}>{c.subject}</div></td>
              <td><span className="pill accent">{c.mode}</span></td>
              <td>{c.sent}/{c.total}</td>
              <td>{c.failed}</td>
              <td>{c.skipped}</td>
              <td><span className={`pill ${c.status === "done" ? "ok" : c.status === "sending" || c.status === "scheduled" ? "warn" : c.status === "stopped" ? "bad" : ""}`}>{c.status}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
