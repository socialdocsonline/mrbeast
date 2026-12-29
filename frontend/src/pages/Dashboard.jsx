import { useEffect, useState } from "react";
import { api } from "../api";
import CountUp from "../components/CountUp";
import BarChart from "../components/BarChart";
import Icon from "../components/Icons";
import CommandBar from "../components/CommandBar";
import { Stagger, Item } from "../components/Reveal";

export default function Dashboard({ go, setDraft }) {
  const [campaigns, setCampaigns] = useState([]);
  const [supp, setSupp] = useState(0);
  const [smtp, setSmtp] = useState(null);
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    api.listCampaigns().then(setCampaigns).catch(() => {});
    api.listSuppressions().then((r) => setSupp(r.length)).catch(() => {});
  }, []);

  const t = campaigns.reduce((a, c) => ({ sent: a.sent + c.sent, failed: a.failed + c.failed, opens: a.opens + (c.opens || 0) }), { sent: 0, failed: 0, opens: 0 });
  const attempted = t.sent + t.failed;
  const deliveryRate = attempted ? Math.round((t.sent / attempted) * 100) : 0;
  const openRate = t.sent ? Math.round((t.opens / t.sent) * 100) : 0;
  const done = campaigns.filter((c) => c.status === "done").length;
  const chartData = campaigns.slice(0, 8).reverse().map((c) => ({ label: `#${c.id}`, value: c.sent }));

  const testSmtp = async () => {
    setTesting(true);
    try { setSmtp(await api.smtpTest()); } catch (e) { setSmtp({ ok: false, detail: e.message }); }
    finally { setTesting(false); }
  };

  const Up = () => <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"><path d="M7 17 17 7M9 7h8v8" /></svg>;

  const stats = [
    { label: "📬 Delivered", value: t.sent, icon: "campaigns", trend: ["up", `${deliveryRate}% delivered`] },
    { label: "📈 Open rate", value: openRate, suffix: "%", icon: "reports", trend: ["up", "live tracking"] },
    { label: "🚀 Campaigns", value: campaigns.length, icon: "dashboard", trend: ["flat", `${done} completed`] },
    { label: "🚫 Suppressed", value: supp, icon: "suppressions", trend: ["flat", "list protected"] },
  ];

  return (
    <div className="grid" style={{ gap: 20 }}>
      <div>
        <h2 className="greet">Welcome back <span className="wave">👋</span></h2>
        <div className="muted" style={{ fontSize: 13.5 }}>Here's how your sending looks today.</div>
      </div>

      <CommandBar setDraft={setDraft} go={go} />

      <Stagger className="grid stats">
        {stats.map((s) => (
          <Item key={s.label} className="card stat">
            <div className="ic"><Icon name={s.icon} /></div>
            <div className="label">{s.label}</div>
            <div className="value"><CountUp value={s.value} />{s.suffix || ""}</div>
            <div className="foot">
              <span className={`trend ${s.trend[0]}`}>{s.trend[0] === "up" && <Up />}{s.trend[1]}</span>
            </div>
          </Item>
        ))}
      </Stagger>

      <Stagger className="grid" style={{ gap: 20 }}>
        <Item className="card">
          <div className="section-head">
            <h3>📊 Delivered per campaign</h3>
            <span className="muted" style={{ fontSize: 13 }}>last {chartData.length || 0}</span>
          </div>
          {chartData.length ? <BarChart data={chartData} format={(v) => `${v.toLocaleString()} delivered`} />
            : <div className="empty"><div className="big">📭</div>No campaigns yet.<div style={{ marginTop: 14 }}><button className="btn" onClick={() => go("compose")}>Create your first</button></div></div>}
        </Item>

        <div className="row" style={{ gap: 20, alignItems: "stretch" }}>
          <Item className="card" style={{ flex: "2 1 420px" }}>
            <div className="section-head">
              <h3>🗓️ Recent campaigns</h3>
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
          </Item>

          <Item className="card" style={{ flex: "1 1 240px" }}>
            <div className="section-head"><h3>📬 SMTP</h3></div>
            <p className="muted" style={{ fontSize: 13, marginTop: 0 }}>Check your sending connection.</p>
            <button className="btn ghost" onClick={testSmtp} disabled={testing}>{testing ? "Testing…" : "Test connection"}</button>
            {smtp && <div style={{ marginTop: 14 }}><span className={`pill ${smtp.ok ? "ok" : "bad"}`}>{smtp.ok ? "Connected ✓" : "Error"}</span>
              <div className="muted" style={{ fontSize: 12.5, marginTop: 8 }}>{smtp.detail}</div></div>}
          </Item>
        </div>
      </Stagger>
    </div>
  );
}
