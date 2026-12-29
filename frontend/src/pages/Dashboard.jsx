import { useEffect, useState } from "react";
import { api } from "../api";
import CountUp from "../components/CountUp";
import BarChart from "../components/BarChart";
import Icon from "../components/Icons";
import CommandBar from "../components/CommandBar";

export default function Dashboard({ go, setDraft }) {
  const [campaigns, setCampaigns] = useState([]);
  const [supp, setSupp] = useState(0);
  const [smtp, setSmtp] = useState(null);
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    api.listCampaigns().then(setCampaigns).catch(() => {});
    api.listSuppressions().then((r) => setSupp(r.length)).catch(() => {});
  }, []);

  const t = campaigns.reduce((a, c) => ({ sent: a.sent + c.sent, failed: a.failed + c.failed }), { sent: 0, failed: 0 });
  const chartData = campaigns.slice(0, 8).reverse().map((c) => ({ label: `#${c.id}`, value: c.sent }));

  const testSmtp = async () => {
    setTesting(true);
    try { setSmtp(await api.smtpTest()); } catch (e) { setSmtp({ ok: false, detail: e.message }); }
    finally { setTesting(false); }
  };

  const stats = [
    { label: "📬 Delivered", value: t.sent, icon: "campaigns" },
    { label: "⚠️ Failed", value: t.failed, icon: "suppressions" },
    { label: "🚀 Campaigns", value: campaigns.length, icon: "dashboard" },
    { label: "🚫 Suppressed", value: supp, icon: "templates" },
  ];

  return (
    <div className="grid" style={{ gap: 20 }}>
      <CommandBar setDraft={setDraft} go={go} />

      <div className="grid stats">
        {stats.map((s) => (
          <div key={s.label} className="card stat">
            <div className="ic"><Icon name={s.icon} /></div>
            <div className="label">{s.label}</div>
            <div className="value"><CountUp value={s.value} /></div>
          </div>
        ))}
      </div>

      <div className="card">
        <div className="section-head">
          <h3>Delivered per campaign</h3>
          <span className="muted" style={{ fontSize: 13 }}>last {chartData.length || 0}</span>
        </div>
        {chartData.length ? <BarChart data={chartData} format={(v) => `${v.toLocaleString()} delivered`} />
          : <div className="empty"><div className="big">📭</div>No campaigns yet.<div style={{ marginTop: 14 }}><button className="btn" onClick={() => go("compose")}>Create your first</button></div></div>}
      </div>

      <div className="row" style={{ gap: 20, alignItems: "stretch" }}>
        <div className="card" style={{ flex: "2 1 420px" }}>
          <div className="section-head">
            <h3>Recent campaigns</h3>
            {campaigns.length > 0 && <button className="btn ghost sm" onClick={() => go("campaigns")}>View all</button>}
          </div>
          {campaigns.length === 0 ? <div className="muted">Nothing here yet.</div> : (
            <table className="tbl">
              <thead><tr><th>Campaign</th><th>Mode</th><th>Sent</th><th>Status</th></tr></thead>
              <tbody>
                {campaigns.slice(0, 6).map((c) => (
                  <tr key={c.id}>
                    <td><strong>{c.name}</strong><div className="muted" style={{ fontSize: 12 }}>{c.subject}</div></td>
                    <td><span className="pill accent">{c.mode}</span></td>
                    <td>{c.sent}/{c.total}</td>
                    <td><span className={`pill ${c.status === "done" ? "ok" : c.status === "sending" ? "warn" : ""}`}>{c.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div className="card" style={{ flex: "1 1 240px" }}>
          <div className="section-head"><h3>SMTP</h3></div>
          <p className="muted" style={{ fontSize: 13, marginTop: 0 }}>Check your sending connection.</p>
          <button className="btn ghost" onClick={testSmtp} disabled={testing}>{testing ? "Testing…" : "Test connection"}</button>
          {smtp && <div style={{ marginTop: 14 }}><span className={`pill ${smtp.ok ? "ok" : "bad"}`}>{smtp.ok ? "Connected ✓" : "Error"}</span>
            <div className="muted" style={{ fontSize: 12.5, marginTop: 8 }}>{smtp.detail}</div></div>}
        </div>
      </div>
    </div>
  );
}
