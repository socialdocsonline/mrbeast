import Icon from "./Icons";
import ThemeSwitcher from "./ThemeSwitcher";

const GROUPS = [
  { label: "Main", items: [["dashboard", "Dashboard"], ["compose", "Compose"], ["campaigns", "Campaigns"]] },
  { label: "Audience", items: [["suppressions", "Suppressions"]] },
  { label: "Library", items: [["templates", "Templates"]] },
  { label: "Insights", items: [["reports", "Reports"], ["deliverability", "Deliverability"]] },
  { label: "Automate", items: [["automations", "Automations"]] },
  { label: "System", items: [["smtp", "SMTP"], ["settings", "Settings"]] },
];

const ADMIN_GROUP = { label: "Admin", items: [["admin", "Admin panel"]] };

export default function Sidebar({ view, setView, onLogout, theme, setTheme, isAdmin }) {
  const groups = isAdmin ? [...GROUPS, ADMIN_GROUP] : GROUPS;
  return (
    <aside className="side">
      <div className="logo">
        <div className="logo-mark">M</div>
        <div className="logo-name">Mr Beast<small>by Pluto</small></div>
      </div>

      <div className="nav-scroll">
        <nav className="nav">
          {groups.map((g) => (
            <div className="nav-group" key={g.label}>
              <div className="nav-group-label">{g.label}</div>
              {g.items.map(([key, label]) => (
                <button key={key} className={view === key ? "active" : ""} onClick={() => setView(key)}>
                  <Icon name={key} /> {label}
                </button>
              ))}
            </div>
          ))}
        </nav>
      </div>

      <div className="side-foot">
        <ThemeSwitcher theme={theme} setTheme={setTheme} />
        <nav className="nav" style={{ marginTop: 14 }}>
          <button onClick={onLogout}><Icon name="logout" /> Sign out</button>
        </nav>
      </div>
    </aside>
  );
}
