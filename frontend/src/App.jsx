import { useState, useEffect } from "react";
import { AnimatePresence, motion } from "framer-motion";
import Sidebar from "./components/Sidebar";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Compose from "./pages/Compose";
import Campaigns from "./pages/Campaigns";
import Suppressions from "./pages/Suppressions";
import Templates from "./pages/Templates";
import Reports from "./pages/Reports";
import Deliverability from "./pages/Deliverability";
import Automations from "./pages/Automations";
import Smtp from "./pages/Smtp";
import Settings from "./pages/Settings";
import Admin from "./pages/Admin";
import { loggedIn, clearToken, api } from "./api";
import { getTheme, applyTheme } from "./theme";

const META = {
  dashboard: { title: "📊 Dashboard", sub: "Your mailer at a glance" },
  compose: { title: "✍️ Compose", sub: "Write once, choose how it goes out" },
  campaigns: { title: "🚀 Campaigns", sub: "Every send and where it stands" },
  suppressions: { title: "🚫 Suppressions", sub: "Your permanent do-not-send list" },
  templates: { title: "🗂️ Templates", sub: "Saved letters, ready to reuse" },
  reports: { title: "📈 Reports", sub: "How your campaigns performed" },
  deliverability: { title: "🛰️ Deliverability", sub: "Stay off blocklists, land in the inbox" },
  automations: { title: "⚡ Automations", sub: "Set it once, let it run" },
  smtp: { title: "📬 SMTP", sub: "Your sending connection — fill in, save, test" },
  settings: { title: "⚙️ Settings", sub: "AI, compliance, tracking and guardrails" },
  admin: { title: "👑 Admin", sub: "Users, access and platform overview" },
};

const PAGES = {
  dashboard: Dashboard, compose: Compose, campaigns: Campaigns, suppressions: Suppressions,
  templates: Templates, reports: Reports, deliverability: Deliverability, automations: Automations,
  smtp: Smtp, settings: Settings, admin: Admin,
};

export default function App() {
  const [authed, setAuthed] = useState(loggedIn());
  const [view, setView] = useState("dashboard");
  const [showLogin, setShowLogin] = useState(false);
  const [theme, setTheme] = useState(getTheme());
  const [draft, setDraft] = useState(null);  // AI command bar -> Compose prefill
  const [me, setMe] = useState(null);

  useEffect(() => { applyTheme(theme); }, [theme]);
  useEffect(() => {
    if (!authed) { setMe(null); return; }
    api.me().then(setMe).catch(() => {});
  }, [authed]);

  if (!authed) {
    return showLogin
      ? <Login onIn={() => setAuthed(true)} />
      : <Landing theme={theme} setTheme={setTheme} onEnter={() => setShowLogin(true)} />;
  }

  const isAdmin = !!(me && me.is_admin);
  // Never let a non-admin land on the admin page (e.g. after a role change).
  const safeView = view === "admin" && !isAdmin ? "dashboard" : view;
  const Page = PAGES[safeView] || Dashboard;
  const meta = META[safeView] || META.dashboard;

  return (
    <div className="app">
      <Sidebar
        view={safeView} setView={setView} theme={theme} setTheme={setTheme} isAdmin={isAdmin}
        onLogout={() => { clearToken(); setAuthed(false); setShowLogin(false); setView("dashboard"); }}
      />
      <div className="shell-main">
        <header className="topbar">
          <div>
            <h2>{meta.title}</h2>
            <div className="sub">{meta.sub}</div>
          </div>
          {safeView !== "compose" && (
            <button className="btn" onClick={() => setView("compose")}>+ New campaign</button>
          )}
        </header>
        <AnimatePresence mode="wait">
          <motion.div
            key={safeView} className="content"
            initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
            transition={{ duration: 0.22 }}
          >
            <Page go={setView} draft={draft} setDraft={setDraft} me={me} />
          </motion.div>
        </AnimatePresence>
      </div>
    </div>
  );
}
