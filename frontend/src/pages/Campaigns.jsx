import { useEffect, useRef, useState } from "react";
import { api } from "../api";

const LIVE = new Set(["sending", "testing", "queued", "scheduled"]);
const statusClass = (s) =>
  s === "done" ? "ok" : LIVE.has(s) ? "warn" : s === "stopped" ? "bad" : "";

function ProgressBar({ c }) {
  const total = c.total || 0;
  const done = (c.sent || 0) + (c.failed || 0) + (c.skipped || 0);
  const pct = total ? Math.min(100, Math.round((done / total) * 100)) : (c.status === "done" ? 100 : 0);
  const sentPct = total ? Math.round(((c.sent || 0) / total) * 100) : 0;
  const live = LIVE.has(c.status);
  return (
    <div style={{ marginTop: 8 }}>
      <div style={{
        height: 10, borderRadius: 999, background: "var(--line, #e6e6e6)", overflow: "hidden",
        boxShadow: "inset 0 1px 2px rgba(0,0,0,.08)",
      }}>
        <div style={{
          width: `${pct}%`, height: "100%", borderRadius: 999,
          background: c.failed
            ? "linear-gradient(90deg, var(--accent,#2ecc71), #f5a623)"
            : "linear-gradient(90deg, var(--accent,#2ecc71), var(--accent2,#27ae60))",
          transition: "width .6s ease",
          backgroundSize: "200% 100%",
          animation: live ? "barflow 1.4s linear infinite" : "none",
        }} />
      </div>
      <div className="muted" style={{ fontSize: 11.5, marginTop: 5, display: "flex", gap: 12, flexWrap: "wrap" }}>
        <span><strong style={{ color: "var(--text)" }}>{pct}%</strong>{live && " · sending…"}</span>
        <span>✅ {c.sent}/{total} sent{sentPct ? ` (${sentPct}%)` : ""}</span>
        {c.failed > 0 && <span style={{ color: "#e67e22" }}>⚠️ {c.failed} failed</span>}
        {c.skipped > 0 && <span>⏭️ {c.skipped} skipped</span>}
        {(c.opens > 0 || c.clicks > 0) && <span>👁️ {c.opens} opens · 🖱️ {c.clicks} clicks</span>}
      </div>
    </div>
  );
}

export default function Campaigns({ go }) {
  const [rows, setRows] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const timer = useRef(null);

  const load = () =>
    api.listCampaigns().then((r) => { setRows(r); setLoaded(true); }).catch(() => setLoaded(true));

  useEffect(() => {
    load();
    return () => { if (timer.current) clearInterval(timer.current); };
  }, []);

  // Poll live while any campaign is actively sending; stop when all settle.
  const anyLive = rows.some((c) => LIVE.has(c.status));
  useEffect(() => {
    if (timer.current) { clearInterval(timer.current); timer.current = null; }
    if (anyLive) timer.current = setInterval(load, 2500);
    return () => { if (timer.current) clearInterval(timer.current); };
  }, [anyLive]);

  const stop = async (id) => { try { await api.stopCampaign(id); load(); } catch { /* ignore */ } };

  if (loaded && rows.length === 0) {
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
    <div className="grid" style={{ gap: 12 }}>
      <style>{`@keyframes barflow{0%{background-position:0% 0}100%{background-position:-200% 0}}`}</style>
      {anyLive && (
        <div className="muted" style={{ fontSize: 12.5 }}>
          <span style={{ display: "inline-block", width: 8, height: 8, borderRadius: 999, background: "var(--accent,#2ecc71)", marginRight: 6, animation: "barflow 1s linear infinite" }} />
          Live — refreshing every few seconds while sends are running.
        </div>
      )}
      {rows.map((c) => (
        <div key={c.id} className="card">
          <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start", gap: 10, flexWrap: "wrap" }}>
            <div style={{ minWidth: 0 }}>
              <strong>{c.name}</strong>
              <span className="pill accent" style={{ marginLeft: 8 }}>{c.mode}</span>
              <div className="muted" style={{ fontSize: 12, marginTop: 2 }}>{c.subject}</div>
            </div>
            <div className="row" style={{ gap: 8, alignItems: "center" }}>
              <span className={`pill ${statusClass(c.status)}`}>{c.status}</span>
              {LIVE.has(c.status) && (
                <button className="btn ghost" style={{ color: "var(--bad,#ff6b6b)" }} onClick={() => stop(c.id)}>Stop</button>
              )}
            </div>
          </div>
          <ProgressBar c={c} />
        </div>
      ))}
    </div>
  );
}
