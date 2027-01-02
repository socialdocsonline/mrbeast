import { useState, useEffect } from "react";
import LiveSend from "../components/LiveSend";
import { api } from "../api";

// Parse a pasted/uploaded list: CSV/TXT, one per line, "email" or "email,name".
function parseList(text) {
  const out = [];
  for (const line of text.split(/\r?\n/)) {
    const s = line.trim();
    if (!s) continue;
    const [email, ...rest] = s.split(",");
    if (email.includes("@")) out.push({ email: email.trim(), name: rest.join(",").trim() || null });
  }
  return out;
}

// The letters that have a look-alike. Keep this the same as LOOKALIKES in
// backend/app/homoglyphs.py; it is only used to tell the user how much will change.
const HOMOGLYPH_LETTERS = /[acehijopsxyABCEHJKMOPTX]/g;

function homoglyphCount(subject) {
  return (subject.match(HOMOGLYPH_LETTERS) || []).length;
}

export default function Compose({ draft, setDraft }) {
  const [name, setName] = useState("");
  const [subject, setSubject] = useState("");
  const [html, setHtml] = useState("<p>Hi {name},</p>\n<p>Happy New Year in advance! 🚀</p>");
  const [list, setList] = useState("");
  const [mode, setMode] = useState("stable");
  const [dryRun, setDryRun] = useState(true);
  const [scheduleAt, setScheduleAt] = useState("");
  const [track, setTrack] = useState(false);
  const [abOn, setAbOn] = useState(false);
  const [subjectB, setSubjectB] = useState("");
  const [homoglyph, setHomoglyph] = useState(false);
  const [abPercent, setAbPercent] = useState(20);
  const [preview, setPreview] = useState(false);
  const [samples, setSamples] = useState(null);
  const [sampling, setSampling] = useState(false);
  const [running, setRunning] = useState(null);
  const [scheduledInfo, setScheduledInfo] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [subjectCheck, setSubjectCheck] = useState(null);

  const [templates, setTemplates] = useState([]);
  const [testEmail, setTestEmail] = useState("");
  const [testMsg, setTestMsg] = useState(null);
  const [aiNote, setAiNote] = useState("");
  const [subjectOpts, setSubjectOpts] = useState([]);
  const [genBusy, setGenBusy] = useState(false);
  const [polish, setPolish] = useState(null);
  const [polishBusy, setPolishBusy] = useState(false);
  const [preheader, setPreheader] = useState("");
  const [attachFile, setAttachFile] = useState(null);

  useEffect(() => { api.listTemplates().then(setTemplates).catch(() => {}); }, []);

  // Prefill from the AI command bar draft.
  useEffect(() => {
    if (!draft) return;
    setName(draft.name || "");
    setSubject(draft.subject || "");
    if (draft.html_body) setHtml(draft.html_body);
    if (draft.mode) setMode(draft.mode);
    setAiNote(draft.audience_note || "");
    if (draft.schedule_at) {
      const d = new Date(draft.schedule_at);
      if (!isNaN(d.getTime())) {
        const p = (n) => String(n).padStart(2, "0");
        setScheduleAt(`${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`);
      }
    }
    setDraft && setDraft(null);
  }, [draft]);

  // Check the subject for common spam signs shortly after typing stops.
  useEffect(() => {
    if (!subject.trim()) { setSubjectCheck(null); return; }
    let current = true;
    const timer = setTimeout(() => {
      api.subjectCheck({ subject })
        .then((r) => { if (current) setSubjectCheck(r); })
        .catch(() => { if (current) setSubjectCheck(null); });
    }, 350);
    return () => { current = false; clearTimeout(timer); };
  }, [subject]);

  const recipients = parseList(list);
  // A rough guess at the price of a low-cost uncensored model ($0.15 per million tokens
  // sent, $0.60 per million generated). AI Horde is free, and real prices differ.
  const perEmail = (html.length / 4 + 2000) * 0.15e-6 + (html.length / 2 + 500) * 0.6e-6;
  const estTotal = mode === "rotate" ? perEmail * recipients.length : 0;

  const onFile = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setList(String(reader.result || ""));
    reader.readAsText(file);
  };

  const loadTemplate = (id) => {
    const t = templates.find((x) => String(x.id) === String(id));
    if (!t) return;
    setName(t.name);
    setSubject(t.subject);
    setHtml(t.html_body);
    if (t.mode) setMode(t.mode);
    setSubjectB(t.subject_b || "");
    setAbOn(!!t.ab_test);
    if (t.ab_percent) setAbPercent(t.ab_percent);
  };

  const saveTemplate = async () => {
    try {
      await api.saveTemplate({
        name: name || subject || "Untitled template",
        subject, html_body: html,
        mode, subject_b: subjectB, ab_test: abOn, ab_percent: Number(abPercent),
      });
      setTemplates(await api.listTemplates());
      setErr("");
    } catch (e) { setErr(e.message); }
  };

  const genSubjects = async () => {
    setGenBusy(true); setErr("");
    try {
      const r = await api.aiSubjects({ subject, html_body: html });
      if (r.ok) setSubjectOpts(r.subjects); else setErr(r.detail);
    } catch (e) { setErr(e.message); } finally { setGenBusy(false); }
  };

  const runPolish = async () => {
    setPolishBusy(true); setErr(""); setPolish(null);
    try { setPolish(await api.aiPolish({ subject, html_body: html })); }
    catch (e) { setErr(e.message); } finally { setPolishBusy(false); }
  };

  const sendTest = async () => {
    setTestMsg(null);
    try {
      const r = await api.testSend({ to: testEmail, subject: subject || undefined, html_body: html || undefined, homoglyph_subject: homoglyph });
      setTestMsg(r);
    } catch (e) { setTestMsg({ ok: false, detail: e.message }); }
  };

  const runPreview = async () => {
    setSampling(true); setErr(""); setSamples(null);
    try {
      setSamples(await api.previewCampaign({ subject, html_body: html, recipients: recipients.slice(0, 10), mode, homoglyph_subject: homoglyph }));
    } catch (e) { setErr(e.message); }
    finally { setSampling(false); }
  };

  const launch = async () => {
    setErr(""); setBusy(true);
    try {
      const c = await api.createCampaign({
        name: name || "Untitled campaign",
        subject, html_body: html, preheader, recipients, mode, dry_run: dryRun,
        schedule_at: scheduleAt ? new Date(scheduleAt).toISOString() : null,
        track, subject_b: subjectB, ab_test: abOn, ab_percent: Number(abPercent),
        homoglyph_subject: homoglyph,
      });
      if (attachFile) await api.uploadAttachment(c.id, attachFile);
      const sent = await api.sendCampaign(c.id);
      if (sent.status === "scheduled") setScheduledInfo(scheduleAt);
      else setRunning(c.id);
    } catch (e) { setErr(e.message); }
    finally { setBusy(false); }
  };

  if (running) {
    return (
      <div>
        <LiveSend campaignId={running} onDone={() => {}} />
        <button className="btn ghost" style={{ marginTop: 16 }} onClick={() => setRunning(null)}>New campaign</button>
      </div>
    );
  }

  if (scheduledInfo) {
    return (
      <div>
        <div className="card">
          <div className="section-head"><h3>Scheduled ✓</h3></div>
          <p>Your campaign is queued to send at <strong>{new Date(scheduledInfo).toLocaleString()}</strong>. You can close the tab — the worker handles it.</p>
          <button className="btn ghost" onClick={() => { setScheduledInfo(null); setScheduleAt(""); }}>New campaign</button>
        </div>
      </div>
    );
  }

  return (
    <div>
      <div className="card">
        {aiNote && (
          <div style={{ background: "var(--accent-soft)", color: "var(--accent)", padding: "10px 14px", borderRadius: 11, fontSize: 13, marginBottom: 14 }}>
            ✦ AI drafted this for you. Suggested audience: <strong>{aiNote}</strong> — add those recipients below, review, and send.
          </div>
        )}
        {/* Templates */}
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div style={{ flex: 1 }}>
            <label>Start from a template</label>
            <select onChange={(e) => loadTemplate(e.target.value)} defaultValue=""
              style={{ width: "100%", background: "rgba(8,10,20,0.7)", color: "var(--ink)", border: "1px solid var(--panel-brd)", borderRadius: 12, padding: "12px 14px" }}>
              <option value="">— none —</option>
              {templates.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
          </div>
          <button className="btn ghost" style={{ marginTop: 22 }} onClick={saveTemplate} disabled={!html}>Save as template</button>
        </div>

        {/* Mode switch */}
        <label style={{ marginTop: 16 }}>Send mode</label>
        <div className="row" style={{ gap: 10 }}>
          <button className={`btn ${mode === "stable" ? "" : "ghost"}`} onClick={() => setMode("stable")}>Stable — same to all</button>
          <button className={`btn ${mode === "rotate" ? "" : "ghost"}`} onClick={() => setMode("rotate")}>Rotate (AI) — personal</button>
        </div>
        {mode === "rotate" && (
          <div style={{ color: "var(--muted)", fontSize: 13, marginTop: 8 }}>
            The AI improves the writing of your letter and rebuilds it in a different design for each customer (12 designs in turn) using only the colors in your HTML. Your message, offer and facts are checked against the original, and links, prices and dates stay locked. If no version passes, that customer gets your original letter.
          </div>
        )}

        <label>Campaign name</label>
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="January renewal reminder" />
        <label>Subject</label>
        <input value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="A quick note for the new year" />
        <div className="row" style={{ marginTop: 6, alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <button className={`btn ${homoglyph ? "" : "ghost"}`} onClick={() => setHomoglyph(!homoglyph)} disabled={busy} aria-pressed={homoglyph}>
            Homoglyph: {homoglyph ? "On" : "Off"}
          </button>
          <span className="muted" style={{ fontSize: 12 }}>
            Sends the subject with look-alike letters. It looks the same, but is written with different characters.
          </span>
        </div>
        {homoglyph && (
          <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>
            {subject && homoglyphCount(subject) > 0
              ? `${homoglyphCount(subject)} of ${subject.length} characters in this subject will be replaced. The subject is saved as you typed it.`
              : "None of the characters in this subject has a look-alike, so it will be sent unchanged."}
            {" "}Some spam filters treat unusual letters as a sign of spam, so check where your emails land.
          </div>
        )}
        {subjectCheck && subject.trim() && (
          <div aria-live="polite" style={{ fontSize: 12, marginTop: 6, color: subjectCheck.ok ? "var(--good)" : "var(--bad)" }}>
            {subjectCheck.ok
              ? "✓ No common spam signs in this subject."
              : subjectCheck.issues.map((issue, i) => <div key={i}>• {issue.msg}</div>)}
          </div>
        )}
        <div className="row" style={{ marginTop: 6 }}>
          <button className="btn ghost" onClick={genSubjects} disabled={genBusy || !html}>
            {genBusy ? "Writing…" : "✨ Generate spam-safe subjects"}
          </button>
        </div>
        {subjectOpts.length > 0 && (
          <div className="card" style={{ background: "var(--surface-2)", marginTop: 8 }}>
            <div className="muted" style={{ fontSize: 12, marginBottom: 6 }}>Each one is checked for common spam signs. Click to use{abOn ? " — or send one to the A/B challenger" : ""}:</div>
            {subjectOpts.map((s, i) => (
              <div key={i} className="row" style={{ justifyContent: "space-between", gap: 8, padding: "4px 0" }}>
                <span style={{ fontSize: 13 }}>{s}</span>
                <div className="row" style={{ gap: 6 }}>
                  <button className="btn ghost" onClick={() => setSubject(s)}>Use</button>
                  {abOn && <button className="btn ghost" onClick={() => setSubjectB(s)}>→ B</button>}
                </div>
              </div>
            ))}
          </div>
        )}
        <label>Preheader <span style={{ color: "var(--muted)" }}>— the preview line shown in the inbox (optional)</span></label>
        <input value={preheader} onChange={(e) => setPreheader(e.target.value)} maxLength={300}
          placeholder="Thank you for a great year — a little note from our team" />
        <label style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--ink)", marginTop: 10 }}>
          <input type="checkbox" checked={abOn} onChange={(e) => setAbOn(e.target.checked)} style={{ width: 16 }} />
          🧪 A/B test the subject
        </label>
        {abOn && (
          <div className="card" style={{ background: "var(--surface-2)", marginTop: 8 }}>
            <label style={{ marginTop: 0 }}>Subject B (the challenger)</label>
            <input value={subjectB} onChange={(e) => setSubjectB(e.target.value)} placeholder="A different subject line to test" />
            <label>Test slice (%) — split between A &amp; B, winner goes to the rest</label>
            <input type="number" min="5" max="50" value={abPercent} onChange={(e) => setAbPercent(e.target.value)} style={{ width: 120 }} />
            <div className="muted" style={{ fontSize: 12.5, marginTop: 6 }}>Needs tracking on. Winner (more opens after the window) auto-sends to everyone else.</div>
          </div>
        )}
        <label>HTML letter <span style={{ color: "var(--muted)" }}>— {"{name}"} = recipient, {"{unsubscribe}"} = unsub link</span></label>
        <textarea value={html} onChange={(e) => setHtml(e.target.value)} />
        <div className="row" style={{ marginTop: 10, flexWrap: "wrap" }}>
          <button className="btn ghost" onClick={() => setPreview(!preview)}>{preview ? "Hide HTML preview" : "Preview HTML"}</button>
          <button className="btn ghost" onClick={runPolish} disabled={polishBusy || !html}>
            {polishBusy ? "Checking…" : "🩺 Polish & spam-check"}
          </button>
          {mode === "rotate" && (
            <button className="btn ghost" onClick={runPreview} disabled={sampling || recipients.length === 0 || !subject}>
              {sampling ? "Generating…" : `Preview AI samples (${Math.min(recipients.length, 10)})`}
            </button>
          )}
        </div>
        {polish && (
          <div className="card" style={{ marginTop: 12, background: "var(--surface-2)" }}>
            <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
              <strong style={{ fontSize: 14 }}>Deliverability check</strong>
              <span className={`pill ${polish.score <= 2 ? "ok" : polish.score <= 5 ? "warn" : "bad"}`}>spam risk {polish.score}/10</span>
            </div>
            {(polish.issues || []).map((is, i) => (
              <div key={i} className="muted" style={{ fontSize: 12.5, marginTop: 4 }}>
                {is.sev === "ok" ? "✅" : is.sev === "bad" ? "⛔" : "⚠️"} {is.msg}
              </div>
            ))}
            {polish.spam_words?.length > 0 && (
              <div style={{ fontSize: 12.5, marginTop: 8 }}>🚩 Flagged words: <strong>{polish.spam_words.join(", ")}</strong></div>
            )}
            {polish.tips?.length > 0 && (
              <ul style={{ margin: "8px 0 0", paddingLeft: 18, fontSize: 13 }}>
                {polish.tips.map((t, i) => <li key={i} style={{ marginBottom: 3 }}>{t}</li>)}
              </ul>
            )}
            {polish.better_subject && (
              <div className="row" style={{ marginTop: 10, gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <span className="muted" style={{ fontSize: 12.5 }}>Suggested subject: <strong style={{ color: "var(--ink)" }}>{polish.better_subject}</strong></span>
                <button className="btn ghost" onClick={() => setSubject(polish.better_subject)}>Use it</button>
              </div>
            )}
            {polish.detail && <div className="muted" style={{ fontSize: 12, marginTop: 8 }}>{polish.detail}</div>}
          </div>
        )}
        {preview && (
          <div className="card" style={{ marginTop: 12, background: "#fff", color: "#111" }} dangerouslySetInnerHTML={{ __html: html }} />
        )}
        {samples && (
          <div style={{ marginTop: 14 }}>
            {samples.note && <div style={{ color: "var(--muted)", fontSize: 13, marginBottom: 8 }}>{samples.note}</div>}
            {samples.items.map((s, i) => (
              <div key={i} className="card" style={{ marginBottom: 10 }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <strong style={{ fontSize: 13 }}>{s.name || s.email}</strong>
                  <span className={`pill ${s.ai ? "ok" : ""}`}>{s.ai ? "AI written" : "Stable fallback"}</span>
                </div>
                <div style={{ color: "var(--muted)", fontSize: 12, margin: "6px 0" }}>Subject: {s.subject}</div>
                <div className="card" style={{ background: "#fff", color: "#111", padding: 14 }} dangerouslySetInnerHTML={{ __html: s.html }} />
              </div>
            ))}
          </div>
        )}

        {/* Recipients + upload */}
        <label>Recipients — paste below, or upload a file</label>
        <div className="row" style={{ marginBottom: 8 }}>
          <label className="btn ghost" style={{ cursor: "pointer", margin: 0 }}>
            Upload CSV / TXT
            <input type="file" accept=".csv,.txt" onChange={onFile} style={{ display: "none" }} />
          </label>
          {list && <button className="btn ghost" onClick={() => setList("")}>Clear</button>}
        </div>
        <textarea value={list} onChange={(e) => setList(e.target.value)} placeholder={"thabo@gmail.com, Thabo\nlerato@outlook.com, Lerato"} />
        <div style={{ color: "var(--muted)", fontSize: 13, marginTop: 6 }}>
          {recipients.length} valid recipients detected
          {mode === "rotate" && recipients.length > 0 && (<> · rough est. AI cost, free with AI Horde <strong style={{ color: "var(--beast)" }}>${estTotal.toFixed(2)}</strong></>)}
        </div>

        {/* Attachment (optional) */}
        <label style={{ marginTop: 16 }}>Attachment <span style={{ color: "var(--muted)" }}>— optional, max 50MB (note: your SMTP provider may reject big files — SES ~25–30MB, Gmail 25MB; host + link for large files).</span></label>
        <div className="row" style={{ marginBottom: 4 }}>
          <label className="btn ghost" style={{ cursor: "pointer", margin: 0 }}>
            {attachFile ? "Change file" : "Attach a file"}
            <input type="file" onChange={(e) => setAttachFile(e.target.files?.[0] || null)} style={{ display: "none" }} />
          </label>
          {attachFile && (
            <>
              <span className="muted" style={{ fontSize: 12.5 }}>
                📎 {attachFile.name} ({(attachFile.size / 1024).toFixed(0)} KB)
              </span>
              <button className="btn ghost" onClick={() => setAttachFile(null)}>Remove</button>
            </>
          )}
        </div>
        {attachFile && attachFile.size > 50 * 1024 * 1024 && (
          <div className="err">That file is over 50MB — host it and link instead.</div>
        )}

        {/* Test send */}
        <label style={{ marginTop: 16 }}>Send a test to yourself first</label>
        <div className="row">
          <input value={testEmail} onChange={(e) => setTestEmail(e.target.value)} placeholder="you@yourdomain.com" style={{ flex: 1 }} />
          <button className="btn ghost" onClick={sendTest} disabled={!testEmail.includes("@")}>Send test</button>
          {testMsg && <span className={`pill ${testMsg.ok ? "ok" : "bad"}`}>{testMsg.ok ? "Sent ✓" : "Failed"}</span>}
        </div>
        {testMsg && !testMsg.ok && <div className="err">{testMsg.detail}</div>}

        {/* Schedule + dry run */}
        <div className="row" style={{ marginTop: 16, gap: 24, flexWrap: "wrap" }}>
          <div>
            <label style={{ marginTop: 0 }}>Schedule (optional — leave blank to send now)</label>
            <input type="datetime-local" value={scheduleAt} onChange={(e) => setScheduleAt(e.target.value)} />
          </div>
          <label style={{ margin: "26px 0 0", display: "flex", alignItems: "center", gap: 8, color: "var(--ink)" }}>
            <input type="checkbox" checked={track} onChange={(e) => setTrack(e.target.checked)} style={{ width: 16 }} />
            📈 Track opens &amp; clicks
          </label>
          <label style={{ margin: "26px 0 0", display: "flex", alignItems: "center", gap: 8, color: "var(--ink)" }}>
            <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} style={{ width: 16 }} />
            Dry run (sends nothing, free)
          </label>
        </div>

        {err && <div className="err">{err}</div>}

        <button className="btn" style={{ marginTop: 18 }} onClick={launch} disabled={busy || !subject || recipients.length === 0}>
          {busy ? "Launching…" : scheduleAt ? "Schedule" : dryRun ? "Run dry test" : mode === "rotate" ? "Send with AI" : "Send for real"}
        </button>
      </div>
    </div>
  );
}
