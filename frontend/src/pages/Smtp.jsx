import { useEffect, useState } from "react";
import { api } from "../api";

// Dedicated SMTP page: just the connection details + a test. Campaigns use whatever
// is saved here.
export default function Smtp() {
  const [f, setF] = useState(null);
  const [pw, setPw] = useState("");
  const [hasPw, setHasPw] = useState(false);
  const [test, setTest] = useState(null);
  const [testing, setTesting] = useState(false);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    api.getSettings().then((s) => { setF(s); setHasPw(s.has_password); }).catch((e) => setErr(e.message));
  }, []);

  const set = (k, v) => { setF({ ...f, [k]: v }); setSaved(false); };

  const save = async () => {
    setBusy(true); setErr(""); setSaved(false);
    try {
      const s = await api.saveSettings({ ...f, smtp_password: pw || null, ai_api_key: null });
      setF(s); setHasPw(s.has_password); setPw(""); setSaved(true);
    } catch (e) { setErr(e.message); }
    finally { setBusy(false); }
  };

  const runTest = async () => {
    setTesting(true); setTest(null);
    try { setTest(await api.smtpTest()); } catch (e) { setTest({ ok: false, detail: e.message }); }
    finally { setTesting(false); }
  };

  if (!f) return <div className="card">Loading SMTP…</div>;

  const presets = [
    ["AWS SES", "email-smtp.us-east-1.amazonaws.com", 587],
    ["Gmail", "smtp.gmail.com", 587],
    ["Mailgun", "smtp.mailgun.org", 587],
    ["Postmark", "smtp.postmarkapp.com", 587],
  ];

  return (
    <div>
      <div className="row" style={{ justifyContent: "flex-end", marginBottom: 16 }}>
        <button className="btn ghost" onClick={runTest} disabled={testing}>{testing ? "Testing…" : "Test connection"}</button>
        {test && <span className={`pill ${test.ok ? "ok" : "bad"}`}>{test.ok ? "SMTP OK ✓" : "SMTP error"}</span>}
      </div>
      {test && <div className="card" style={{ marginBottom: 16, color: test.ok ? "var(--good)" : "var(--bad)" }}>{test.detail}</div>}

      <div className="card">
        <div className="row" style={{ marginBottom: 6 }}>
          {presets.map(([label, host, port]) => (
            <button key={label} className="btn ghost sm" onClick={() => setF({ ...f, smtp_host: host, smtp_port: port })}>{label}</button>
          ))}
        </div>

        <div className="grid" style={{ gridTemplateColumns: "2fr 1fr" }}>
          <div>
            <label>SMTP host</label>
            <input value={f.smtp_host} onChange={(e) => set("smtp_host", e.target.value)} placeholder="smtp.yourprovider.com" />
          </div>
          <div>
            <label>Port</label>
            <input type="number" value={f.smtp_port} onChange={(e) => set("smtp_port", +e.target.value)} />
          </div>
        </div>

        <label>SMTP username</label>
        <input value={f.smtp_user} onChange={(e) => set("smtp_user", e.target.value)} placeholder="SMTP user / access key" />

        <label>SMTP password {hasPw && <span style={{ color: "var(--good)" }}>· saved (leave blank to keep)</span>}</label>
        <input type="password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder={hasPw ? "•••••••• stored" : "SMTP password / secret key"} />

        <label style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--ink)", marginTop: 14 }}>
          <input type="checkbox" checked={f.smtp_use_ssl} onChange={(e) => set("smtp_use_ssl", e.target.checked)} style={{ width: 16 }} />
          Use SSL (port 465). Leave off for STARTTLS (587).
        </label>

        <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", marginTop: 8 }}>
          <div>
            <label>From email</label>
            <input value={f.from_email} onChange={(e) => set("from_email", e.target.value)} placeholder="billing@yourdomain.com" />
          </div>
          <div>
            <label>From name</label>
            <input value={f.from_name} onChange={(e) => set("from_name", e.target.value)} />
          </div>
        </div>

        {err && <div className="err">{err}</div>}

        <div className="row" style={{ marginTop: 18 }}>
          <button className="btn" onClick={save} disabled={busy}>{busy ? "Saving…" : "Save SMTP"}</button>
          {saved && <span className="pill ok">Saved ✓</span>}
          <span className="muted" style={{ fontSize: 13 }}>Then hit Test connection above.</span>
        </div>
      </div>
    </div>
  );
}
