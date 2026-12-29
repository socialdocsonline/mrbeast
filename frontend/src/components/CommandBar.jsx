import { useState } from "react";
import { api } from "../api";

// Type an instruction in plain language; the AI drafts a whole campaign for review.
const EXAMPLES = [
  "Draft a Happy New Year note to all customers, personalized per person",
  "Write a January renewal reminder, Rotate mode",
  "A friendly win-back email for customers we haven't heard from in a while",
];

export default function CommandBar({ setDraft, go }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  const run = async () => {
    if (!text.trim()) return;
    setBusy(true); setMsg("");
    try {
      const res = await api.aiCommand({ instruction: text });
      if (res.ok) { setDraft(res); go("compose"); }
      else setMsg(res.detail || "Couldn't draft that.");
    } catch (e) { setMsg(e.message); }
    finally { setBusy(false); }
  };

  return (
    <div className="card" style={{ background: "var(--accent-soft)", borderColor: "transparent" }}>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
        <div>
          <h3 style={{ margin: 0, color: "var(--accent)" }}>✦ Command the beast</h3>
          <div className="muted" style={{ fontSize: 13, marginTop: 2 }}>Tell it what to send — it drafts the whole campaign.</div>
        </div>
      </div>
      <div className="row">
        <input
          value={text} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && run()}
          placeholder="e.g. Send a cute New Year note to all customers, personalized"
          style={{ flex: 1, background: "var(--surface)" }}
        />
        <button className="btn" onClick={run} disabled={busy || !text.trim()}>{busy ? "Drafting…" : "Draft it"}</button>
      </div>
      {msg && <div className="err">{msg}</div>}
      <div className="row" style={{ gap: 8, marginTop: 12 }}>
        {EXAMPLES.map((ex) => (
          <button key={ex} className="pill" style={{ cursor: "pointer" }} onClick={() => setText(ex)}>{ex}</button>
        ))}
      </div>
    </div>
  );
}
