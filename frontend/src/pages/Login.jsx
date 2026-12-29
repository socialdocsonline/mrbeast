import { useState } from "react";
import { motion } from "framer-motion";
import { api, setToken } from "../api";

export default function Login({ onIn }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [needTotp, setNeedTotp] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState("login"); // login | register

  const submit = async () => {
    setErr(""); setBusy(true);
    try {
      const res =
        mode === "register"
          ? await api.register(email, password)
          : await api.login(email, password, totp || undefined);
      if (res.totp_required) {
        setNeedTotp(true);
      } else if (res.access_token) {
        setToken(res.access_token);
        onIn();
      }
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login">
      <motion.div
        className="card"
        initial={{ opacity: 0, y: 24, scale: 0.98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: 0.5, ease: "easeOut" }}
      >
        <div className="logo" style={{ marginBottom: 22, padding: 0 }}>
          <div className="logo-mark">M</div>
          <div className="logo-name" style={{ fontSize: 17 }}>Mr Beast<small>by Pluto</small></div>
        </div>
        <label>{mode === "register" ? "Email" : "Username or email"}</label>
        <input value={email} onChange={(e) => setEmail(e.target.value)}
          placeholder={mode === "register" ? "you@yourdomain.com" : "username or you@domain.com"} />
        <label>Password</label>
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
        {needTotp && (
          <>
            <label>2FA code</label>
            <input value={totp} onChange={(e) => setTotp(e.target.value)} placeholder="123456" />
          </>
        )}
        {err && <div className="err">{err}</div>}
        <button className="btn" style={{ marginTop: 20, width: "100%" }} onClick={submit} disabled={busy}>
          {busy ? "…" : mode === "register" ? "Create owner account" : "Enter"}
        </button>
        <div style={{ marginTop: 14, textAlign: "center" }}>
          <button className="btn ghost" style={{ fontSize: 12, padding: "6px 12px" }}
            onClick={() => { setMode(mode === "login" ? "register" : "login"); setErr(""); }}>
            {mode === "login" ? "First run? Create your account" : "Back to sign in"}
          </button>
        </div>
      </motion.div>
    </div>
  );
}
