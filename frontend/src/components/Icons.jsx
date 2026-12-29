// Minimal line icons (stroke = currentColor) for a clean, professional nav.
const P = { fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round", strokeLinejoin: "round" };

const PATHS = {
  dashboard: <><rect x="3" y="3" width="7" height="9" rx="1.5" {...P} /><rect x="14" y="3" width="7" height="5" rx="1.5" {...P} /><rect x="14" y="12" width="7" height="9" rx="1.5" {...P} /><rect x="3" y="16" width="7" height="5" rx="1.5" {...P} /></>,
  compose: <><path d="M12 20h9" {...P} /><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" {...P} /></>,
  campaigns: <><path d="M22 2 11 13" {...P} /><path d="M22 2 15 22l-4-9-9-4Z" {...P} /></>,
  suppressions: <><circle cx="12" cy="12" r="9" {...P} /><path d="M5.6 5.6 18.4 18.4" {...P} /></>,
  templates: <><rect x="3" y="3" width="18" height="18" rx="2" {...P} /><path d="M3 9h18M9 21V9" {...P} /></>,
  reports: <><path d="M3 3v18h18" {...P} /><path d="M7 14l3-4 3 3 4-6" {...P} /></>,
  deliverability: <><path d="M12 3l7 3v5c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6Z" {...P} /><path d="M9 12l2 2 4-4" {...P} /></>,
  automations: <><path d="M13 2 4 14h7l-1 8 9-12h-7Z" {...P} /></>,
  smtp: <><rect x="2" y="4" width="20" height="16" rx="2" {...P} /><path d="m2 7 10 7 10-7" {...P} /></>,
  settings: <><circle cx="12" cy="12" r="3" {...P} /><path d="M19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.6 1.6 0 0 0-2.7 1.1V21a2 2 0 1 1-4 0v-.1A1.6 1.6 0 0 0 6.6 19l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1A1.6 1.6 0 0 0 4 13.6H4a2 2 0 1 1 0-4h.1A1.6 1.6 0 0 0 5 6.6l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1A1.6 1.6 0 0 0 10 4.6V4a2 2 0 1 1 4 0v.1a1.6 1.6 0 0 0 2.7 1.1l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.6 1.6 0 0 0 .9 1.4h.1a2 2 0 1 1 0 4H21a1.6 1.6 0 0 0-1.6 1Z" {...P} /></>,
  logout: <><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" {...P} /><path d="M16 17l5-5-5-5M21 12H9" {...P} /></>,
  admin: <><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" {...P} /><circle cx="9" cy="7" r="4" {...P} /><path d="m19 8 1.5 1.5L23 7" {...P} /></>,
};

export default function Icon({ name }) {
  return <svg viewBox="0 0 24 24" aria-hidden="true">{PATHS[name] || null}</svg>;
}
