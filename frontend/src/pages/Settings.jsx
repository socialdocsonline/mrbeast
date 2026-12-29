import { useEffect, useState } from "react";
import { api } from "../api";

// Everything except SMTP (which has its own page): sending guardrails, Rotate AI,
// compliance/footer, and tracking/feedback.
export default function Settings() {
  const [f, setF] = useState(null);
  const [aiKey, setAiKey] = useState("");
  const [hasAiKey, setHasAiKey] = useState(false);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    api.getSettings().then((s) => { setF(s); setHasAiKey(s.has_ai_key); }).catch((e) => setErr(e.message));
  }, []);

  const set = (k, v) => { setF({ ...f, [k]: v }); setSaved(false); };

  const save = async () => {
    setBusy(true); setErr(""); setSaved(false);
    try {
      const s = await api.saveSettings({ ...f, smtp_password: null, ai_api_key: aiKey || null });
      setF(s); setHasAiKey(s.has_ai_key); setAiKey(""); setSaved(true);
    } catch (e) { setErr(e.message); }
    finally { setBusy(false); }
  };

  if (!f) return <div className="card">Loading settings…</div>;

  return (
    <div className="card">
      <h3 style={{ marginTop: 0, fontSize: 15 }}>⚙️ Sending guardrails</h3>
      <div className="grid" style={{ gridTemplateColumns: "1fr 1fr 1fr" }}>
        <div><label style={{ marginTop: 0 }}>Emails / second</label><input type="number" value={f.throttle_per_second} onChange={(e) => set("throttle_per_second", +e.target.value)} /></div>
        <div><label style={{ marginTop: 0 }}>Batch size</label><input type="number" value={f.batch_size} onChange={(e) => set("batch_size", +e.target.value)} /></div>
        <div><label style={{ marginTop: 0 }}>Pause (seconds)</label><input type="number" value={f.pause_seconds} onChange={(e) => set("pause_seconds", +e.target.value)} /></div>
      </div>

      <h3 style={{ marginTop: 24, fontSize: 15 }}>🧠 Rotate AI (per-customer writing)</h3>
      <label style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--ink)" }}>
        <input type="checkbox" checked={f.ai_enabled} onChange={(e) => set("ai_enabled", e.target.checked)} style={{ width: 16 }} />
        Enable Rotate mode (AI writes a personal email per customer)
      </label>
      <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
        <div><label>Model</label><input value={f.ai_model} onChange={(e) => set("ai_model", e.target.value)} placeholder="claude-haiku-5-5" /></div>
        <div>
          <label>Anthropic API key {hasAiKey && <span style={{ color: "var(--good)" }}>· saved</span>}</label>
          <input type="password" value={aiKey} onChange={(e) => setAiKey(e.target.value)} placeholder={hasAiKey ? "•••••••• stored" : "sk-ant-..."} />
        </div>
      </div>
      <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>Key from console.anthropic.com. Rotate ≈ $0.0007/email; Stable is free.</div>

      <h3 style={{ marginTop: 24, fontSize: 15 }}>🛡️ Compliance &amp; footer</h3>
      <label style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--ink)" }}>
        <input type="checkbox" checked={f.append_unsubscribe} onChange={(e) => set("append_unsubscribe", e.target.checked)} style={{ width: 16 }} />
        Add a one-click unsubscribe link to every email
      </label>
      <label>Public URL (for unsubscribe &amp; tracking links)</label>
      <input value={f.public_url} onChange={(e) => set("public_url", e.target.value)} placeholder="https://plutomail.site" />
      <label>Footer text (optional — business name &amp; address)</label>
      <textarea value={f.footer_text} onChange={(e) => set("footer_text", e.target.value)} style={{ minHeight: 70 }} />

      <h3 style={{ marginTop: 24, fontSize: 15 }}>📈 Tracking &amp; feedback</h3>
      <label style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--ink)" }}>
        <input type="checkbox" checked={f.track_default} onChange={(e) => set("track_default", e.target.checked)} style={{ width: 16 }} />
        Track opens &amp; clicks by default (each campaign can override)
      </label>
      <label>SES bounce/complaint webhook URL</label>
      <input readOnly value={f.webhook_url || "Set Public URL above + Save to generate"} onClick={(e) => e.target.select()} />
      <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>
        In AWS SNS, subscribe this HTTPS URL to your SES bounce/complaint topic — they then auto-add to Suppressions.
      </div>

      {err && <div className="err">{err}</div>}

      <div className="row" style={{ marginTop: 18 }}>
        <button className="btn" onClick={save} disabled={busy}>{busy ? "Saving…" : "Save settings"}</button>
        {saved && <span className="pill ok">Saved ✓</span>}
      </div>
    </div>
  );
}
