// Живое предпрослушивание на Web Audio.

async function planar(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error((await res.json()).detail || "Не удалось получить звук");
  const frames = +res.headers.get("X-Frames"), sr = +res.headers.get("X-Sample-Rate");
  const data = new Float32Array(await res.arrayBuffer());
  return { sr, frames, left: data.subarray(0, frames), right: data.subarray(frames) };
}

export class Engine {
  constructor(config) {
    this.config = config; this.ctx = null; this.track = null; this.playing = false;
    this.pos = 0; this.ab = "B"; this.volume = 0.8; this.guard = 0; this.trim = { A: 0, B: 0 };
    this.onmeter = () => {}; this.onend = () => {}; this.onbusy = () => {};
    this.params = null; this.source = null; this.stretched = null; this.irKey = "";
  }

  async build(sr) {
    if (this.ctx && this.ctx.sampleRate === sr) return;
    if (this.ctx) await this.ctx.close();
    const ctx = (this.ctx = new AudioContext({ sampleRate: sr, latencyHint: "interactive" }));
    await ctx.audioWorklet.addModule("/static/worklet.js");
    const two = { channelCount: 2, channelCountMode: "explicit", channelInterpretation: "speakers" };
    this.input = new GainNode(ctx, two);
    this.pre = new AudioWorkletNode(ctx, "studio-pre", { ...two, numberOfInputs: 1, numberOfOutputs: 2, outputChannelCount: [2, 2] });
    this.post = new AudioWorkletNode(ctx, "studio-post", {
      ...two, numberOfInputs: 2, numberOfOutputs: 1, outputChannelCount: [2], processorOptions: { limiter: this.config.limiter } });
    this.analyser = new AnalyserNode(ctx, { fftSize: 8192, smoothingTimeConstant: 0.55, minDecibels: -90, maxDecibels: -10 });
    this.master = new GainNode(ctx, { gain: this.volume });
    this.input.connect(this.pre);
    this.input.connect(this.post, 0, 1);
    this.pre.connect(this.post, 0, 0);
    this.post.connect(this.analyser).connect(this.master).connect(ctx.destination);
    this.post.port.onmessage = ({ data }) => this.onmeter(data);
    this.convolver = null; this.irKey = "";
  }

  async load(track) {
    this.stop();
    const pcm = await planar(`/api/tracks/${track.id}/pcm`);
    await this.build(pcm.sr);
    this.track = track; this.stretched = null; this.pos = 0;
    this.buffer = this.toBuffer(pcm);
    this.peaks = this.overview(this.buffer, 900);
    if (this.params) await this.setParams(this.params, true);
  }

  toBuffer({ left, right, frames, sr }) {
    const buffer = this.ctx.createBuffer(2, frames, sr);
    buffer.copyToChannel(left, 0); buffer.copyToChannel(right, 1);
    return buffer;
  }

  overview(buffer, bins) {
    const l = buffer.getChannelData(0), r = buffer.getChannelData(1), size = l.length / bins, out = new Float32Array(bins);
    for (let b = 0; b < bins; b++) {
      let top = 0;
      for (let i = Math.floor(b * size), end = Math.floor((b + 1) * size); i < end; i += 3) top = Math.max(top, Math.abs(l[i]), Math.abs(r[i]));
      out[b] = Math.min(1, top);
    }
    return out;
  }

  get speed() { const p = this.params; return p && p.tempo_on ? p.speed : 1; }
  get needsStretch() { const p = this.params; return !!p && p.tempo_on && p.tempo_mode === "stretch" && (p.speed !== 1 || p.pitch !== 0); }
  get stretchKey() { return this.needsStretch ? `${this.track.id}|${this.params.speed.toFixed(2)}|${this.params.pitch}` : ""; }

  async setParams(p, snap = false) {
    const before = this.playKey();
    this.params = p;
    if (!this.ctx) return;
    this.pre.port.postMessage({ snap, delay: Math.round((p.reverb_predelay * this.ctx.sampleRate) / 1000), values: {
      hpf: p.hpf_on ? 1 : 0, hpfFreq: p.hpf_freq, bassFreq: p.bass_freq, bassGain: p.bass_on ? p.bass_gain : 0,
      punchFreq: p.punch_freq, punchGain: p.punch_on ? p.punch_gain : 0, punchQ: p.punch_q, trebleGain: p.treble_gain,
      send: p.reverb_on ? p.reverb_mix / 100 : 0, lowcut: p.reverb_lowcut } });
    this.sendLevel(snap);
    if (this.playKey() !== before) this.retime(before);
    await Promise.all([this.loadHall(p), this.loadStretch()]);
  }

  sendLevel(snap = false) {
    const p = this.params;
    if (!this.post || !p) return;
    this.post.port.postMessage({ snap,
      values: { widthOn: p.width_on ? 1 : 0, width: p.width / 100, mono: p.mono_below, gain: p.gain + this.guard, ceiling: p.ceiling },
      fade: { ab: this.ab === "B" ? 1 : 0, trimA: this.trim.A, trimB: this.trim.B } });
  }

  async loadHall(p) {
    const key = `${p.ir_id}|${Math.round(p.reverb_decay)}|${this.ctx.sampleRate}`;
    if (!p.reverb_on || key === this.irKey) return;
    this.irKey = key;
    clearTimeout(this.hallTimer);
    await new Promise((go) => (this.hallTimer = setTimeout(go, this.convolver ? 120 : 0)));
    if (this.irKey !== key) return;
    try {
      const pcm = await planar(`/api/ir?id=${encodeURIComponent(p.ir_id)}&sr=${this.ctx.sampleRate}&decay=${Math.round(p.reverb_decay)}`);
      if (this.irKey !== key) return;
      const node = new ConvolverNode(this.ctx, { disableNormalization: true, buffer: this.toBuffer(pcm) });
      const level = new GainNode(this.ctx, { gain: 0 }), now = this.ctx.currentTime;
      this.pre.connect(node, 1).connect(level).connect(this.post, 0, 0);
      level.gain.setValueAtTime(0, now); level.gain.linearRampToValueAtTime(1, now + 0.06);
      const old = this.convolver;
      if (old) {
        old.level.gain.setValueAtTime(1, now); old.level.gain.linearRampToValueAtTime(0, now + 0.06);
        setTimeout(() => { this.pre.disconnect(old.node); old.level.disconnect(); }, 200);
      }
      this.convolver = { node, level };
    } catch (error) { this.irKey = ""; throw error; }
  }

  async loadStretch() {
    const key = this.stretchKey;
    if (!key || (this.stretched && this.stretched.key === key)) return;
    clearTimeout(this.stretchTimer);
    await new Promise((go) => (this.stretchTimer = setTimeout(go, 350)));
    if (this.stretchKey !== key) return;
    this.onbusy(true);
    try {
      const pcm = await planar(`/api/tracks/${this.track.id}/pcm?speed=${this.params.speed.toFixed(2)}&pitch=${this.params.pitch}`);
      if (this.stretchKey !== key) return;
      const before = this.playKey();
      this.stretched = { key, buffer: this.toBuffer(pcm) };
      if (this.playKey() !== before) this.retime(before);
    } finally { this.onbusy(false); }
  }

  // Что именно играет сейчас: оригинал, плёнка с другой скоростью или готовый растянутый звук
  plan() {
    if (this.ab === "B" && this.needsStretch && this.stretched && this.stretched.key === this.stretchKey)
      return { buffer: this.stretched.buffer, rate: 1, advance: this.speed };
    if (this.ab === "B" && !this.needsStretch) return { buffer: this.buffer, rate: this.speed, advance: this.speed };
    return { buffer: this.buffer, rate: 1, advance: 1 };
  }
  playKey() { if (!this.track) return ""; const p = this.plan(); return `${p.buffer === this.buffer ? "o" : this.stretchKey}|${p.rate}`; }

  get position() {
    if (!this.playing) return this.pos;
    return Math.min(this.track.duration, this.pos + (this.ctx.currentTime - this.startedAt) * this.advance);
  }

  async play() {
    if (!this.track || this.playing) return;
    await this.ctx.resume();
    if (this.pos >= this.track.duration - 0.05) this.pos = 0;
    this.startSource();
    this.playing = true;
  }

  startSource() {
    const plan = this.plan(), ctx = this.ctx;
    const node = new AudioBufferSourceNode(ctx, { buffer: plan.buffer, playbackRate: plan.rate });
    const level = new GainNode(ctx, { gain: 0 });
    node.connect(level).connect(this.input);
    level.gain.setValueAtTime(0, ctx.currentTime); level.gain.linearRampToValueAtTime(1, ctx.currentTime + 0.012);
    node.start(0, plan.buffer === this.buffer ? this.pos : this.pos / plan.advance);
    node.onended = () => { if (this.source && this.source.node === node) { this.source = null; this.playing = false; this.pos = 0; this.onend(); } };
    this.source = { node, level }; this.startedAt = ctx.currentTime; this.advance = plan.advance;
  }

  dropSource() {
    if (!this.source) return;
    const { node, level } = this.source, now = this.ctx.currentTime;
    this.source = null;
    level.gain.setValueAtTime(1, now); level.gain.linearRampToValueAtTime(0, now + 0.012);
    node.stop(now + 0.02);
  }

  pause() { if (this.playing) { this.pos = this.position; this.dropSource(); this.playing = false; } }
  stop() { this.pause(); this.pos = 0; }
  seek(seconds) {
    const at = Math.min(Math.max(0, seconds), this.track ? this.track.duration - 0.02 : 0);
    if (this.playing) { this.dropSource(); this.pos = at; this.startSource(); } else this.pos = at;
  }

  // Скорость или буфер поменялись: продолжить с того же места песни
  retime() {
    if (!this.playing) return;
    const plan = this.plan();
    this.pos = this.position;
    if (this.source && this.source.node.buffer === plan.buffer) {
      this.source.node.playbackRate.value = plan.rate; this.startedAt = this.ctx.currentTime; this.advance = plan.advance;
    } else { this.dropSource(); this.startSource(); }
  }

  setAB(side) {
    const before = this.playKey(), at = this.position;
    this.ab = side;
    if (this.playing && this.playKey() !== before) {
      this.pos = at; this.startedAt = this.ctx.currentTime;
      this.retime();
    }
    this.sendLevel();
  }
  setVolume(v) { this.volume = v; if (this.master) this.master.gain.setTargetAtTime(v, this.ctx.currentTime, 0.02); }
}
