import { Stagger, Item } from "../components/Reveal";

// Automations — scaffolded now, wired in a later phase. Shown honestly as "coming".
const FLOWS = [
  { ic: "🔁", name: "Renewal reminders", desc: "Auto-email customers a set number of days before their subscription renews." },
  { ic: "👋", name: "Welcome series", desc: "Greet new customers and introduce what they signed up for." },
  { ic: "⏰", name: "Follow-ups", desc: "Nudge anyone who didn't act, on your schedule." },
  { ic: "💳", name: "Failed-payment nudge", desc: "Prompt customers to update their card after a declined charge." },
  { ic: "🪃", name: "Win-back", desc: "Re-engage customers who've gone quiet for a while." },
];

export default function Automations() {
  return (
    <div className="grid" style={{ gap: 20 }}>
      <div className="card" style={{ background: "var(--accent-soft)", borderColor: "transparent" }}>
        <div className="section-head"><h3 style={{ color: "var(--accent)" }}>Automations are on the way</h3><span className="pill accent">next phase</span></div>
        <p style={{ margin: 0, fontSize: 14 }}>These run on their own once enabled — built on the same engine (throttled, crash-safe, Rotate-capable). Here's what's coming.</p>
      </div>
      <Stagger className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))" }}>
        {FLOWS.map((f) => (
          <Item key={f.name} className="card">
            <div style={{ fontSize: 28, marginBottom: 10 }}>{f.ic}</div>
            <div className="section-head" style={{ margin: "0 0 8px" }}>
              <h3 style={{ fontSize: 16 }}>{f.name}</h3>
              <span className="pill">soon</span>
            </div>
            <p className="muted" style={{ margin: 0, fontSize: 13.5, lineHeight: 1.5 }}>{f.desc}</p>
          </Item>
        ))}
      </Stagger>
    </div>
  );
}
