import { THEMES } from "../theme";

export default function ThemeSwitcher({ theme, setTheme, compact = false }) {
  return (
    <div className="themes" style={compact ? { margin: 0 } : undefined}>
      {!compact && <div className="label">Theme</div>}
      <div className="swatches">
        {THEMES.map((t) => (
          <button
            key={t.key}
            className={`swatch ${theme === t.key ? "active" : ""}`}
            title={t.name}
            aria-label={`${t.name} theme`}
            onClick={() => setTheme(t.key)}
            style={{ background: `linear-gradient(135deg, ${t.c1}, ${t.c2})` }}
          />
        ))}
      </div>
    </div>
  );
}
