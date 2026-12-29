import { useEffect, useState } from "react";
import { api } from "../api";
import BarChart from "../components/BarChart";
import CountUp from "../components/CountUp";
import { Stagger, Item } from "../components/Reveal";

export default function Reports() {
  const [rows, setRows] = useState([]);
  useEffect(() => { api.listCampaigns().then(setRows).catch(() => {}); }, []);

  const sent = rows.reduce((a, c) => a + c.sent, 0);
  const failed = rows.reduce((a, c) => a + c.failed, 0);
  const opens = rows.reduce((a, c) => a + (c.opens || 0), 0);
  const clicks = rows.reduce((a, c) => a + (c.clicks || 0), 0);
  const attempted = sent + failed;
  const rate = attempted ? Math.round((sent / attempted) * 100) : 0;
  const openRate = sent ? Math.round((opens / sent) * 100) : 0;
  const clickRate = sent ? Math.round((clicks / sent) * 100) : 0;

  const byCampaign = rows.slice(0, 10).reverse().map((c) => ({ label: `#${c.id}`, value: c.sent }));

  const cards = [
    { label: "📬 Delivered", value: sent },
    { label: "📈 Open rate", value: openRate, suffix: "%" },
    { label: "🔗 Click rate", value: clickRate, suffix: "%" },
    { label: "✅ Delivery rate", value: rate, suffix: "%" },
  ];

  return (
    <div className="grid" style={{ gap: 20 }}>
      <Stagger className="grid stats">
        {cards.map((c) => (
          <Item key={c.label} className="card stat">
            <div className="label">{c.label}</div>
            <div className="value"><CountUp value={c.value} />{c.suffix || ""}</div>
          </Item>
        ))}
      </Stagger>

      <Stagger className="grid" style={{ gap: 20 }}>
        <Item className="card">
          <div className="section-head"><h3>📊 Delivered by campaign</h3></div>
          {byCampaign.length ? <BarChart data={byCampaign} format={(v) => `${v.toLocaleString()} delivered`} />
            : <div className="empty">Run a campaign to see reports.</div>}
        </Item>

        <Item className="card">
          <div className="section-head"><h3>📈 Open &amp; click tracking</h3><span className="pill ok">live</span></div>
          <p className="muted" style={{ marginTop: 0, fontSize: 14 }}>
            Turn on “Track opens &amp; clicks” in Compose (or set it as default in Settings) and these rates fill in per campaign.
          </p>
        </Item>
      </Stagger>
    </div>
  );
}
