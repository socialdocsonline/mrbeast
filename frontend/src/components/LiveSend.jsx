import { useEffect, useState, useRef } from "react";
import { motion } from "framer-motion";
import { api } from "../api";
import CountUp from "./CountUp";

// The centerpiece: a live, animated view of a campaign in flight so you can
// watch the beast work instead of staring at a frozen screen.
export default function LiveSend({ campaignId, onDone }) {
  const [c, setC] = useState(null);
  const [log, setLog] = useState([]);
  const lastSent = useRef(0);

  useEffect(() => {
    let alive = true;
    const poll = async () => {
      try {
        const data = await api.getCampaign(campaignId);
        if (!alive) return;
        setC(data);
        if (data.sent > lastSent.current) {
          const added = data.sent - lastSent.current;
          lastSent.current = data.sent;
          setLog((l) => [
            { k: "sent", t: `✓ delivered ${added} more (total ${data.sent})` },
            ...l,
          ].slice(0, 40));
        }
        if (["done", "stopped"].includes(data.status)) {
          onDone && onDone();
          return;
        }
      } catch (_) {}
      if (alive) setTimeout(poll, 1000);
    };
    poll();
    return () => { alive = false; };
  }, [campaignId]);

  if (!c) return <div className="card">Starting the engine…</div>;

  const done = c.sent + c.failed + c.skipped;
  const pct = c.total ? Math.round((done / c.total) * 100) : 0;
  const R = 54, C = 2 * Math.PI * R;

  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h3 style={{ margin: 0 }}>{c.name}</h3>
        <span className={`pill ${c.status === "done" ? "ok" : ""}`}>
          {c.dry_run ? "DRY RUN · " : ""}{c.status.toUpperCase()}
        </span>
      </div>

      <div className="ring-wrap" style={{ marginTop: 20 }}>
        <svg width="140" height="140" viewBox="0 0 140 140">
          <circle cx="70" cy="70" r={R} fill="none" stroke="rgba(120,140,255,0.15)" strokeWidth="12" />
          <motion.circle
            cx="70" cy="70" r={R} fill="none" stroke="url(#g)" strokeWidth="12"
            strokeLinecap="round" transform="rotate(-90 70 70)"
            strokeDasharray={C}
            animate={{ strokeDashoffset: C - (C * pct) / 100 }}
            transition={{ ease: "easeOut", duration: 0.6 }}
          />
          <defs>
            <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#00e5a8" />
              <stop offset="100%" stopColor="#7c5cff" />
            </linearGradient>
          </defs>
          <text x="70" y="66" textAnchor="middle" fill="#eaf0ff" fontSize="26" fontWeight="700">{pct}%</text>
          <text x="70" y="86" textAnchor="middle" fill="#8b96c4" fontSize="11">{done} / {c.total}</text>
        </svg>

        <div className="grid" style={{ flex: 1 }}>
          <div className="card stat"><div className="label">Delivered</div><div className="value beast"><CountUp value={c.sent} /></div></div>
          <div className="card stat"><div className="label">Failed</div><div className="value hot"><CountUp value={c.failed} /></div></div>
          <div className="card stat"><div className="label">Skipped</div><div className="value violet"><CountUp value={c.skipped} /></div></div>
        </div>
      </div>

      {["queued", "sending"].includes(c.status) && (
        <button className="btn hot" style={{ marginTop: 18 }} onClick={() => api.stopCampaign(c.id)}>
          Stop sending
        </button>
      )}

      <div className="log">
        {log.length === 0 && <div>Waiting for the first batch…</div>}
        {log.map((l, i) => (
          <div key={i} className={l.k}>{l.t}</div>
        ))}
      </div>
    </div>
  );
}
