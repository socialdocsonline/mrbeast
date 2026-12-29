import { useEffect, useRef } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import ThemeSwitcher from "../components/ThemeSwitcher";

gsap.registerPlugin(ScrollTrigger);

// Cinematic, scroll-driven landing shown before login. The heavy motion lives ONLY
// here — the working dashboard stays light. The hero is a canvas "sequence" scrubbed
// by scroll (frames generated procedurally, so zero asset weight and smooth perf).
export default function Landing({ theme, setTheme, onEnter }) {
  const root = useRef(null);
  const canvasRef = useRef(null);
  const progress = useRef(0);

  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const canvas = canvasRef.current;
    const ctx = canvas.getContext("2d");
    let w, h, dpr;

    const colors = () => {
      const s = getComputedStyle(document.documentElement);
      return {
        c1: s.getPropertyValue("--beast").trim() || "#00e5a8",
        c2: s.getPropertyValue("--beast-2").trim() || "#7c5cff",
        ink: s.getPropertyValue("--ink").trim() || "#eaf0ff",
      };
    };

    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = canvas.clientWidth; h = canvas.clientHeight;
      canvas.width = w * dpr; canvas.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    // Render one "frame" of the sequence for scroll progress p (0..1).
    const draw = () => {
      const p = progress.current;
      const { c1, c2 } = colors();
      const cx = w / 2, cy = h / 2;
      ctx.clearRect(0, 0, w, h);

      // Expanding core
      const coreR = 40 + p * 120 + Math.sin(p * Math.PI) * 30;
      const grad = ctx.createRadialGradient(cx, cy, 0, cx, cy, coreR * 2.4);
      grad.addColorStop(0, c1);
      grad.addColorStop(0.5, c2);
      grad.addColorStop(1, "transparent");
      ctx.globalAlpha = 0.18 + 0.12 * Math.sin(p * Math.PI);
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(cx, cy, coreR * 2.4, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = 1;

      // Rotating orbital rings
      const rings = 3;
      for (let r = 0; r < rings; r++) {
        const rot = p * Math.PI * (1.5 + r * 0.6) + r;
        const rad = coreR + 50 + r * 46;
        ctx.strokeStyle = r % 2 ? c2 : c1;
        ctx.globalAlpha = 0.35;
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.ellipse(cx, cy, rad, rad * 0.42, rot, 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.globalAlpha = 1;

      // Orbiting particles — they fan out as you scroll (the "sequence" motion)
      const count = 120;
      for (let i = 0; i < count; i++) {
        const base = (i / count) * Math.PI * 2;
        const ang = base + p * Math.PI * 2;
        const spread = coreR + 60 + ((i * 53) % 220) * (0.4 + p * 0.9);
        const x = cx + Math.cos(ang) * spread;
        const y = cy + Math.sin(ang) * spread * 0.5;
        ctx.fillStyle = i % 2 ? c1 : c2;
        ctx.globalAlpha = 0.5 + 0.4 * Math.sin(base * 3 + p * 6);
        ctx.beginPath();
        ctx.arc(x, y, 1.6 + 1.4 * p, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    };

    resize();
    draw();
    window.addEventListener("resize", () => { resize(); draw(); });

    const ctxGsap = gsap.context(() => {
      if (reduce) {
        progress.current = 0.5; draw();
        gsap.set([".feat", ".reveal"], { opacity: 1, y: 0 });
        return;
      }

      // Scrub the canvas sequence across the tall hero section
      ScrollTrigger.create({
        trigger: ".hero-wrap",
        start: "top top",
        end: "bottom bottom",
        scrub: 0.5,
        onUpdate: (self) => { progress.current = self.progress; draw(); },
      });

      // Hero copy drifts + fades as you scroll in
      gsap.to(".hero-copy", {
        yPercent: -30, opacity: 0, ease: "none",
        scrollTrigger: { trigger: ".hero-wrap", start: "top top", end: "40% top", scrub: true },
      });
      gsap.from(".hero-copy h1", { y: 40, opacity: 0, duration: 1, ease: "power3.out" });
      gsap.from(".hero-copy p", { y: 24, opacity: 0, duration: 1, delay: 0.2, ease: "power3.out" });

      // Section reveals
      gsap.utils.toArray(".reveal").forEach((el) => {
        gsap.to(el, {
          opacity: 1, y: 0, duration: 0.9, ease: "power2.out",
          scrollTrigger: { trigger: el, start: "top 80%" },
        });
      });

      // Feature cards stagger in
      gsap.to(".feat", {
        opacity: 1, y: 0, duration: 0.7, stagger: 0.12, ease: "power2.out",
        scrollTrigger: { trigger: ".feat-grid", start: "top 78%" },
      });
    }, root);

    return () => { ctxGsap.revert(); ScrollTrigger.getAll().forEach((t) => t.kill()); };
  }, []);

  return (
    <div className="landing" ref={root}>
      <nav className="landing-nav">
        <div className="logo" style={{ padding: 0 }}>
          <div className="logo-mark">M</div>
          <div className="logo-name">Mr Beast<small>by Pluto</small></div>
        </div>
        <div className="row" style={{ gap: 18 }}>
          <ThemeSwitcher theme={theme} setTheme={setTheme} compact />
          <button className="btn" onClick={onEnter}>Sign in</button>
        </div>
      </nav>

      <section className="hero-wrap" style={{ height: "300vh", position: "relative" }}>
        <div className="scene">
          <canvas ref={canvasRef} />
          <div className="hero-copy">
            <h1>Email, unleashed.</h1>
            <p>One letter becomes a thousand personal emails — each written for the person reading it, sent from your own engine. No limits but your own.</p>
          </div>
          <div className="scroll-hint">scroll</div>
        </div>
      </section>

      <section className="panel-section">
        <div className="panel-inner reveal">
          <h2>One letter. A thousand personal emails.</h2>
          <p className="lead">Write once. The AI restyles and rewrites it for every customer — matching subject and all — while prices, dates and links stay locked. Nobody gets the same email, everybody gets the same facts.</p>
        </div>
      </section>

      <section className="panel-section">
        <div className="panel-inner">
          <h2 className="reveal">Built like a beast.</h2>
          <div className="feat-grid">
            <div className="feat"><div className="ic">⚡</div><h3>Throttled &amp; paced</h3><p>Per-provider pacing keeps Gmail, Outlook, Comcast and every domain happy — no bursts, no blocks.</p></div>
            <div className="feat"><div className="ic">🛡️</div><h3>Crash-safe</h3><p>Every send is recorded first, so a reboot never double-sends a single person.</p></div>
            <div className="feat"><div className="ic">🎛️</div><h3>Yours to command</h3><p>Any SMTP provider, your VPS, your rules. Configure and control it all from the dashboard.</p></div>
            <div className="feat"><div className="ic">🚀</div><h3>Dry-run first</h3><p>Prove a whole campaign sends nothing before a single real email ever leaves.</p></div>
          </div>
        </div>
      </section>

      <section className="panel-section cta-final">
        <div className="panel-inner reveal">
          <h2>Ready to let him loose?</h2>
          <p className="lead" style={{ margin: "0 auto" }}>Sign in and run your first campaign.</p>
          <button className="btn" onClick={onEnter}>Enter the dashboard</button>
        </div>
      </section>
    </div>
  );
}
