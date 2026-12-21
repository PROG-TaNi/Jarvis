// Jarvis's sphere, the same as on the laptop (ui/app/holo.py inside ui/app/qml/Orb.qml): a hologram in real 3D, made of thousands of points of
// light on lines — a shell of glittering chips, a broken cage, an inner shell, ribbons around a bright core, and three rings like a gyroscope's —
// inside the HUD's rings. Each picture, every part is turned around its own axis, seen in perspective, added up into brightness with a glow,
// and coloured. It is drawn by the processor into a small picture about 30 times a second, and only while the app is on the screen.
//
// Its colour is the laptop's (a colour, the mood of the answer, or the time of day). It spins faster while it thinks, shows the voice as bars
// around it, and dims while the phone is offline.

const DEPTH = 3.4, STEPS = 1024, CELLS = 72, HALF = 0.468, BIGGEST = 480, FRAME_MS = 1000 / 30;
const TURNS = {   // part: [axis it turns around, degrees per second, where it starts]
  shell: [[0.18, 1.0, 0.10], 16.0, 0.0],
  cage: [[-0.42, 1.0, 0.25], -11.0, 40.0],
  inner: [[0.9, 0.35, -0.2], 24.0, 10.0],
  ribbon: [[0.25, -0.35, 1.0], 38.0, 0.0],
  ring0: [[0.25, 1.0, 0.0], 34.0, 20.0],
  ring1: [[1.0, 0.22, 0.15], 27.0, 75.0],
  ring2: [[0.7, 0.75, 0.0], -22.0, 130.0],
};
export const GOLD = "#FF961E";
const MOODS = { happy: "#FFCF1F", funny: "#25E07A", caring: "#FF4FA0", sorry: "#3C74FF", angry: "#FF1A1A", warning: "#FF6A00", curious: "#9B5CFF" };
const DAY = [[0.0, "#2456FF"], [4.5, "#2F60FF"], [5.6, "#8A58FF"], [6.4, "#FF4C8E"], [7.2, "#FF8220"], [9.0, "#FF9F1E"], [12.5, "#FFB62A"], [15.5, "#FF9F1E"],
  [17.4, "#FF7A22"], [18.4, "#FF5260"], [19.4, "#D04FD0"], [20.4, "#7C58FF"], [21.6, "#2F60FF"], [24.0, "#2456FF"]];
// how each state of the phone looks, as the laptop's moods do: [how fast it turns, the voice shown, how bright]
const LOOKS = { idle: [1.0, false, 1], listening: [1.7, true, 1], speaking: [1.7, true, 1], asking: [1.7, true, 1], thinking: [3.4, false, 1], offline: [0.3, false, 0.55] };

// --- numbers that look random, but are the same every time ---------------------------------------------------------------------------

function random(seed) {
  let s = seed >>> 0, spare = null;
  const next = () => {
    s = (s + 0x6D2B79F5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), s | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const r = {
    random: next,
    uniform: (a, b) => a + (b - a) * next(),
    integers: (lo, hi) => lo + Math.floor(next() * (hi - lo)),
    normal(mu = 0, sd = 1) {
      if (spare !== null) { const v = spare; spare = null; return mu + sd * v; }
      const u = 1 - next(), v = next(), m = Math.sqrt(-2 * Math.log(u));
      spare = m * Math.sin(2 * Math.PI * v);
      return mu + sd * m * Math.cos(2 * Math.PI * v);
    },
    gamma2: (scale) => -scale * (Math.log(1 - next()) + Math.log(1 - next())),   // a gamma distribution of shape 2
    choice(items, p) {
      if (!p) return items[Math.floor(next() * items.length)];
      let x = next();
      for (let i = 0; i < items.length; i++) { x -= p[i]; if (x < 0) return items[i]; }
      return items[items.length - 1];
    },
    direction: () => [r.normal(), r.normal(), r.normal()],
  };
  return r;
}

// --- space --------------------------------------------------------------------------------------------------------------------------

function turn(axis, degrees) {
  const n = Math.hypot(...axis), [x, y, z] = axis.map((v) => v / n), a = degrees * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), t = 1 - c;
  return [t * x * x + c, t * x * y - s * z, t * x * z + s * y, t * x * y + s * z, t * y * y + c, t * y * z - s * x, t * x * z - s * y, t * y * z + s * x, t * z * z + c];
}
const moved = (m, [x, y, z]) => [m[0] * x + m[1] * y + m[2] * z, m[3] * x + m[4] * y + m[5] * z, m[6] * x + m[7] * y + m[8] * z];
function onSphere(longitude, latitude, radius) {
  const c = Math.cos(latitude);
  return [c * Math.sin(longitude) * radius, Math.sin(latitude) * radius, c * Math.cos(longitude) * radius];
}

class Lines {
  /** Collects lines as points, close enough together to look unbroken at this size. */
  constructor(pixels) { this.pixels = pixels; this.x = []; this.y = []; this.z = []; this.b = []; this.line = []; this.lines = 0; }

  /** `curve` gives the place for a value from 0 to 1. `thick` scatters the points a little around the line. */
  add(curve, length, bright, thick = 0, r = null, fade = true) {
    const n = Math.max(2, Math.floor(length * this.pixels * (1.1 + 60 * thick))), each = bright / (1 + 18 * thick);
    for (let i = 0; i < n; i++) {
      const t = (i + 0.5) / n;
      let [x, y, z] = curve(t);
      if (thick) { x += r.normal(0, thick); y += r.normal(0, thick); z += r.normal(0, thick); }
      this.x.push(x); this.y.push(y); this.z.push(z); this.line.push(this.lines);
      this.b.push(fade ? each * Math.sqrt(Math.sin(Math.PI * t)) : each);
    }
    this.lines++;
  }
}

function shell(pixels, r) {
  const to = new Lines(pixels), heights = [-62, -44, -30, -15, -4, 9, 21, 37, 52, 68], deg = Math.PI / 180;
  for (let i = 0; i < 620; i++) {   // chips of light, crowded along some circles of latitude
    const lat = r.random() < 0.72 ? (r.choice(heights) + r.normal(0, 3.2)) * deg : Math.asin(r.uniform(-0.97, 0.97));
    const lon = r.uniform(0, 2 * Math.PI), radius = 0.70 + r.normal(0, 0.012);
    const size = r.gamma2(0.026), bright = r.choice([0.5, 0.9, 1.6, 2.8], [0.4, 0.33, 0.2, 0.07]);
    if (r.random() < 0.74) to.add((t) => onSphere(lon + t * size / Math.max(0.2, Math.cos(lat)), lat, radius), size, bright, 0, null, false);
    else to.add((t) => onSphere(lon, lat + t * size * 0.8, radius), size * 0.8, bright, 0, null, false);
  }
  for (let i = 0; i < 26; i++) {    // long thin lines around it
    const lat = Math.asin(r.uniform(-0.93, 0.93)), lon = r.uniform(0, 2 * Math.PI), span = r.uniform(0.5, 2.4);
    to.add((t) => onSphere(lon + t * span, lat, 0.70), span * Math.cos(lat) * 0.7, 0.34);
  }
  for (let i = 0; i < 12; i++) {
    const lon = r.uniform(0, 2 * Math.PI), low = r.uniform(-1.2, 0.1), span = r.uniform(0.5, 1.5);
    to.add((t) => onSphere(lon, low + t * span, 0.70), span * 0.7, 0.3);
  }
  for (let i = 0; i < 9; i++) {     // little screens: a few parallel strokes
    const lat = Math.asin(r.uniform(-0.8, 0.8)), lon = r.uniform(0, 2 * Math.PI), wide = r.uniform(0.08, 0.2);
    for (let k = 0, n = r.integers(3, 7); k < n; k++) to.add((t) => onSphere(lon + t * wide, lat + k * 0.035, 0.715), wide * 0.7, 0.8, 0, null, false);
  }
  return to;
}

function cage(pixels, r) {
  const to = new Lines(pixels);
  for (let i = 0; i < 15; i++) {    // broken arcs outside the shell
    const tilt = turn(r.direction(), r.uniform(0, 360)), start = r.uniform(0, 2 * Math.PI), span = r.uniform(0.5, 2.0), radius = r.choice([0.79, 0.82, 0.86]);
    to.add((t) => moved(tilt, onSphere(start + t * span, 0, radius)), span * radius, r.uniform(0.5, 1.1), 0.0035, r);
  }
  for (let i = 0; i < 7; i++) {     // patches of rungs, each along a piece of a circle
    const tilt = turn(r.direction(), r.uniform(0, 360)), start = r.uniform(0, 2 * Math.PI), gap = r.uniform(0.05, 0.085);
    for (let k = 0, n = r.integers(6, 15); k < n; k++) {
      const a = start + k * gap + r.normal(0, 0.008), r0 = r.uniform(0.70, 0.75), r1 = r.uniform(0.80, 0.88);
      to.add((t) => moved(tilt, onSphere(a, 0, r0 + (r1 - r0) * t)), r1 - r0, r.uniform(0.5, 1.5), 0, null, false);
      if (r.random() < 0.5) to.add((t) => moved(tilt, onSphere(a + (t - 0.5) * gap * 0.8, 0, r1)), gap * 0.8, 1.8, 0, null, false);
    }
  }
  for (let i = 0; i < 150; i++) {   // sparks
    const lon = r.uniform(0, 2 * Math.PI), lat = Math.asin(r.uniform(-1, 1)), radius = r.uniform(0.75, 0.90), size = r.uniform(0.008, 0.035);
    to.add((t) => onSphere(lon + t * size, lat, radius), size, r.uniform(0.5, 2.0), 0, null, false);
  }
  return to;
}

function inner(pixels, r) {
  const to = new Lines(pixels);
  for (let i = 0; i < 170; i++) {
    const lat = Math.asin(r.uniform(-0.95, 0.95)), lon = r.uniform(0, 2 * Math.PI), size = r.gamma2(0.03);
    to.add((t) => onSphere(lon + t * size, lat, 0.47), size * 0.6, r.choice([0.4, 0.8, 1.5]), 0, null, false);
  }
  for (let i = 0; i < 9; i++) {
    const tilt = turn(r.direction(), r.uniform(0, 360)), start = r.uniform(0, 2 * Math.PI), span = r.uniform(0.9, 2.8);
    to.add((t) => moved(tilt, onSphere(start + t * span, 0, 0.47)), span * 0.47, 0.8, 0.004, r);
  }
  for (let i = 0; i < 26; i++) {    // streaks from the core outwards
    const d = r.direction(), n = Math.hypot(...d), way = d.map((v) => v / n), r0 = r.uniform(0.14, 0.25), r1 = r.uniform(0.35, 0.66);
    to.add((t) => way.map((v) => v * (r0 + (r1 - r0) * t)), r1 - r0, 0.3);
  }
  return to;
}

function ribbon(pixels, r) {        // broad strokes of light that wind around the core
  const to = new Lines(pixels);
  for (const [start, r0, r1, span, lift, bright] of [[0.0, 0.12, 0.40, 4.4, 0.10, 1.0], [2.3, 0.16, 0.33, 3.4, -0.12, 0.85], [4.1, 0.10, 0.23, 4.9, 0.05, 1.15]]) {
    for (let k = 0; k < 4; k++) {
      const off = k * 0.011;
      to.add((t) => { const d = r0 + off + (r1 - r0) * t, a = start + span * t; return [d * Math.cos(a), d * Math.sin(a), lift * Math.sin(3 * t + k * 0.08)]; },
        span * (r0 + r1) / 2, bright * (k === 0 || k === 3 ? 0.55 : 0.9), 0.0025, r);
    }
  }
  to.add((t) => [0.095 * Math.cos(2 * Math.PI * t), 0.095 * Math.sin(2 * Math.PI * t), 0], 0.6, 1.1, 0.003, r, false);
  return to;
}

function ring(pixels, r, radius, kind) {   // one ring that revolves around the sphere
  const to = new Lines(pixels), flat = (a, d) => [d * Math.cos(a), d * Math.sin(a), 0];
  to.add((t) => flat(2 * Math.PI * t, radius), 2 * Math.PI * radius, 0.62, 0.0015, r, false);
  if (kind === 0) {                 // a second line and short ticks between the two
    to.add((t) => flat(2 * Math.PI * t, radius - 0.035), 2 * Math.PI * radius, 0.3, 0, null, false);
    for (let k = 0; k < 60; k++) if (k % 10 < 7) to.add((t) => flat(2 * Math.PI * k / 60, radius - 0.032 * t), 0.032, 0.7, 0, null, false);
  } else if (kind === 1) {          // bold pieces
    for (let k = 0; k < 5; k++) to.add((t) => flat(2 * Math.PI * (k / 5 + 0.1 * t), radius + 0.012), 0.6 * radius, 1.0, 0.003, r);
  } else {                          // beads
    for (let k = 0; k < 16; k++) to.add((t) => flat(2 * Math.PI * k / 16 + 0.03 * t, radius), 0.03, 2.4, 0.004, r, false);
  }
  return to;
}

const made = new Map();
function geometry(pixels, seed) {   // all lines as points; it takes a moment, so it's kept
  const key = `${pixels}/${seed}`;
  if (!made.has(key)) {
    const r = random(seed);
    made.set(key, { shell: shell(pixels, r), cage: cage(pixels, r), inner: inner(pixels, r), ribbon: ribbon(pixels, r),
      ring0: ring(pixels, r, 0.945, 0), ring1: ring(pixels, r, 0.905, 1), ring2: ring(pixels, r, 0.965, 2) });
  }
  return made.get(key);
}

// --- the glow: soft sums on a small grid --------------------------------------------------------------------------------------------

/** For each place in `at` (0 to 1), how much of each grid cell around it counts. Cells that count less than `least` are left out. */
function taps(at, sigma, fade = null, least = 1e-4) {
  const rows = [];
  let width = 0;
  for (const a of at) {
    const k = new Float64Array(CELLS);
    let total = 0;
    for (let j = 0; j < CELLS; j++) { const v = Math.exp(-0.5 * ((a - (j + 0.5) / CELLS) / sigma) ** 2); k[j] = v < least ? 0 : v; total += k[j]; }
    let lo = 0, hi = CELLS - 1;
    while (lo < hi && !k[lo]) lo++;
    while (hi > lo && !k[hi]) hi--;
    const f = (fade ? fade(a) : 1) / (total || 1);
    rows.push([lo, Array.from(k.subarray(lo, hi + 1), (v) => v * f)]);
    width = Math.max(width, hi - lo + 1);
  }
  const lo = new Int32Array(rows.length), count = new Int32Array(rows.length), w = new Float32Array(rows.length * width);
  rows.forEach(([l, ws], i) => { lo[i] = l; count[i] = ws.length; ws.forEach((v, t) => { w[i * width + t] = v; }); });
  return { lo, count, w, width, n: rows.length };
}

function down(T, src, cols, dst) {  // dst = T · src, along the rows
  dst.fill(0);
  for (let i = 0; i < T.n; i++) {
    const out = i * cols;
    for (let t = 0; t < T.count[i]; t++) {
      const w = T.w[i * T.width + t], from = (T.lo[i] + t) * cols;
      for (let j = 0; j < cols; j++) dst[out + j] += w * src[from + j];
    }
  }
}

function across(T, src, rows, srcCols, dst) {   // dst = src · Tᵀ, along the columns
  const cols = T.n;
  for (let i = 0; i < rows; i++) {
    const row = i * srcCols, out = i * cols;
    for (let j = 0; j < cols; j++) {
      let sum = 0;
      const base = row + T.lo[j], ws = j * T.width;
      for (let t = 0; t < T.count[j]; t++) sum += T.w[ws + t] * src[base + t];
      dst[out + j] = sum;
    }
  }
}

const cellsAt = Array.from({ length: CELLS }, (_, i) => (i + 0.5) / CELLS);
const NARROW = taps(cellsAt, 0.011), BROAD = taps(cellsAt, 0.048), SMOOTH = taps(cellsAt, 0.72 / CELLS);   // SMOOTH: as the laptop's stretching blurs it

function splat(out, side, X, Y, B, n) {   // each point shared between the four pixels around it, so it glides instead of jumping
  out.fill(0);
  const top = side - 2.01;
  for (let i = 0; i < n; i++) {
    let fx = X[i] * side - 0.5, fy = Y[i] * side - 0.5;
    fx = fx < 0 ? 0 : fx > top ? top : fx;
    fy = fy < 0 ? 0 : fy > top ? top : fy;
    const ix = fx | 0, iy = fy | 0;
    fx -= ix; fy -= iy;
    const b = B[i], high = b * fy, low = b - high, at = iy * side + ix, lw = low * fx, hw = high * fx;
    out[at] += low - lw; out[at + 1] += lw; out[at + side] += high - hw; out[at + side + 1] += hw;
  }
}

// --- the sphere at one size ---------------------------------------------------------------------------------------------------------

class Hologram {
  constructor(side, seed = 11) {
    this.side = side;
    const radius = side * HALF, dense = [64, 96, 130, 165].find((d) => radius <= d) || 200, parts = geometry(Math.round(dense * 0.72), seed);
    const total = Object.values(parts).reduce((n, p) => n + p.x.length, 0);
    this.x = new Float32Array(total); this.y = new Float32Array(total); this.z = new Float32Array(total); this.base = new Float32Array(total);
    this.parts = [];
    let at = 0;
    const r = random(seed), scale = 0.82 / 0.72 * Math.min(radius, 200) / dense * (radius / 105) ** (radius < 105 ? 0.95 : -0.35) * Math.max(1, radius / 200) ** 1.2;
    for (const [name, p] of Object.entries(parts)) {
      const n = p.x.length, part = { name, start: at, n, ring: name.startsWith("ring") ? Number(name.slice(-1)) : -1 };
      this.x.set(p.x, at); this.y.set(p.y, at); this.z.set(p.z, at);
      for (let i = 0; i < n; i++) this.base[at + i] = p.b[i] * scale;
      if (part.ring >= 0) part.along = Float32Array.from(p.x, (x, i) => (((Math.atan2(p.y[i], x) / (2 * Math.PI)) % 1) + 1) % 1);
      if (name === "cage") {        // how far the voice pushes each point out: each line by its own measure
        const each = Array.from({ length: p.lines }, () => r.random() ** 2 * 0.9);
        part.wild = Float32Array.from(p.line, (l) => each[l] + r.random() * 0.1);
      }
      this.parts.push(part);
      at += n;
    }
    this.px = new Float32Array(total); this.py = new Float32Array(total); this.pb = new Float32Array(total);
    this.angle = Object.fromEntries(Object.entries(TURNS).map(([name, [, , start]]) => [name, start]));
    this.run = this.clock = 0;
    this.sharp = new Float32Array(side * side); this.soft = new Float32Array(CELLS * CELLS);
    this.grid = [new Float32Array(CELLS * CELLS), new Float32Array(CELLS * CELLS), new Float32Array(CELLS * CELLS)];
    this.wide = new Float32Array(side * CELLS); this.smooth = new Float32Array(CELLS * CELLS);
    // stretching the glow from the grid to the picture: the two cells around each pixel, and the fade before the picture ends
    this.cell = new Int32Array(side); this.part = new Float32Array(side); this.fade = new Float32Array(side);
    for (let i = 0; i < side; i++) {
      const a = (i + 0.5) / side, u = Math.min(CELLS - 1.0001, Math.max(0, a * CELLS - 0.5));
      this.cell[i] = Math.floor(u); this.part[i] = u - this.cell[i]; this.fade[i] = Math.min(1, Math.max(0, Math.min(a, 1 - a) / 0.045));
    }
    const n = Math.floor(side * 0.31), c = Math.round(side * 0.5);   // the core: a hot point in a wide glow, kept as a whole picture
    this.core = new Float32Array(side * side);
    for (let yy = -n; yy <= n; yy++) {
      for (let xx = -n; xx <= n; xx++) {
        const d = (xx * xx + yy * yy) / (radius * radius);
        this.core[(c + yy) * side + c + xx] = (1.9 / (1 + d * 420) ** 1.5 + 0.40 * Math.exp(-d * 34)) * Math.min(1, Math.max(0, 1.6 - Math.sqrt(d) * 2.55));
      }
    }
    this.image = new ImageData(side, side);
    this.pixels = new Uint32Array(this.image.data.buffer);
  }

  takePose(other) { this.angle = { ...other.angle }; this.run = other.run; this.clock = other.clock; }

  step(seconds) {
    this.clock += seconds;
    this.run = (this.run + seconds * 0.16) % 1;
    for (const [name, [, speed]] of Object.entries(TURNS)) this.angle[name] = (this.angle[name] + speed * seconds) % 360;
  }

  /** The picture, coloured with `palette`. `level`: the voice, 0 to 1. `core`: how bright the core is. */
  picture(palette, level, core) {
    const { x, y, z, px, py, pb, base } = this, lift = 1 + level * 0.8;
    for (const part of this.parts) {
      const m = turn(TURNS[part.name][0], this.angle[part.name]), push = part.wild && level > 0.01, run = this.run * (1 + (part.ring % 2));
      for (let k = 0, i = part.start; k < part.n; k++, i++) {
        let X = x[i], Y = y[i], Z = z[i];
        if (push) { const s = 1 + level * 0.15 * part.wild[k]; X *= s; Y *= s; Z *= s; }
        const tx = m[0] * X + m[1] * Y + m[2] * Z, ty = m[3] * X + m[4] * Y + m[5] * Z, tz = m[6] * X + m[7] * Y + m[8] * Z;
        let b = base[i];
        if (part.ring >= 0) {       // the light that runs along the rings
          let behind = (run - part.along[k]) % 1;
          if (behind < 0) behind += 1;
          b *= 0.75 + 2.6 * Math.exp(-behind * 9);
        }
        const depth = 0.62 + 0.62 * tz;   // what is at the back is smaller and dimmer
        pb[i] = b * (depth < 0.14 ? 0.14 : depth > 1.5 ? 1.5 : depth) * lift;
        const near = HALF * DEPTH / (DEPTH - tz);
        px[i] = tx * near + 0.5;
        py[i] = -ty * near + 0.5;
      }
    }
    const side = this.side, n = px.length;
    splat(this.sharp, side, px, py, pb, n);
    splat(this.soft, CELLS, px, py, pb, n);
    const [g1, g2, t] = this.grid, small = (side / CELLS) ** 2;   // the glow, near and far
    down(NARROW, this.soft, CELLS, t); across(NARROW, t, CELLS, CELLS, g1);
    down(BROAD, this.soft, CELLS, t); across(BROAD, t, CELLS, CELLS, g2);
    for (let i = 0; i < g1.length; i++) g1[i] = g1[i] * (1.15 / small) + g2[i] * (1.1 / small);
    const smooth = this.smooth, wide = this.wide, cell = this.cell, part = this.part, fade = this.fade;
    down(SMOOTH, g1, CELLS, t); across(SMOOTH, t, CELLS, CELLS, smooth);
    for (let i = 0; i < side; i++) {   // stretched down the picture
      const a = cell[i] * CELLS, f = part[i], keep = fade[i], row = i * CELLS;
      for (let j = 0; j < CELLS; j++) wide[row + j] = (smooth[a + j] * (1 - f) + smooth[a + CELLS + j] * f) * keep;
    }
    // and in one go, for each pixel: the glow stretched across, the sharp lines and the core, coloured
    const strength = core * (1 + level * 0.9 + 0.08 * Math.sin(this.clock * 2.1)), sharp = this.sharp, hot = this.core;
    const out = this.pixels, top = STEPS - 1, k = STEPS / 4;
    for (let i = 0, at = 0; i < side; i++) {
      const row = i * CELLS;
      for (let j = 0; j < side; j++, at++) {
        const a = row + cell[j], f = part[j];
        const v = ((wide[a] + (wide[a + 1] - wide[a]) * f) * fade[j] + sharp[at] * 0.62 + hot[at] * strength) * k;
        out[at] = palette[v >= top ? top : v | 0];
      }
    }
    return this.image;
  }
}

// --- colours ------------------------------------------------------------------------------------------------------------------------

const hexRgb = (hex) => { const v = parseInt(String(hex).replace("#", ""), 16); return Number.isFinite(v) ? [(v >> 16) & 255, (v >> 8) & 255, v & 255] : [255, 150, 30]; };
const rgbHex = (c) => "#" + c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("").toUpperCase();

function toHsv(r, g, b) {
  const hi = Math.max(r, g, b), lo = Math.min(r, g, b), v = hi;
  if (hi === lo) return [0, 0, v];
  const s = (hi - lo) / hi, rc = (hi - r) / (hi - lo), gc = (hi - g) / (hi - lo), bc = (hi - b) / (hi - lo);
  const h = r === hi ? bc - gc : g === hi ? 2 + rc - bc : 4 + gc - rc;
  return [(((h / 6) % 1) + 1) % 1, s, v];
}

function fromHsv(h, s, v) {
  if (!s) return [v, v, v];
  const i = Math.floor(h * 6), f = h * 6 - i, p = v * (1 - s), q = v * (1 - s * f), t = v * (1 - s * (1 - f));
  return [[v, t, p], [q, v, p], [p, v, t], [p, q, v], [t, p, v], [v, p, q]][((i % 6) + 6) % 6];
}

const palettes = new Map();
/** The colour for each brightness level: from a deep shade, through the colour itself, to nearly white, more see-through when darker. */
function palette(rgb) {
  const key = rgb.join();
  if (palettes.has(key)) return palettes.get(key);
  const [h, s, v] = toHsv(...rgb.map((c) => c / 255)), warm = Math.cos(2 * Math.PI * (h - 1 / 12)), up = Math.max(0, warm), cool = Math.max(0, -warm);
  const wrap = (x) => ((x % 1) + 1) % 1;
  const stops = [0, 0.35, 1.1, 2.6], colours = [fromHsv(wrap(h - 0.035 * up + 0.02 * cool), Math.min(1, s * 1.08), v * 0.72), rgb.map((c) => c / 255),
    fromHsv(wrap(h + 0.03 * up - 0.05 * cool), s * 0.42, 1), fromHsv(wrap(h + 0.04 * up - 0.06 * cool), s * 0.12, 1)];
  const out = new Uint32Array(STEPS);
  for (let i = 0; i < STEPS; i++) {
    const x = (4 * i) / (STEPS - 1);
    let j = 0;
    while (j < 2 && x > stops[j + 1]) j++;
    const f = Math.min(1, Math.max(0, (x - stops[j]) / (stops[j + 1] - stops[j]))), a = Math.min(1, Math.max(0, 1 - Math.exp(-2.3 * x)));
    const [r, g, b] = [0, 1, 2].map((c) => Math.round(Math.min(1, Math.max(0, colours[j][c] + (colours[j + 1][c] - colours[j][c]) * f)) * 255));
    out[i] = ((Math.round(a * 255) << 24) | (b << 16) | (g << 8) | r) >>> 0;
  }
  if (palettes.size > 48) palettes.delete(palettes.keys().next().value);
  palettes.set(key, out);
  return out;
}

/** What is behind the lights: dark glass with a glow in the middle and a halo. */
function glass(rgb) {
  const side = 96, picture = new ImageData(side, side), edge = 0.735;
  for (let y = 0; y < side; y++) {
    for (let x = 0; x < side; x++) {
      const r = Math.hypot(x - (side - 1) / 2, y - (side - 1) / 2) / (side * HALF);
      const body = Math.min(1, Math.max(0, (edge - r) / 0.07)) * (0.66 + 0.16 * Math.min(1, r / edge) ** 2);
      const halo = (r > edge - 0.07 ? 0.34 * Math.max(0, 1 - (r - edge + 0.07) / (1.02 - edge)) ** 2.2 : 0) * (1 - body);
      const alpha = Math.min(1, body + halo), middle = Math.max(0, 1 - r / edge) ** 1.5, at = (y * side + x) * 4;
      for (let c = 0; c < 3; c++) {
        const lit = Math.min(255, (rgb[c] * 0.07 + [2, 3, 6][c] + rgb[c] * 0.5 * middle) * body + rgb[c] * halo);
        picture.data[at + c] = alpha ? lit / alpha : 0;
      }
      picture.data[at + 3] = Math.round(alpha * 255);
    }
  }
  return picture;
}

function mixLight(a, b, share) {    // between two colours, in light rather than in numbers, so the middle isn't darker than both
  const one = hexRgb(a), two = hexRgb(b);
  return rgbHex(one.map((x, i) => ((x ** 2.2) * (1 - share) + (two[i] ** 2.2) * share) ** (1 / 2.2)));
}

export function ofTheDay(hour) {    // gold in the morning, blue at night, and every step between them
  hour = ((hour % 24) + 24) % 24;
  for (let i = 0; i + 1 < DAY.length; i++) {
    const [h0, c0] = DAY[i], [h1, c1] = DAY[i + 1];
    if (h0 <= hour && hour < h1) return mixLight(c0, c1, (hour - h0) / (h1 - h0));
  }
  return DAY[DAY.length - 1][1];
}

function lighter(rgb, factor) {     // as Qt's lighter(): brighter, and paler once it can't get brighter
  let [h, s, v] = toHsv(...rgb.map((c) => c / 255));
  v *= factor;
  if (v > 1) { s = Math.max(0, s - (v - 1)); v = 1; }
  return fromHsv(h, s, v).map((c) => Math.round(c * 255));
}

// --- on the screen ------------------------------------------------------------------------------------------------------------------

export class Sphere {
  constructor(canvas) {
    this.c = canvas; this.g = canvas.getContext("2d");
    this.state = "idle"; this.level = 0; this.colour = GOLD; this.follow = "one"; this.feeling = "calm";
    this.spin = 0; this.glow = 0; this.shown = 1; this.voiced = 0; this.pressed = false; this.last = 0; this.tint = hexRgb(GOLD);
    this.holo = null; this.paper = document.createElement("canvas"); this.pg = this.paper.getContext("2d");
    this.back = document.createElement("canvas"); this.back.width = this.back.height = 96; this.backFor = "";
    this.rings = ["ticks", "segments", "inner"].map((name) => Object.assign(new Image(), { src: `/hud/ring-${name}.png`, decoding: "async" }));
    canvas.addEventListener("pointerdown", () => { this.pressed = true; });
    for (const e of ["pointerup", "pointercancel", "pointerleave"]) canvas.addEventListener(e, () => { this.pressed = false; });
    this.resize = () => {
      const r = devicePixelRatio || 1, b = canvas.getBoundingClientRect();
      canvas.width = Math.round(b.width * r); canvas.height = Math.round(b.height * r);
    };
    addEventListener("resize", this.resize); this.resize();
    const frame = (now) => { this.raf = requestAnimationFrame(frame); if (now - this.last >= FRAME_MS - 2) this.draw(now); };
    this.raf = requestAnimationFrame(frame);
    document.addEventListener("visibilitychange", () => {
      cancelAnimationFrame(this.raf);
      if (!document.hidden) { this.last = 0; this.raf = requestAnimationFrame(frame); }
    });
  }

  /** The colour it should have now, as the laptop works it out. */
  wanted() {
    if (this.follow === "day") { const d = new Date(); return hexRgb(ofTheDay(d.getHours() + d.getMinutes() / 60)); }
    if (this.follow === "mood" && MOODS[this.feeling]) return hexRgb(MOODS[this.feeling]);
    return hexRgb(this.colour || GOLD);
  }

  draw(now) {
    const dt = this.last ? Math.min(0.1, (now - this.last) / 1000) : 1 / 30;
    this.last = now;
    const [pace, voiced, bright] = LOOKS[this.state] || LOOKS.idle;
    this.spin += dt * pace;
    this.glow += (this.level - this.glow) * Math.min(1, dt * 9);
    this.shown += (bright - this.shown) * Math.min(1, dt / 0.25);
    this.voiced += ((voiced ? 1 : 0) - this.voiced) * Math.min(1, dt / 0.15);
    const want = this.wanted();
    this.tint = this.tint.map((v, i) => v + (want[i] - v) * Math.min(1, dt / 0.3));
    const rgb = this.tint.map((v) => Math.min(255, Math.round(v / 3) * 3));   // rounded a little, so a changing colour needs fewer tables

    const { g, c } = this, w = c.width, h = c.height, stage = Math.min(w, h), cx = w / 2, cy = h / 2, dpr = devicePixelRatio || 1;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, w, h);
    g.imageSmoothingEnabled = true;
    [[1.0, 1.2, 0.85], [0.98, -4.5, 1], [0.96, 0.7, 0.9]].forEach(([size, speed, alpha], i) => {   // the HUD's rings, each turning its own way
      const ring = this.rings[i];
      if (!ring.complete || !ring.naturalWidth) return;
      const s = stage * size;
      g.save(); g.globalAlpha = alpha; g.translate(cx, cy); g.rotate((this.spin * speed * Math.PI) / 180);
      g.drawImage(ring, -s / 2, -s / 2, s, s); g.restore();
    });

    if (this.voiced > 0.01) {       // the voice, as bars around the sphere
      const [r, gg, b] = lighter(rgb, 1.25), bar = Math.max(2 * dpr, stage * 0.006), t = now / 1000;
      g.save(); g.translate(cx, cy); g.fillStyle = `rgba(${r},${gg},${b},${0.85 * this.voiced})`;
      for (let i = 0; i < 48; i++) {
        const sway = 0.5 + 0.5 * Math.sin(t * 9.1 + i * 1.3) * Math.sin(t * 4.3 + i * 0.71), length = 2 * dpr + stage * 0.05 * Math.min(1, this.glow * (0.45 + 0.55 * sway) * 1.6);
        g.save(); g.rotate((i * 7.5 * Math.PI) / 180);
        g.beginPath(); g.roundRect ? g.roundRect(-bar / 2, -stage * 0.40 - length, bar, length, bar / 2) : g.rect(-bar / 2, -stage * 0.40 - length, bar, length); g.fill();
        g.restore();
      }
      g.restore();
    }

    const body = Math.round(stage * 0.84), side = Math.max(48, Math.min(BIGGEST, body));
    if (!this.holo || this.holo.side !== side) {
      const old = this.holo;
      this.holo = new Hologram(side);
      if (old) this.holo.takePose(old);
      this.paper.width = this.paper.height = side;
    }
    this.holo.step(dt * pace);
    const key = rgb.join();
    if (this.backFor !== key) { this.back.getContext("2d").putImageData(glass(rgb), 0, 0); this.backFor = key; }
    const core = (this.state === "offline" ? 0.6 : 1) + (this.pressed ? 0.2 : 0);
    this.pg.putImageData(this.holo.picture(palette(rgb), this.glow, core), 0, 0);
    const x = cx - body / 2, y = cy - body / 2;
    g.globalAlpha = this.shown;
    g.drawImage(this.back, x, y, body, body);
    g.drawImage(this.paper, x, y, body, body);
    g.globalAlpha = 1;
  }
}
