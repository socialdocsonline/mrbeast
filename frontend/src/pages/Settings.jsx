import { useEffect, useState } from "react";
import { api, setToken } from "../api";
import { AI_PROVIDERS, getAiProvider } from "../aiProviders";

export default function Settings() {
  const [f, setF] = useState(null);
  const [aiKey, setAiKey] = useState("");
  const [hasAiKey, setHasAiKey] = useState(false);
  const [savedAiProvider, setSavedAiProvider] = useState("horde");
  const [savedAiModel, setSavedAiModel] = useState("");
  const [savedAiEnabled, setSavedAiEnabled] = useState(false);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [aiTest, setAiTest] = useState(null);
  const [aiTesting, setAiTesting] = useState(false);

  // Security
  const [twoFA, setTwoFA] = useState(false);
  const [setup, setSetup] = useState(null);
  const [code, setCode] = useState("");
  const [turningOff, setTurningOff] = useState(false);
  const [offPw, setOffPw] = useState("");
  const [offCode, setOffCode] = useState("");
  const [secMsg, setSecMsg] = useState("");
  const [pwCur, setPwCur] = useState("");
  const [pwNew, setPwNew] = useState("");
  const [pwMsg, setPwMsg] = useState("");

  useEffect(() => {
    api.getSettings().then((s) => { setF(s); setHasAiKey(s.has_ai_key); setSavedAiProvider(s.ai_provider || "horde"); setSavedAiModel(s.ai_model); setSavedAiEnabled(s.ai_enabled); }).catch((e) => setErr(e.message));
    api.me().then((u) => setTwoFA(u.totp_enabled)).catch(() => {});
  }, []);

  const set = (k, v) => {
    setF({ ...f, [k]: v }); setSaved(false);
    if (k === "ai_model" || k === "ai_enabled") setAiTest(null);
  };

  const save = async () => {
    setBusy(true); setErr(""); setSaved(false); setAiTest(null);
    try {
      const s = await api.saveSettings({ ...f, smtp_password: null, ai_api_key: aiKey || null });
      setF(s); setHasAiKey(s.has_ai_key); setSavedAiProvider(s.ai_provider || "horde"); setSavedAiModel(s.ai_model); setSavedAiEnabled(s.ai_enabled); setAiKey(""); setSaved(true);
    } catch (e) { setErr(e.message); }
    finally { setBusy(false); }
  };

  const clearAiKey = async () => {
    setBusy(true); setErr(""); setSaved(false); setAiTest(null);
    try {
      const s = await api.clearAiKey(f);
      setF(s); setHasAiKey(s.has_ai_key); setSavedAiProvider(s.ai_provider || "horde");
      setSavedAiModel(s.ai_model); setSavedAiEnabled(s.ai_enabled); setAiKey("");
    } catch (e) { setErr(e.message); }
    finally { setBusy(false); }
  };

  const testAi = async () => {
    setAiTesting(true); setAiTest(null);
    try { setAiTest(await api.testAi()); }
    catch (e) { setAiTest({ ok: false, detail: e.message }); }
    finally { setAiTesting(false); }
  };

  const startSetup = async () => { setSecMsg(""); try { setSetup(await api.setup2fa()); } catch (e) { setSecMsg(e.message); } };
  const confirm2fa = async () => {
    setSecMsg("");
    try { await api.enable2fa(code); setTwoFA(true); setSetup(null); setCode(""); setSecMsg("2FA is on ✓"); }
    catch (e) { setSecMsg(e.message); }
  };
  const disable2fa = async () => {
    setSecMsg("");
    try {
      await api.disable2fa(offPw, offCode);
      setTwoFA(false); setTurningOff(false); setOffPw(""); setOffCode(""); setSecMsg("2FA turned off.");
    } catch (e) { setSecMsg(e.message); }
  };
  const changePw = async () => {
    setPwMsg("");
    try {
      const res = await api.changePassword({ current_password: pwCur, new_password: pwNew });
      setToken(res.access_token); // other sessions are signed out; this one gets a fresh token
      setPwCur(""); setPwNew(""); setPwMsg("Password changed ✓");
    } catch (e) { setPwMsg(e.message); }
  };

  if (!f) return <div className="card">Loading settings…</div>;

  const selected = getAiProvider(f.ai_provider);
  const providerChanged = savedAiProvider !== selected.id;
  const hasSelectedAiKey = hasAiKey && !providerChanged;
  const aiConfigChanged = providerChanged || f.ai_model !== savedAiModel || f.ai_enabled !== savedAiEnabled || Boolean(aiKey.trim());
  const selectProvider = (id) => {
    const next = getAiProvider(id);
    setF({ ...f, ai_provider: next.id, ai_model: next.model });
    setAiKey("");
    setAiTest(null);
    setSaved(false);
  };

  return (
    <div className="grid" style={{ gap: 20 }}>
      <div className="card">
        <h3 style={{ marginTop: 0, fontSize: 15 }}>⚙️ Sending guardrails</h3>
        <div className="grid" style={{ gridTemplateColumns: "1fr 1fr 1fr" }}>
          <div><label style={{ marginTop: 0 }}>Emails / second</label><input type="number" value={f.throttle_per_second} onChange={(e) => set("throttle_per_second", +e.target.value)} /></div>
          <div><label style={{ marginTop: 0 }}>Batch size</label><input type="number" value={f.batch_size} onChange={(e) => set("batch_size", +e.target.value)} /></div>
          <div><label style={{ marginTop: 0 }}>Pause (seconds)</label><input type="number" value={f.pause_seconds} onChange={(e) => set("pause_seconds", +e.target.value)} /></div>
        </div>

        <h3 style={{ marginTop: 24, fontSize: 15 }}>🧠 Rotate AI (per-customer writing)</h3>
        <label style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--ink)" }}>
          <input type="checkbox" disabled={busy || aiTesting} checked={f.ai_enabled} onChange={(e) => set("ai_enabled", e.target.checked)} style={{ width: 16 }} />
          Enable Rotate mode (AI writes a personal email per customer)
        </label>
        <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
          <div>
            <label>AI provider</label>
            <select value={selected.id} disabled={busy || aiTesting} onChange={(e) => selectProvider(e.target.value)}>
              {AI_PROVIDERS.map((provider) => <option key={provider.id} value={provider.id}>{provider.label}</option>)}
            </select>
          </div>
          <div>
            <label>Model</label>
            <input value={f.ai_model} disabled={busy || aiTesting} onChange={(e) => set("ai_model", e.target.value)} placeholder={selected.model} />
          </div>
          <div>
            <label>{selected.label} API key {hasSelectedAiKey && <span style={{ color: "var(--good)" }}>· saved</span>}</label>
            <input type="password" disabled={busy || aiTesting} value={aiKey} onChange={(e) => { setAiKey(e.target.value); setAiTest(null); setSaved(false); }} placeholder={hasSelectedAiKey ? "stored" : selected.free ? "Leave blank — no key needed" : selected.keyHint} autoComplete="new-password" />
          </div>
          <div>
            <label>Speed — AI writers at once ({Math.min(f.ai_concurrency || 10, selected.free ? 3 : 32)})</label>
            <input type="number" min="1" max={selected.free ? 3 : 32} value={f.ai_concurrency ?? 10}
              onChange={(e) => set("ai_concurrency", Number(e.target.value))} />
            <div className="muted" style={{ fontSize: 11, marginTop: 4 }}>
              {selected.free
                ? "The free service writes up to 3 emails at a time, and each can take one to two minutes."
                : "Higher = faster for big lists (e.g. 20 for 8,000). Limited by your provider's rate tier."}
            </div>
          </div>
        </div>
        <div className="muted" style={{ fontSize: 11.5, marginTop: 6 }}>
          {selected.free ? (
            <>Free, with no account or API key. It is a community service, so replies are slow and an email that cannot be rewritten in time is sent as the normal one. <a href={selected.website} target="_blank" rel="noopener noreferrer">About AI Horde</a>.</>
          ) : (
            <><a href={selected.website} target="_blank" rel="noopener noreferrer">Get a {selected.label} API key</a>.
            {providerChanged ? " Switching provider replaces the existing saved key. Paste the new provider's key before saving." : " Your key is stored encrypted and is only used with this provider."}</>
          )}
        </div>
        <div className="row" style={{ marginTop: 10, alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <button className="btn ghost" onClick={testAi} disabled={aiTesting || busy || aiConfigChanged}>{aiTesting ? "Testing…" : selected.free ? "Test AI" : "Test AI key"}</button>
          {hasSelectedAiKey && <button className="btn ghost" onClick={clearAiKey} disabled={busy || aiTesting}>Clear saved key</button>}
          <span className="muted" style={{ fontSize: 12 }}>{aiConfigChanged ? "Save your AI settings before testing." : "Tests the saved AI configuration."}</span>
        </div>
        {aiTest && (
          <div className={aiTest.ok ? "muted" : "err"} style={{ fontSize: 13, marginTop: 8, color: aiTest.ok ? "var(--good)" : undefined }}>
            {aiTest.ok ? "✓ " : "✕ "}{aiTest.detail}
          </div>
        )}

        <h3 style={{ marginTop: 24, fontSize: 15 }}>✉️ Addresses</h3>
        <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
          <div><label style={{ marginTop: 0 }}>Reply-To (optional)</label><input value={f.reply_to} onChange={(e) => set("reply_to", e.target.value)} placeholder="replies@yourdomain.com" /></div>
          <div><label style={{ marginTop: 0 }}>BCC archive (optional)</label><input value={f.bcc} onChange={(e) => set("bcc", e.target.value)} placeholder="archive@yourdomain.com" /></div>
        </div>
        <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>Reply-To routes replies elsewhere; BCC silently copies every send to an archive mailbox.</div>

        <h3 style={{ marginTop: 24, fontSize: 15 }}>🛡️ Compliance &amp; footer</h3>
        <label style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--ink)" }}>
          <input type="checkbox" checked={f.append_unsubscribe} onChange={(e) => set("append_unsubscribe", e.target.checked)} style={{ width: 16 }} />
          Add a visible one-click unsubscribe link to every email
        </label>
        <label style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--ink)" }}>
          <input type="checkbox" checked={f.list_unsubscribe} onChange={(e) => set("list_unsubscribe", e.target.checked)} style={{ width: 16 }} />
          Add List-Unsubscribe header (Gmail/Yahoo one-click — big deliverability win)
        </label>
        <label>Public URL (for unsubscribe &amp; tracking links)</label>
        <input value={f.public_url} onChange={(e) => set("public_url", e.target.value)} placeholder="https://plutomail.site" />
        <label>Footer text (optional)</label>
        <textarea value={f.footer_text} onChange={(e) => set("footer_text", e.target.value)} style={{ minHeight: 70 }} />

        <h3 style={{ marginTop: 24, fontSize: 15 }}>📈 Tracking &amp; feedback</h3>
        <label style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--ink)" }}>
          <input type="checkbox" checked={f.track_default} onChange={(e) => set("track_default", e.target.checked)} style={{ width: 16 }} />
          Track opens &amp; clicks by default
        </label>
        <label>SES bounce/complaint webhook URL</label>
        <input readOnly value={f.webhook_url || "Set Public URL above + Save to generate"} onClick={(e) => e.target.select()} />

        {err && <div className="err">{err}</div>}
        <div className="row" style={{ marginTop: 18 }}>
          <button className="btn" onClick={save} disabled={busy}>{busy ? "Saving…" : "Save settings"}</button>
          {saved && <span className="pill ok">Saved</span>}
        </div>
      </div>

      {/* Security — separate from settings save */}
      <div className="card">
        <h3 style={{ marginTop: 0, fontSize: 15 }}>🔐 Security</h3>

        <div className="row" style={{ justifyContent: "space-between" }}>
          <div><strong>Two-factor authentication</strong><div className="muted" style={{ fontSize: 13 }}>Require a 6-digit code at login.</div></div>
          {twoFA
            ? <button className="btn ghost" onClick={() => { setTurningOff(!turningOff); setSecMsg(""); }}>{turningOff ? "Cancel" : "Turn off"}</button>
            : !setup && <button className="btn" onClick={startSetup}>Enable 2FA</button>}
        </div>
        {twoFA && turningOff && (
          <div className="card" style={{ background: "var(--surface-2)", marginTop: 12 }}>
            <div className="muted" style={{ fontSize: 13 }}>Confirm it's you: enter your password and a current 6-digit code.</div>
            <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
              <div><label style={{ marginTop: 0 }}>Password</label><input type="password" value={offPw} onChange={(e) => setOffPw(e.target.value)} /></div>
              <div><label style={{ marginTop: 0 }}>2FA code</label><input value={offCode} onChange={(e) => setOffCode(e.target.value)} placeholder="123456" /></div>
            </div>
            <div className="row" style={{ marginTop: 12 }}>
              <button className="btn ghost" onClick={disable2fa} disabled={!offPw || !offCode}>Turn off 2FA</button>
            </div>
          </div>
        )}
        {setup && (
          <div className="card" style={{ background: "var(--surface-2)", marginTop: 12 }}>
            <div className="muted" style={{ fontSize: 13 }}>In your authenticator app (Google Authenticator, Authy…) add a key with this secret:</div>
            <div style={{ fontFamily: "ui-monospace, monospace", fontSize: 16, fontWeight: 700, margin: "10px 0", userSelect: "all" }}>{setup.secret}</div>
            <label style={{ marginTop: 0 }}>Enter the 6-digit code to confirm</label>
            <div className="row"><input value={code} onChange={(e) => setCode(e.target.value)} placeholder="123456" style={{ maxWidth: 160 }} /><button className="btn" onClick={confirm2fa}>Confirm</button></div>
          </div>
        )}
        {secMsg && <div className="muted" style={{ fontSize: 13, marginTop: 8, color: secMsg.includes("✓") ? "var(--good)" : "var(--bad)" }}>{secMsg}</div>}

        <h3 style={{ marginTop: 24, fontSize: 15 }}>Change password</h3>
        <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
          <div><label style={{ marginTop: 0 }}>Current password</label><input type="password" value={pwCur} onChange={(e) => setPwCur(e.target.value)} /></div>
          <div><label style={{ marginTop: 0 }}>New password</label><input type="password" value={pwNew} onChange={(e) => setPwNew(e.target.value)} /></div>
        </div>
        <div className="row" style={{ marginTop: 12 }}>
          <button className="btn ghost" onClick={changePw} disabled={!pwCur || !pwNew}>Update password</button>
          {pwMsg && <span className="muted" style={{ fontSize: 13, color: pwMsg.includes("✓") ? "var(--good)" : "var(--bad)" }}>{pwMsg}</span>}
        </div>
      </div>
    </div>
  );
}
