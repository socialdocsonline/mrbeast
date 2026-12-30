import { useEffect, useState } from "react";
import { api } from "../api";

const DEFMODEL = {
  anthropic: "claude-haiku-5-5", openai: "gpt-4o-mini", gemini: "gemini-1.5-flash",
  mistral: "mistral-small-latest", deepseek: "deepseek-chat",
};
const PROVIDER_LABEL = {
  anthropic: "Anthropic", openai: "OpenAI", gemini: "Gemini", mistral: "Mistral", deepseek: "DeepSeek",
};
const KEY_HINT = {
  anthropic: "sk-ant-...", openai: "sk-...", gemini: "AIza...", mistral: "key...", deepseek: "sk-...",
};

export default function Settings() {
  const [f, setF] = useState(null);
  const [aiKey, setAiKey] = useState("");
  const [hasAiKey, setHasAiKey] = useState(false);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [aiTest, setAiTest] = useState(null);
  const [aiTesting, setAiTesting] = useState(false);

  // Security
  const [twoFA, setTwoFA] = useState(false);
  const [setup, setSetup] = useState(null);
  const [code, setCode] = useState("");
  const [secMsg, setSecMsg] = useState("");
  const [pwCur, setPwCur] = useState("");
  const [pwNew, setPwNew] = useState("");
  const [pwMsg, setPwMsg] = useState("");

  useEffect(() => {
    api.getSettings().then((s) => { setF(s); setHasAiKey(s.has_ai_key); }).catch((e) => setErr(e.message));
    api.me().then((u) => setTwoFA(u.totp_enabled)).catch(() => {});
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
  const disable2fa = async () => { try { await api.disable2fa(); setTwoFA(false); setSecMsg("2FA turned off."); } catch (e) { setSecMsg(e.message); } };
  const changePw = async () => {
    setPwMsg("");
    try { await api.changePassword({ current_password: pwCur, new_password: pwNew }); setPwCur(""); setPwNew(""); setPwMsg("Password changed ✓"); }
    catch (e) { setPwMsg(e.message); }
  };

  if (!f) return <div className="card">Loading settings…</div>;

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
          <input type="checkbox" checked={f.ai_enabled} onChange={(e) => set("ai_enabled", e.target.checked)} style={{ width: 16 }} />
          Enable Rotate mode (AI writes a personal email per customer)
        </label>
        <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
          <div>
            <label>AI provider</label>
            <select value={f.ai_provider || "anthropic"}
              onChange={(e) => setF({ ...f, ai_provider: e.target.value, ai_model: DEFMODEL[e.target.value] })}>
              <option value="anthropic">Anthropic (Claude)</option>
              <option value="openai">OpenAI (ChatGPT)</option>
              <option value="gemini">Google (Gemini)</option>
              <option value="mistral">Mistral</option>
              <option value="deepseek">DeepSeek</option>
            </select>
          </div>
          <div>
            <label>Model</label>
            <input value={f.ai_model} onChange={(e) => set("ai_model", e.target.value)} placeholder={DEFMODEL[f.ai_provider || "anthropic"]} />
          </div>
          <div>
            <label>{PROVIDER_LABEL[f.ai_provider || "anthropic"]} API key {hasAiKey && <span style={{ color: "var(--good)" }}>· saved</span>}</label>
            <input type="password" value={aiKey} onChange={(e) => setAiKey(e.target.value)} placeholder={hasAiKey ? "stored" : KEY_HINT[f.ai_provider || "anthropic"]} />
          </div>
          <div>
            <label>Speed — AI writers at once ({f.ai_concurrency || 10})</label>
            <input type="number" min="1" max="32" value={f.ai_concurrency ?? 10}
              onChange={(e) => set("ai_concurrency", Number(e.target.value))} />
            <div className="muted" style={{ fontSize: 11, marginTop: 4 }}>
              Higher = faster for big lists (e.g. 20 for 8,000). Limited by your provider's rate tier.
            </div>
          </div>
        </div>
        <div className="muted" style={{ fontSize: 11.5, marginTop: 6 }}>
          Switching provider? Paste that provider's API key above and Save. Keys: Anthropic console.anthropic.com · OpenAI platform.openai.com · Gemini aistudio.google.com · Mistral console.mistral.ai · DeepSeek platform.deepseek.com
        </div>
        <div className="row" style={{ marginTop: 10, alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <button className="btn ghost" onClick={testAi} disabled={aiTesting}>{aiTesting ? "Testing…" : "Test AI key"}</button>
          <span className="muted" style={{ fontSize: 12 }}>Tests the saved key — if you just pasted a new one, Save first.</span>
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
            ? <button className="btn ghost" onClick={disable2fa}>Turn off</button>
            : !setup && <button className="btn" onClick={startSetup}>Enable 2FA</button>}
        </div>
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
