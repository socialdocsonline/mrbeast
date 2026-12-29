// Bright, premium themes (plus one dark option). Each key maps to a [data-theme]
// block in styles.css; c1/c2 drive the swatch preview.
export const THEMES = [
  { key: "aurora", name: "Aurora", c1: "#6366f1", c2: "#8b5cf6" },
  { key: "ocean", name: "Ocean", c1: "#2563eb", c2: "#06b6d4" },
  { key: "sunrise", name: "Sunrise", c1: "#fb7a3c", c2: "#ec4899" },
  { key: "mint", name: "Mint", c1: "#10b981", c2: "#06b6d4" },
  { key: "grape", name: "Grape", c1: "#7c3aed", c2: "#db2777" },
  { key: "carbon", name: "Carbon (dark)", c1: "#7c82ff", c2: "#b78bff" },
];

export function getTheme() {
  return localStorage.getItem("beast_theme") || "aurora";
}

export function applyTheme(key) {
  document.documentElement.setAttribute("data-theme", key);
  try { localStorage.setItem("beast_theme", key); } catch (_) {}
}
