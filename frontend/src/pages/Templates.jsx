import { useEffect, useState } from "react";
import { api } from "../api";
import { Stagger, Item } from "../components/Reveal";

export default function Templates({ go }) {
  const [rows, setRows] = useState([]);
  const load = () => api.listTemplates().then(setRows).catch(() => {});
  useEffect(() => { load(); }, []);

  const remove = async (id) => { await api.deleteTemplate(id); load(); };

  if (rows.length === 0) {
    return (
      <div className="card">
        <div className="empty">
          <div className="big">🗂️</div>
          No saved templates yet.
          <div className="muted" style={{ marginTop: 6 }}>Write a letter in Compose and hit “Save as template”.</div>
          <div style={{ marginTop: 14 }}><button className="btn" onClick={() => go("compose")}>Go to Compose</button></div>
        </div>
      </div>
    );
  }

  return (
    <Stagger className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))" }}>
      {rows.map((t) => (
        <Item key={t.id} className="card">
          <div className="section-head"><h3 style={{ fontSize: 16 }}>{t.name}</h3></div>
          <div className="muted" style={{ fontSize: 13, marginBottom: 10 }}>{t.subject || "No subject"}</div>
          <div className="card" style={{ background: "var(--surface-2)", maxHeight: 120, overflow: "hidden", fontSize: 12.5, padding: 12 }}
            dangerouslySetInnerHTML={{ __html: t.html_body }} />
          <div className="row" style={{ marginTop: 12 }}>
            <button className="btn ghost sm" onClick={() => remove(t.id)}>Delete</button>
          </div>
        </Item>
      ))}
    </Stagger>
  );
}
