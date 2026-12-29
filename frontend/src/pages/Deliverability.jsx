import { useState } from "react";
import { api } from "../api";

function Light({ state }) {
  const map = { true: ["ok", "Pass ✓"], false: ["bad", "Fail ✕"], null: ["warn", "Check"] };
  const [cls, txt] = map[String(state)];
  return <span className={`pill ${cls}`}>{txt}</span>;
}

export default function Deliverability() {
  const [domain, setDomain] = useState("");
  const [selector, setSelector] = useState("");
  const [dns, setDns] = useState(null);
  const [subject, setSubject] = useState("");
  const [html, setHtml] = useState("");
  const [spam, setSpam] = useState(null);
  const [list, setList] = useState("");
  const [lh, setLh] = useState(null);
  const [busy, setBusy] = useState("");

  const runDns = async () => { setBusy("dns"); try { setDns(await api.dnsCheck({ domain, dkim_selector: selector })); } catch (e) { setDns({ error: e.message }); } finally { setBusy(""); } };
  const runSpam = async () => { setBusy("spam"); try { setSpam(await api.spamCheck({ subject, html_body: html })); } finally { setBusy(""); } };
  const runList = async () => {
    setBusy("list");
    const emails = list.split(/\r?\n/).map((l) => l.split(",")[0].trim()).filter((x) => x.includes("@"));
    try { setLh(await api.listCheck({ emails })); } finally { setBusy(""); }
  };

  const scoreColor = spam && (spam.score <= 2 ? "ok" : spam.score <= 5 ? "warn" : "bad");

  return (
    <div className="grid" style={{ gap: 20 }}>
      {/* DNS auth */}
      <div className="card">
        <div className="section-head"><h3>🔐 Domain authentication</h3></div>
        <p className="muted" style={{ marginTop: 0, fontSize: 13.5 }}>Live DNS check of SPF, DKIM and DMARC on your sending domain.</p>
        <div className="row">
          <input value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="plutomail.site" style={{ flex: 2 }} />
          <input value={selector} onChange={(e) => setSelector(e.target.value)} placeholder="DKIM selector (optional)" style={{ flex: 1 }} />
          <button className="btn" onClick={runDns} disabled={busy === "dns" || !domain}>{busy === "dns" ? "Checking…" : "Check DNS"}</button>
        </div>
        {dns && !dns.error && (
          <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(200px,1fr))", marginTop: 16 }}>
            {["spf", "dmarc", "dkim"].map((k) => (
              <div key={k} className="card" style={{ background: "var(--surface-2)" }}>
                <div className="row" style={{ justifyContent: "space-between" }}><strong>{k.toUpperCase()}</strong><Light state={dns[k].ok} /></div>
                <div className="muted" style={{ fontSize: 12.5, marginTop: 8 }}>{dns[k].note}</div>
              </div>
            ))}
          </div>
        )}
        {dns && dns.error && <div className="err">{dns.error}</div>}
      </div>

      {/* Spam score */}
      <div className="card">
        <div className="section-head"><h3>🧪 Spam-score your letter</h3></div>
        <input value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="Subject line" />
        <textarea value={html} onChange={(e) => setHtml(e.target.value)} placeholder="Paste your HTML letter" style={{ marginTop: 10 }} />
        <button className="btn" style={{ marginTop: 12 }} onClick={runSpam} disabled={busy === "spam" || !html}>{busy === "spam" ? "Scoring…" : "Score it"}</button>
        {spam && (
          <div style={{ marginTop: 16 }}>
            <div className="row"><strong>Score</strong><span className={`pill ${scoreColor}`}>{spam.score} / 10</span><span className="muted" style={{ fontSize: 12 }}>(lower is better)</span></div>
            <div style={{ marginTop: 10 }}>
              {spam.issues.map((it, i) => (
                <div key={i} className="row" style={{ marginBottom: 6 }}>
                  <span className={`pill ${it.sev === "ok" ? "ok" : it.sev === "bad" ? "bad" : "warn"}`}>{it.sev === "ok" ? "✓" : it.sev === "bad" ? "!" : "•"}</span>
                  <span style={{ fontSize: 13.5 }}>{it.msg}</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* List health */}
      <div className="card">
        <div className="section-head"><h3>📋 List health</h3></div>
        <textarea value={list} onChange={(e) => setList(e.target.value)} placeholder={"Paste your recipient list (one per line)"} />
        <button className="btn" style={{ marginTop: 12 }} onClick={runList} disabled={busy === "list" || !list.trim()}>{busy === "list" ? "Scanning…" : "Scan list"}</button>
        {lh && (
          <div className="grid stats" style={{ marginTop: 16 }}>
            {[["Clean total", lh.total, "ok"], ["Duplicates", lh.duplicates], ["Role addresses", lh.role], ["Typos", lh.typos], ["Disposable", lh.disposable], ["Already suppressed", lh.suppressed]].map(([label, v, tone]) => (
              <div key={label} className="card" style={{ background: "var(--surface-2)" }}>
                <div className="label">{label}</div>
                <div className="value" style={{ fontSize: 26, color: v > 0 && tone !== "ok" ? "var(--warn)" : "var(--ink)" }}>{v}</div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
