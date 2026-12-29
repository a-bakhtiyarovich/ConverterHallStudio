// Обработка в реальном времени. Формулы и лимитер повторяют dsp/*.py,
// поэтому то, что слышно здесь, совпадает с готовым MP3.

const BLOCK = 128;
const BUTTER4 = [0.541196100146197, 1.306562964876377];
const TREBLE_FREQ = 6000; // как в dsp/filters.py

function highpass(sr, f, q = Math.SQRT1_2) {
  const w = (2 * Math.PI * f) / sr, c = Math.cos(w), al = Math.sin(w) / (2 * q), a0 = 1 + al;
  return [(1 + c) / 2 / a0, -(1 + c) / a0, (1 + c) / 2 / a0, (-2 * c) / a0, (1 - al) / a0];
}
function lowshelf(sr, f, db) {
  const A = 10 ** (db / 40), w = (2 * Math.PI * f) / sr, c = Math.cos(w);
  const k = 2 * Math.sqrt(A) * ((Math.sin(w) / 2) * Math.SQRT2);
  const a0 = A + 1 + (A - 1) * c + k;
  return [(A * (A + 1 - (A - 1) * c + k)) / a0, (2 * A * (A - 1 - (A + 1) * c)) / a0,
    (A * (A + 1 - (A - 1) * c - k)) / a0, (-2 * (A - 1 + (A + 1) * c)) / a0, (A + 1 + (A - 1) * c - k) / a0];
}
function highshelf(sr, f, db) {
  const A = 10 ** (db / 40), w = (2 * Math.PI * f) / sr, c = Math.cos(w);
  const k = 2 * Math.sqrt(A) * ((Math.sin(w) / 2) * Math.SQRT2);
  const a0 = A + 1 - (A - 1) * c + k;
  return [(A * (A + 1 + (A - 1) * c + k)) / a0, (-2 * A * (A - 1 + (A + 1) * c)) / a0,
    (A * (A + 1 + (A - 1) * c - k)) / a0, (2 * (A - 1 - (A + 1) * c)) / a0, (A + 1 - (A - 1) * c - k) / a0];
}
function peaking(sr, f, db, q) {
  const A = 10 ** (db / 40), w = (2 * Math.PI * f) / sr, c = Math.cos(w), al = Math.sin(w) / (2 * q), a0 = 1 + al / A;
  return [(1 + al * A) / a0, (-2 * c) / a0, (1 - al * A) / a0, (-2 * c) / a0, (1 - al / A) / a0];
}

class Biquad {
  constructor(channels = 2) { this.k = [1, 0, 0, 0, 0]; this.z = Array.from({ length: channels }, () => [0, 0]); }
  run(ch, x) {
    const k = this.k, z = this.z[ch], y = k[0] * x + z[0];
    z[0] = k[1] * x - k[3] * y + z[1];
    z[1] = k[2] * x - k[4] * y;
    return y;
  }
}

// Плавно ведёт числа к цели, чтобы ручки не щёлкали
class Smooth {
  constructor(values, sr, ms = 25) { this.now = { ...values }; this.goal = { ...values }; this.k = 1 - Math.exp(-BLOCK / ((sr * ms) / 1000)); }
  set(values, snap) { Object.assign(this.goal, values); if (snap) Object.assign(this.now, this.goal); }
  step() {
    let moved = false;
    for (const key in this.goal) {
      const d = this.goal[key] - this.now[key];
      if (d === 0) continue;
      this.now[key] = Math.abs(d) < 1e-5 ? this.goal[key] : this.now[key] + d * this.k;
      moved = true;
    }
    return moved;
  }
}

// Срез инфраниза → бас → удар → верх. Выход 0 — сухой звук, выход 1 — посыл в зал.
class PreProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.s = new Smooth({ hpf: 0, hpfFreq: 25, bassFreq: 70, bassGain: 0, punchFreq: 60, punchGain: 0, punchQ: 1, trebleGain: 0, send: 0, lowcut: 200 }, sampleRate);
    this.hp = [new Biquad(), new Biquad()];
    this.shelf = new Biquad(); this.punch = new Biquad(); this.treble = new Biquad();
    this.cut = [new Biquad(), new Biquad()];
    this.line = [new Float32Array(16384), new Float32Array(16384)];
    this.pos = 0; this.delay = 0;
    this.port.onmessage = ({ data }) => { this.s.set(data.values, data.snap); this.delay = data.delay; this.update(); };
    this.update();
  }
  update() {
    const v = this.s.now, sr = sampleRate;
    BUTTER4.forEach((q, i) => { this.hp[i].k = highpass(sr, v.hpfFreq, q); this.cut[i].k = highpass(sr, v.lowcut, q); });
    this.shelf.k = lowshelf(sr, v.bassFreq, v.bassGain);
    this.punch.k = peaking(sr, v.punchFreq, v.punchGain, v.punchQ);
    this.treble.k = highshelf(sr, TREBLE_FREQ, v.trebleGain);
  }
  process(inputs, outputs) {
    if (this.s.step()) this.update();
    const input = inputs[0], dry = outputs[0], wet = outputs[1], v = this.s.now, n = dry[0].length;
    const mask = this.line[0].length - 1;
    for (let ch = 0; ch < 2; ch++) {
      const x = input[ch] || input[0], line = this.line[ch];
      for (let i = 0; i < n; i++) {
        const raw = x ? x[i] : 0;
        const cleaned = this.hp[1].run(ch, this.hp[0].run(ch, raw));
        let y = raw + v.hpf * (cleaned - raw);
        y = this.treble.run(ch, this.punch.run(ch, this.shelf.run(ch, y)));
        dry[ch][i] = y;
        const at = (this.pos + i) & mask;
        line[at] = this.cut[1].run(ch, this.cut[0].run(ch, y));
        wet[ch][i] = v.send * line[(at - this.delay) & mask];
      }
    }
    this.pos = (this.pos + n) & mask;
    return true;
  }
}

class Limiter {
  constructor(sr, cfg) {
    this.phases = cfg.phases.map((p) => Float64Array.from(p));
    this.taps = this.phases[0].length;
    this.look = Math.max(1, Math.round((cfg.lookahead_ms * sr) / 1000));
    this.window = this.look + Math.round((cfg.hold_ms * sr) / 1000) + 1;
    this.rate = cfg.release_db_per_s / sr;
    this.latency = this.look + this.taps / 2;
    this.size = 8192; this.mask = this.size - 1;
    this.buf = [new Float32Array(this.size), new Float32Array(this.size)];
    this.gains = new Float64Array(this.look);      // кольцо для плавного подхода
    this.sum = 0; this.gi = 0;
    this.qv = new Float64Array(this.size); this.qn = new Float64Array(this.size); this.head = 0; this.tail = 0; // скользящий минимум
    this.last = 0; this.n = 0;
  }
  // Принять отсчёт, вернуть усиление (дБ) для отсчёта latency назад
  push(l, r, ceiling) {
    const { mask, buf, n, taps } = this;
    buf[0][n & mask] = l; buf[1][n & mask] = r;
    let peak = 0;
    for (let ch = 0; ch < 2; ch++) {
      const b = buf[ch];
      peak = Math.max(peak, Math.abs(b[(n - taps / 2) & mask]));
      for (const h of this.phases) {
        let s = 0;
        for (let k = 0; k < taps; k++) s += h[k] * b[(n - k) & mask];
        s = Math.abs(s); if (s > peak) peak = s;
      }
    }
    const need = Math.min(0, ceiling - 20 * Math.log10(Math.max(peak, 1e-7)));
    while (this.tail > this.head && this.qv[(this.tail - 1) & mask] >= need) this.tail--;
    this.qv[this.tail & mask] = need; this.qn[this.tail & mask] = n; this.tail++;
    while (this.qn[this.head & mask] <= n - this.window) this.head++;
    this.last = Math.min(0, this.qv[this.head & mask], this.last + this.rate);
    this.sum += this.last - this.gains[this.gi];
    this.gains[this.gi] = this.last;
    this.gi = (this.gi + 1) % this.look;
    if (this.gi === 0) { this.sum = 0; for (const g of this.gains) this.sum += g; }
    this.n = n + 1;
    return this.sum / this.look;
  }
}

// Ширина → громкость → лимитер, сравнение A/B и показания для шкал.
// Вход 0 — обработанный звук, вход 1 — оригинал.
class PostProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.lim = new Limiter(sampleRate, options.processorOptions.limiter);
    this.s = new Smooth({ widthOn: 0, width: 1, mono: 100, gain: 0, ceiling: -1 }, sampleRate);
    this.fade = new Smooth({ ab: 1, trimA: 0, trimB: 0 }, sampleRate, 12);
    this.side = new Biquad(1);
    this.orig = [new Float32Array(8192), new Float32Array(8192)];
    this.peak = [0, 0]; this.reduce = 0; this.over = 0; this.count = 0; this.pos = 0;
    this.port.onmessage = ({ data }) => {
      if (data.values) { this.s.set(data.values, data.snap); this.side.k = highpass(sampleRate, this.s.now.mono); }
      if (data.fade) this.fade.set(data.fade, data.snap);
    };
    this.side.k = highpass(sampleRate, 100);
  }
  process(inputs, outputs) {
    if (this.s.step()) this.side.k = highpass(sampleRate, this.s.now.mono);
    this.fade.step();
    const v = this.s.now, f = this.fade.now, out = outputs[0], n = out[0].length;
    const P = inputs[0], O = inputs[1], lim = this.lim, lat = lim.latency, mask = lim.mask;
    const gain = 10 ** (v.gain / 20), tA = 10 ** (f.trimA / 20), tB = 10 ** (f.trimB / 20);
    const limit = 10 ** (v.ceiling / 20);
    for (let i = 0; i < n; i++) {
      let l = P[0] ? P[0][i] : 0, r = P[1] ? P[1][i] : l;
      const mid = (l + r) / 2, side = (l - r) / 2;
      const wide = side + v.widthOn * (this.side.run(0, side) * v.width - side);
      l = (mid + wide) * gain; r = (mid - wide) * gain;
      const at = lim.n;
      const db = lim.push(l, r, v.ceiling), g = 10 ** (db / 20);
      if (db < this.reduce) this.reduce = db;
      this.orig[0][at & mask] = O[0] ? O[0][i] : 0;
      this.orig[1][at & mask] = O[1] ? O[1][i] : (O[0] ? O[0][i] : 0);
      for (let ch = 0; ch < 2; ch++) {
        let b = lim.buf[ch][(at - lat) & mask] * g;
        b = b > limit ? limit : b < -limit ? -limit : b;
        const a = this.orig[ch][(at - lat) & mask];
        const loud = Math.abs(a + f.ab * (b - a));
        if (loud > this.peak[ch]) this.peak[ch] = loud;
        if (loud >= 1) this.over++;
        out[ch][i] = a * tA + f.ab * (b * tB - a * tA);
      }
    }
    this.count += n;
    if (this.count >= sampleRate / 40) {
      this.port.postMessage({ peak: this.peak, reduce: this.reduce, over: this.over });
      this.peak = [0, 0]; this.reduce = 0; this.over = 0; this.count = 0;
    }
    return true;
  }
}

registerProcessor("studio-pre", PreProcessor);
registerProcessor("studio-post", PostProcessor);
