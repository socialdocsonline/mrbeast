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

      <SmtpAccounts />
    </div>
  );
}

const BLANK = { label: "", host: "", port: 587, username: "", password: "", use_ssl: false, from_email: "", from_name: "", daily_limit: 0, active: true };

// Extra SMTP accounts — the send engine rotates across the primary + these, each with
// its own daily cap, to spread volume for throughput and sender reputation.
function SmtpAccounts() {
  const [rows, setRows] = useState([]);
  const [showAdd, setShowAdd] = useState(false);
  const [form, setForm] = useState(BLANK);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [tests, setTests] = useState({});

  const load = () => api.smtpAccounts().then(setRows).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);
  const set = (k, v) => setForm({ ...form, [k]: v });

  const add = async () => {
    setBusy(true); setErr("");
    try { await api.addSmtpAccount(form); setForm(BLANK); setShowAdd(false); load(); }
    catch (e) { setErr(e.message); } finally { setBusy(false); }
  };
  const toggle = async (a) => { try { await api.updateSmtpAccount(a.id, { ...a, password: "", active: !a.active }); load(); } catch (e) { setErr(e.message); } };
  const remove = async (a) => { if (!window.confirm(`Remove ${a.label || a.host}?`)) return; try { await api.deleteSmtpAccount(a.id); load(); } catch (e) { setErr(e.message); } };
  const test = async (a) => {
    setTests((t) => ({ ...t, [a.id]: "…" }));
    try { const r = await api.testSmtpAccount(a.id); setTests((t) => ({ ...t, [a.id]: r.ok ? "ok" : r.detail })); }
    catch (e) { setTests((t) => ({ ...t, [a.id]: e.message })); }
  };

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
        <div>
          <strong>🔁 Extra sending accounts (rotation)</strong>
          <div className="muted" style={{ fontSize: 12.5, marginTop: 2 }}>
            Sends rotate across your primary SMTP + these. Set a daily cap per account to spread volume and protect reputation.
          </div>
        </div>
        <button className="btn ghost" onClick={() => setShowAdd(!showAdd)}>{showAdd ? "Cancel" : "+ Add account"}</button>
      </div>

      {err && <div className="err">{err}</div>}

      {rows.map((a) => (
        <div key={a.id} className="card" style={{ marginTop: 10, background: "var(--surface-2)", opacity: a.active ? 1 : 0.55 }}>
          <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
            <div>
              <strong>{a.label || a.host}</strong>
              <span className="muted" style={{ marginLeft: 8, fontSize: 12.5 }}>{a.username || "(no user)"} @ {a.host}:{a.port}</span>
              <div className="muted" style={{ fontSize: 12, marginTop: 3 }}>
                Daily cap: {a.daily_limit ? a.daily_limit.toLocaleString() : "unlimited"} · sent today: {a.sent_today}
                {tests[a.id] && <span style={{ marginLeft: 8, color: tests[a.id] === "ok" ? "var(--good)" : "var(--bad)" }}>{tests[a.id] === "ok" ? "✓ connects" : tests[a.id] === "…" ? "testing…" : `✕ ${tests[a.id]}`}</span>}
              </div>
            </div>
            <div className="row" style={{ gap: 6 }}>
              <button className="btn ghost" onClick={() => test(a)}>Test</button>
              <button className="btn ghost" onClick={() => toggle(a)}>{a.active ? "Disable" : "Enable"}</button>
              <button className="btn ghost" style={{ color: "var(--bad,#ff6b6b)" }} onClick={() => remove(a)}>Remove</button>
            </div>
          </div>
        </div>
      ))}

      {showAdd && (
        <div className="card" style={{ marginTop: 12, background: "var(--surface-2)" }}>
          <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            <div><label>Label</label><input value={form.label} onChange={(e) => set("label", e.target.value)} placeholder="SES #2 / Mailgun" /></div>
            <div><label>Daily cap (0 = unlimited)</label><input type="number" min="0" value={form.daily_limit} onChange={(e) => set("daily_limit", +e.target.value)} /></div>
            <div><label>SMTP host</label><input value={form.host} onChange={(e) => set("host", e.target.value)} placeholder="email-smtp.eu-west-1.amazonaws.com" /></div>
            <div><label>Port</label><input type="number" value={form.port} onChange={(e) => set("port", +e.target.value)} /></div>
            <div><label>Username</label><input value={form.username} onChange={(e) => set("username", e.target.value)} /></div>
            <div><label>Password</label><input type="password" value={form.password} onChange={(e) => set("password", e.target.value)} /></div>
            <div><label>From email (optional)</label><input value={form.from_email} onChange={(e) => set("from_email", e.target.value)} placeholder="inherits primary if blank" /></div>
            <div><label>From name (optional)</label><input value={form.from_name} onChange={(e) => set("from_name", e.target.value)} /></div>
          </div>
          <label style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--ink)", marginTop: 10 }}>
            <input type="checkbox" checked={form.use_ssl} onChange={(e) => set("use_ssl", e.target.checked)} style={{ width: 16 }} />
            Use SSL (port 465)
          </label>
          <button className="btn" style={{ marginTop: 14 }} onClick={add} disabled={busy || !form.host}>{busy ? "Adding…" : "Add account"}</button>
        </div>
      )}
    </div>
  );
}
