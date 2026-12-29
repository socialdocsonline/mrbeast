import { useState } from "react";

// Clean single-series bar chart: thin bars, rounded tops, recessive baseline,
// hover tooltip. Colors come from the active theme.
export default function BarChart({ data, height = 190, format = (v) => v }) {
  const [hover, setHover] = useState(null);
  if (!data || data.length === 0) {
    return <div className="empty" style={{ padding: 30 }}>No data yet.</div>;
  }
  const max = Math.max(...data.map((d) => d.value), 1);
  const W = 680, H = height, pad = 28, gap = 10;
  const n = data.length;
  const bw = Math.max(8, (W - pad * 2 - gap * (n - 1)) / n);

  return (
    <div style={{ position: "relative" }}>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: "auto", overflow: "visible" }}>
        <line x1={pad} y1={H - 22} x2={W - pad} y2={H - 22} stroke="var(--border)" strokeWidth="1" />
        {data.map((d, i) => {
          const x = pad + i * (bw + gap);
          const bh = Math.max(2, (d.value / max) * (H - 54));
          const y = H - 22 - bh;
          return (
            <g key={i} onMouseEnter={() => setHover({ i, x: x + bw / 2, y })} onMouseLeave={() => setHover(null)}>
              <rect x={x} y={0} width={bw} height={H - 22} fill="transparent" />
              <rect x={x} y={y} width={bw} height={bh} rx="4" fill="var(--accent)"
                opacity={hover && hover.i !== i ? 0.45 : 1} />
              <text x={x + bw / 2} y={H - 7} textAnchor="middle" fontSize="11" fill="var(--muted)">{d.label}</text>
            </g>
          );
        })}
      </svg>
      {hover && (
        <div style={{
          position: "absolute", left: `${(hover.x / W) * 100}%`, top: `${(hover.y / H) * 100}%`,
          transform: "translate(-50%, -130%)",
          background: "var(--ink)", color: "var(--surface)", padding: "5px 9px", borderRadius: 8,
          fontSize: 12, fontWeight: 600, whiteSpace: "nowrap", pointerEvents: "none",
        }}>
          {format(data[hover.i].value)}
        </div>
      )}
    </div>
  );
}
