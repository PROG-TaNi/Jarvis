// Jarvis's sphere, as on the laptop: a glowing core with rings that revolve around it. It listens in cyan, thinks in violet,
// speaks in its own colour, and beats with the sound.
const STATES = { idle: null, listening: "#39D0FF", thinking: "#9D7BFF", speaking: null, asking: "#FFB938", offline: "#5d7183" };

export class Sphere {
  constructor(canvas) {
    this.c = canvas; this.g = canvas.getContext("2d");
    this.state = "idle"; this.level = 0; this.shown = 0; this.colour = "#FF961E"; this.t = 0;
    this.resize = () => { const r = devicePixelRatio || 1, b = canvas.getBoundingClientRect(); canvas.width = b.width * r; canvas.height = b.height * r; };
    addEventListener("resize", this.resize); this.resize();
    const frame = (now) => { this.draw(now); this.raf = requestAnimationFrame(frame); };
    this.raf = requestAnimationFrame(frame);
    document.addEventListener("visibilitychange", () => { if (document.hidden) cancelAnimationFrame(this.raf); else this.raf = requestAnimationFrame(frame); });
  }

  draw(now) {
    const { g, c } = this, w = c.width, h = c.height, cx = w / 2, cy = h / 2, R = Math.min(w, h) * 0.24;
    const tint = STATES[this.state] || this.colour, busy = this.state !== "idle" && this.state !== "offline";
    this.shown += (this.level - this.shown) * 0.25;
    this.t = now / 1000;
    g.clearRect(0, 0, w, h);
    const r = R * (1 + this.shown * 0.12 + (busy ? 0.02 * Math.sin(this.t * 3) : 0.012 * Math.sin(this.t * 1.2)));

    const glow = g.createRadialGradient(cx, cy, r * 0.4, cx, cy, r * 2.3);
    glow.addColorStop(0, hexA(tint, 0.35 + this.shown * 0.3)); glow.addColorStop(1, hexA(tint, 0));
    g.fillStyle = glow; g.beginPath(); g.arc(cx, cy, r * 2.3, 0, Math.PI * 2); g.fill();

    for (let i = 0; i < 3; i++) {   // the rings, each on its own slant, turning at its own speed
      const tilt = [0.32, 1.1, 2.2][i] + Math.sin(this.t * 0.2 + i) * 0.15, spin = this.t * [0.6, -0.45, 0.35][i] * (busy ? 2.2 : 1);
      g.save(); g.translate(cx, cy); g.rotate(tilt);
      g.strokeStyle = hexA(i === 1 ? "#39D0FF" : tint, 0.55); g.lineWidth = Math.max(1, R * 0.018);
      g.setLineDash([R * 0.5, R * 0.18, R * 0.08, R * 0.18]); g.lineDashOffset = -spin * R;
      g.beginPath(); g.ellipse(0, 0, r * (1.45 + i * 0.18), r * (0.38 + i * 0.07), 0, 0, Math.PI * 2); g.stroke();
      g.restore();
    }
    g.setLineDash([]);

    const core = g.createRadialGradient(cx - r * 0.35, cy - r * 0.4, r * 0.05, cx, cy, r);
    core.addColorStop(0, "#FFF6E0"); core.addColorStop(0.25, mix(tint, "#ffffff", 0.45)); core.addColorStop(0.75, tint); core.addColorStop(1, mix(tint, "#000000", 0.55));
    g.fillStyle = core; g.beginPath(); g.arc(cx, cy, r, 0, Math.PI * 2); g.fill();

    g.strokeStyle = hexA("#39D0FF", 0.35); g.lineWidth = Math.max(1, R * 0.01);   // the HUD circle and its ticks
    g.beginPath(); g.arc(cx, cy, R * 2.05, 0, Math.PI * 2); g.stroke();
    for (let i = 0; i < 72; i++) {
      const a = (i / 72) * Math.PI * 2 + this.t * 0.05, long = i % 6 === 0;
      g.beginPath(); g.moveTo(cx + Math.cos(a) * R * 2.05, cy + Math.sin(a) * R * 2.05); g.lineTo(cx + Math.cos(a) * R * (long ? 2.18 : 2.11), cy + Math.sin(a) * R * (long ? 2.18 : 2.11)); g.stroke();
    }
  }
}

function rgb(hex) { const n = parseInt(hex.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
function hexA(hex, a) { const [r, g, b] = rgb(hex); return `rgba(${r},${g},${b},${a})`; }
function mix(a, b, t) { const x = rgb(a), y = rgb(b); return `rgb(${x.map((v, i) => Math.round(v + (y[i] - v) * t)).join(",")})`; }
