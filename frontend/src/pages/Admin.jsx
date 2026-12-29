import { useEffect, useState } from "react";
import Icon from "../components/Icons";
import CountUp from "../components/CountUp";
import { Stagger, Item } from "../components/Reveal";
import { api } from "../api";

// Admin panel — only the owner reaches this. Create users (username + password),
// enable/disable them, reset passwords, and see the whole platform at a glance.
// Every user created here gets their own fully isolated dashboard.
export default function Admin() {
  const [over, setOver] = useState(null);
  const [users, setUsers] = useState([]);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("user");
  const [busy, setBusy] = useState(false);

  const load = () => {
    api.adminOverview().then(setOver).catch((e) => setErr(e.message));
    api.adminUsers().then(setUsers).catch((e) => setErr(e.message));
  };
  useEffect(() => { load(); }, []);

  const flash = (m) => { setMsg(m); setTimeout(() => setMsg(""), 3500); };

  const createUser = async () => {
    setErr(""); setBusy(true);
    try {
      await api.adminCreateUser({ username, password, email: email || null, role });
      setUsername(""); setPassword(""); setEmail(""); setRole("user");
      flash("User created — they can sign in now with that username and password.");
      load();
    } catch (e) { setErr(e.message); }
    finally { setBusy(false); }
  };

  const toggleActive = async (u) => {
    setErr("");
    try { await api.adminUpdateUser(u.id, { active: !u.active }); load(); }
    catch (e) { setErr(e.message); }
  };

  const changeRole = async (u) => {
    setErr("");
    try { await api.adminUpdateUser(u.id, { role: u.role === "admin" ? "user" : "admin" }); load(); }
    catch (e) { setErr(e.message); }
  };

  const resetPw = async (u) => {
    const np = window.prompt(`New password for ${u.username || u.email}:`);
    if (!np) return;
    setErr("");
    try { await api.adminResetPw(u.id, np); flash(`Password updated for ${u.username || u.email}.`); }
    catch (e) { setErr(e.message); }
  };

  const removeUser = async (u) => {
    if (!window.confirm(`Delete ${u.username || u.email}? This removes their campaigns, templates and lists. This cannot be undone.`)) return;
    setErr("");
    try { await api.adminDeleteUser(u.id); flash("User deleted."); load(); }
    catch (e) { setErr(e.message); }
  };

  const stats = over ? [
    { label: "Users", value: over.users, icon: "admin" },
    { label: "Active now", value: over.active_users, icon: "deliverability" },
    { label: "Campaigns", value: over.campaigns, icon: "campaigns" },
    { label: "Emails sent", value: over.emails_sent, icon: "smtp" },
    { label: "Opens", value: over.opens, icon: "reports" },
    { label: "Clicks", value: over.clicks, icon: "automations" },
  ] : [];

  return (
    <div className="grid" style={{ gap: 20 }}>
      {msg && <div className="card" style={{ borderColor: "var(--good, #2ecc71)", color: "var(--good, #2ecc71)" }}>{msg}</div>}
      {err && <div className="err">{err}</div>}

      <Stagger className="grid stats">
        {stats.map((s) => (
          <Item key={s.label} className="card stat">
            <div className="ic"><Icon name={s.icon} /></div>
            <div className="label">{s.label}</div>
            <div className="value"><CountUp value={s.value} /></div>
          </Item>
        ))}
      </Stagger>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>➕ Add a user</h3>
        <div className="muted" style={{ fontSize: 13, marginBottom: 14 }}>
          You set their username and password. They get their own dashboard with every feature —
          their own SMTP, AI key, campaigns and lists. Nobody sees anyone else's work.
        </div>
        <div className="grid" style={{ gridTemplateColumns: "1fr 1fr", gap: 12 }}>
          <div>
            <label>Username</label>
            <input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="e.g. sarah" />
          </div>
          <div>
            <label>Password</label>
            <input type="text" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="at least 6 characters" />
          </div>
          <div>
            <label>Email (optional)</label>
            <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="sarah@company.com" />
          </div>
          <div>
            <label>Role</label>
            <select value={role} onChange={(e) => setRole(e.target.value)}>
              <option value="user">User</option>
              <option value="admin">Admin</option>
            </select>
          </div>
        </div>
        <button className="btn" style={{ marginTop: 16 }} onClick={createUser}
          disabled={busy || username.trim().length < 2 || password.length < 6}>
          {busy ? "Creating…" : "Create user"}
        </button>
      </div>

      <div>
        <h3 style={{ margin: "4px 2px 12px" }}>👥 Users</h3>
        {users.length === 0 && <div className="card" style={{ color: "var(--muted)" }}>No users yet.</div>}
        {users.map((u) => (
          <div key={u.id} className="card" style={{ marginBottom: 8 }}>
            <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
              <div>
                <strong>{u.username || "—"}</strong>
                {u.email && <span className="muted" style={{ marginLeft: 8, fontSize: 12.5 }}>{u.email}</span>}
                <span className="pill" style={{ marginLeft: 10 }}>{u.role}</span>
                <span className="pill" style={{ marginLeft: 6, opacity: u.active ? 1 : 0.5 }}>
                  {u.active ? "active" : "disabled"}
                </span>
                <div className="muted" style={{ fontSize: 12, marginTop: 4 }}>
                  {u.campaigns} campaigns · {u.sent} sent
                </div>
              </div>
              <div className="row" style={{ gap: 6 }}>
                <button className="btn ghost" onClick={() => toggleActive(u)}>{u.active ? "Disable" : "Enable"}</button>
                <button className="btn ghost" onClick={() => changeRole(u)}>{u.role === "admin" ? "Make user" : "Make admin"}</button>
                <button className="btn ghost" onClick={() => resetPw(u)}>Reset password</button>
                <button className="btn ghost" style={{ color: "var(--bad, #ff6b6b)" }} onClick={() => removeUser(u)}>Delete</button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
