import { Engine } from "/static/engine.js";
import { Playlist, droppedFiles } from "/static/playlist.js";

const $ = (id) => document.getElementById(id);
const num = (v, digits = 0) => v.toFixed(digits).replace(".", ",").replace("-", "−");
const signed = (v, digits = 1) => (v > 0 ? "+" : "") + num(v, digits);
const time = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

const GROUPS = [
  { title: "Срез инфраниза", on: "hpf_on", knobs: [["hpf_freq", "Ниже", (v) => `${num(v)} Гц`]] },
  { title: "Бас", on: "bass_on", knobs: [["bass_freq", "Частота", (v) => `${num(v)} Гц`], ["bass_gain", "Подъём", (v) => `${signed(v)} дБ`]] },
  { title: "Удар", on: "punch_on", knobs: [["punch_freq", "Частота", (v) => `${num(v)} Гц`], ["punch_gain", "Подъём", (v) => `${signed(v)} дБ`], ["punch_q", "Узость", (v) => num(v, 1)]] },
  { title: "Верх", knobs: [["treble_gain", "Высокие", (v) => `${signed(v)} дБ`]] },
  { title: "Стерео", on: "width_on", knobs: [["width", "Ширина", (v) => `${num(v)} %`], ["mono_below", "Бас в центре", (v) => `до ${num(v)} Гц`]] },
  { title: "Зал", on: "reverb_on", extra: "hall", knobs: [["reverb_mix", "Сила", (v) => `${num(v)} %`], ["reverb_decay", "Длина хвоста", (v) => `${num(v)} %`], ["reverb_predelay", "Задержка", (v) => `${num(v)} мс`], ["reverb_lowcut", "Без баса", (v) => `до ${num(v)} Гц`]] },
  { title: "Темп", on: "tempo_on", extra: "tempo", knobs: [["speed", "Скорость", (v) => `${num(v * 100)} %`], ["pitch", "Тон", (v) => `${signed(v)} пт`]] },
  { title: "Выход", knobs: [["gain", "Уровень", (v) => `${signed(v)} дБ`], ["loudness_max", "Не громче", (v) => `${num(v, 1)} LUFS`], ["ceiling", "Потолок", (v) => `${num(v, 1)} дБ`]] },
];

const config = await (await fetch("/api/config")).json();
const engine = new Engine(config);
const knobs = {}, switches = {};
let params = { ...config.presets["Carrozzeria Hall"] };
const DRAFT = config.draft_name, mine = config.mine;
let preset = "Carrozzeria Hall", track = null, info = null, analysisTimer = 0, exporting = false;

async function api(url, options = {}) {
  const res = await fetch(url, { method: "POST", ...options, headers: { "X-Studio": "1", ...(options.headers || {}) } });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Программа не ответила. Перезапустите программу.");
  return data;
}
const json = (body) => ({ body: JSON.stringify(body), headers: { "Content-Type": "application/json" } });
function say(text, error = false) { $("status").textContent = text; $("status").classList.toggle("error", error); }
const fail = (error) => say(error.message || String(error), true);

/* ---------- ручки ---------- */
const ARC = 270, R = 28;
const polar = (deg, r) => { const a = ((deg - 90) * Math.PI) / 180; return [36 + r * Math.cos(a), 36 + r * Math.sin(a)]; };
function arc(from, to) {
  if (to - from < 0.5) return "";
  const [x1, y1] = polar(from, R), [x2, y2] = polar(to, R);
  return `M${x1.toFixed(2)} ${y1.toFixed(2)}A${R} ${R} 0 ${to - from > 180 ? 1 : 0} 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
}

function makeKnob(key, label, format) {
  const [min, max, step] = config.ranges[key];
  const el = document.createElement("div");
  el.className = "knob"; el.tabIndex = 0;
  el.setAttribute("role", "slider"); el.setAttribute("aria-label", label);
  el.setAttribute("aria-valuemin", min); el.setAttribute("aria-valuemax", max);
  el.title = "Тяните вверх или вниз, крутите колесо. Двойной щелчок вернёт значение пресета";
  el.innerHTML = `<span class="label">${label}</span><svg viewBox="0 0 72 66" aria-hidden="true"><path class="track" d="${arc(-ARC / 2, ARC / 2)}"/><path class="value"/><circle class="cap" cx="36" cy="36" r="20"/><line class="hand"/></svg><output></output>`;
  const value = el.querySelector(".value"), hand = el.querySelector(".hand"), out = el.querySelector("output");
  const zero = min < 0 && max > 0 ? -min / (max - min) : 0;
  const snap = (v) => Math.min(max, Math.max(min, +(Math.round((v - min) / step) * step + min).toFixed(4)));
  const change = (v) => { v = snap(v); if (v !== params[key]) setParam(key, v); };
  let start = null;
  el.addEventListener("pointerdown", (e) => { if (e.button) return; el.setPointerCapture(e.pointerId); start = { y: e.clientY, x: e.clientX, v: params[key] }; el.focus({ preventScroll: true }); });
  el.addEventListener("pointermove", (e) => {
    if (!start) return;
    const moved = start.y - e.clientY + (e.clientX - start.x) * 0.5;
    change(start.v + (moved / (e.shiftKey ? 700 : 170)) * (max - min));
  });
  const drop = () => { start = null; };
  el.addEventListener("pointerup", drop); el.addEventListener("pointercancel", drop);
  el.addEventListener("dblclick", () => change((sound(preset) || config.presets["Carrozzeria Hall"])[key]));
  let turned = 0;
  el.addEventListener("wheel", (e) => {
    e.preventDefault();
    // на Mac Shift делает прокрутку боковой, а «естественное» направление переворачивает её
    const d = (e.deltaY || e.deltaX) * (e.webkitDirectionInvertedFromDevice ? -1 : 1);
    turned = turned * d < 0 ? d : turned + d;
    if (Math.abs(turned) < 20) return; // тачпад шлёт десятки мелких движений: копим их до одного шага
    const big = Math.max(step, Math.round((max - min) / 60 / step) * step);
    change(params[key] + (turned < 0 ? 1 : -1) * (e.shiftKey ? step : big)); turned = 0;
  }, { passive: false });
  el.addEventListener("keydown", (e) => {
    const big = Math.max(step, (max - min) / 10);
    const go = { ArrowUp: step, ArrowRight: step, ArrowDown: -step, ArrowLeft: -step, PageUp: big, PageDown: -big }[e.key];
    if (go) change(params[key] + go); else if (e.key === "Home") change(min); else if (e.key === "End") change(max); else return;
    e.preventDefault();
  });
  const draw = () => {
    const v = params[key], share = (v - min) / (max - min), a = -ARC / 2;
    value.setAttribute("d", arc(a + Math.min(share, zero) * ARC, a + Math.max(share, zero) * ARC));
    const [x1, y1] = polar(a + share * ARC, 9), [x2, y2] = polar(a + share * ARC, 17);
    hand.setAttribute("x1", x1); hand.setAttribute("y1", y1); hand.setAttribute("x2", x2); hand.setAttribute("y2", y2);
    out.textContent = format(v); el.setAttribute("aria-valuenow", v); el.setAttribute("aria-valuetext", format(v));
  };
  knobs[key] = { el, draw };
  return el;
}

function buildControls() {
  for (const g of GROUPS) {
    const box = document.createElement("div");
    box.className = "group";
    const head = document.createElement("header"), h = document.createElement("h2");
    if (g.on) {
      const s = Object.assign(document.createElement("input"), { type: "checkbox", className: "switch" });
      s.setAttribute("aria-label", `${g.title}: включить`);
      s.addEventListener("change", () => setParam(g.on, s.checked));
      head.append(s); switches[g.on] = { s, box };
    }
    h.textContent = g.title; head.append(h);
    if (g.extra) head.append(g.extra === "hall" ? hallPicker() : tempoPicker());
    const row = document.createElement("div");
    row.className = "knobs";
    for (const k of g.knobs) row.append(makeKnob(...k));
    box.append(head, row); $("controls").append(box);
  }
}

let hallSelect, tempoSelect;
function hallPicker() {
  const box = document.createElement("div"); box.className = "extra";
  hallSelect = document.createElement("select"); hallSelect.setAttribute("aria-label", "Какой зал");
  hallSelect.addEventListener("change", () => setParam("ir_id", hallSelect.value));
  const input = Object.assign(document.createElement("input"), { type: "file", accept: ".wav", hidden: true });
  const add = Object.assign(document.createElement("button"), { type: "button", className: "link", textContent: "Свой WAV" });
  add.title = "Загрузить импульсный отклик (запись «дыхания» помещения) в формате WAV";
  add.addEventListener("click", async () => {
    if (!desktop()) { input.click(); return; }
    try { const res = await ask(desktop().pick_hall()); if (res) useHall(res, res.name); } catch (error) { fail(error); }
  });
  input.addEventListener("change", async () => {
    const file = input.files[0]; input.value = "";
    if (file) await addHall(file);
  });
  box.append(hallSelect, add, input); fillHalls();
  return box;
}
async function addHall(file) {
  try {
    const res = await api(`/api/ir?name=${encodeURIComponent(file.name)}`, { body: file });
    useHall(res, file.name);
  } catch (error) { fail(error); }
}
function useHall(res, name) {
  config.irs = res.irs; fillHalls(); setParam("ir_id", res.id);
  say(`Добавлен зал «${name}»`);
}
function fillHalls() { hallSelect.replaceChildren(...config.irs.map((i) => new Option(i.title, i.id))); hallSelect.value = params.ir_id; }
function tempoPicker() {
  const box = document.createElement("div"); box.className = "extra";
  tempoSelect = document.createElement("select"); tempoSelect.setAttribute("aria-label", "Как менять темп");
  tempoSelect.append(new Option("Как плёнка", "tape"), new Option("Темп и тон отдельно", "stretch"));
  tempoSelect.addEventListener("change", () => setParam("tempo_mode", tempoSelect.value));
  box.append(tempoSelect);
  return box;
}

/* ---------- параметры и пресеты ---------- */
function setParam(key, value) {
  params = { ...params, [key]: value };
  const same = Object.entries({ ...config.presets, ...mine.saved }).find(([, p]) => Object.keys(p).every((k) => p[k] === params[k]));
  if (!same) keepDraft();
  apply(same ? same[0] : DRAFT);
}
// Готовая настройка, сохранённая под именем или «Своя» — последнее положение ручек
const sound = (name) => config.presets[name] || mine.saved[name] || (name === DRAFT ? mine.draft : null);
function choosePreset(name) {
  if (!sound(name)) return;
  params = { ...sound(name) }; apply(name);
}
let draftTimer = 0;
function keepDraft() {
  mine.draft = params;
  clearTimeout(draftTimer);
  draftTimer = setTimeout(() => api("/api/presets/draft", json(mine.draft)).catch(fail), 400);
}
let shownPreset = preset;
function apply(name) {
  shownPreset = name;
  if (name !== DRAFT) preset = name; // двойной щелчок по ручке вернёт значение отсюда
  drawControls();
  engine.setParams(params).catch(fail);
  requestAnalysis();
}
function drawControls() {
  for (const k in knobs) knobs[k].draw();
  for (const k in switches) { switches[k].s.checked = params[k]; switches[k].box.classList.toggle("off", !params[k]); }
  hallSelect.value = params.ir_id; tempoSelect.value = params.tempo_mode;
  const tape = params.tempo_mode === "tape";
  knobs.pitch.el.hidden = tape;
  document.querySelectorAll("#presets button").forEach((b) => { b.setAttribute("aria-pressed", b.dataset.name === shownPreset); b.disabled = !sound(b.dataset.name); });
  drawMine(); playlist.refresh();
}

/* ---------- свои настройки ---------- */
let naming = false, mineShown = "";
function make(tag, className, text, click) {
  const el = Object.assign(document.createElement(tag), { className, textContent: text });
  if (click) { el.type = "button"; el.addEventListener("click", click); }
  return el;
}
function drawMine(force = false) {
  if (shownPreset !== DRAFT) naming = false;
  const names = Object.keys(mine.saved), state = JSON.stringify([names, shownPreset, naming]);
  if (state === mineShown && !force) return; // пока крутят ручку, строку не перерисовываем
  mineShown = state;
  const row = names.map((name) => {
    const box = make("span", `own${name === shownPreset ? " on" : ""}`, "");
    const pick = make("button", "pick", name, () => choosePreset(name));
    pick.setAttribute("aria-pressed", name === shownPreset);
    const remove = make("button", "remove", "×", () => {
      if (remove.classList.contains("sure")) { removeMine(name); return; }
      remove.classList.add("sure"); remove.textContent = "Удалить?";
      setTimeout(() => { remove.classList.remove("sure"); remove.textContent = "×"; }, 3000);
    });
    remove.title = `Удалить «${name}»`; remove.setAttribute("aria-label", remove.title);
    box.append(pick, remove);
    return box;
  });
  if (row.length) row.unshift(make("span", "", "Мои:"));
  if (naming) row.push(nameForm());
  else if (shownPreset === DRAFT) row.push(make("button", "keep", "Сохранить как…", () => { naming = true; drawMine(); $("mine").querySelector("input").select(); }));
  else if (!row.length) row.push(make("span", "", "Покрутите ручки, и свой звук можно будет сохранить"));
  $("mine").replaceChildren(...row);
}
function nameForm() {
  const form = make("form", "", ""), input = make("input", "", ""), ok = make("button", "keep", "Сохранить");
  const taken = (name) => Object.keys(mine.saved).some((n) => n.toLowerCase() === name.trim().toLowerCase());
  let number = 1;
  while (taken(`Моя ${number}`)) number++;
  input.value = mine.saved[preset] ? preset : `Моя ${number}`;
  input.maxLength = config.name_length; input.setAttribute("aria-label", "Название настройки");
  const label = () => { ok.textContent = taken(input.value) ? "Заменить" : "Сохранить"; };
  input.addEventListener("input", label); label();
  input.addEventListener("keydown", (e) => { if (e.key === "Escape") { naming = false; drawMine(); } });
  form.addEventListener("submit", (e) => { e.preventDefault(); saveMine(input.value).catch(fail); });
  form.append(input, ok, make("button", "", "Отмена", () => { naming = false; drawMine(); }));
  return form;
}
async function saveMine(name) {
  const res = await api("/api/presets", json({ name, params }));
  mine.saved = res.saved; naming = false;
  shownPreset = preset = res.name; drawControls();
  say(`Настройка «${res.name}» сохранена`);
}
async function removeMine(name) {
  try {
    mine.saved = (await api(`/api/presets?name=${encodeURIComponent(name)}`, { method: "DELETE" })).saved;
    if (preset === name) preset = "Carrozzeria Hall";
    if (shownPreset === name) { shownPreset = DRAFT; keepDraft(); } // звук не меняется, просто теперь без имени
    drawControls(); say(`Настройка «${name}» удалена`);
  } catch (error) { fail(error); }
}

function requestAnalysis(delay = 300) {
  clearTimeout(analysisTimer);
  if (track) analysisTimer = setTimeout(analyse, delay);
}
async function analyse() {
  const forTrack = track;
  try {
    const res = await api(`/api/tracks/${forTrack.id}/analyze`, json(params));
    if (res.stale || forTrack !== track) return;
    info = res; engine.guard = res.guard_db; updateMatch();
    const guard = res.guard_db < -0.05 ? `защита убрала ${num(-res.guard_db, 1)} дБ` : "запас есть, защита не нужна";
    const limit = res.limiting_db > 0.05 ? `, лимитер прижимает пики до ${num(res.limiting_db, 1)} дБ` : "";
    say(`Громкость на выходе ${num(res.lufs, 1)} LUFS, в оригинале ${num(track.lufs, 1)}; ${guard}${limit}`);
  } catch (error) { fail(error); }
}
function updateMatch() {
  const diff = info && track && $("match").checked ? info.lufs - track.lufs : 0;
  engine.trim = { A: Math.min(0, diff), B: Math.min(0, -diff) };
  engine.sendLevel();
}

/* ---------- загрузка и транспорт ---------- */
// В отдельном окне программы файл выбирает сама система, в браузере — страница
const desktop = () => (window.pywebview && window.pywebview.api && window.pywebview.api.pick_audio ? window.pywebview.api : null);
async function ask(call) {
  const { result, error } = await call;
  if (error) throw new Error(error);
  return result;
}
async function chooseFile() {
  if (!desktop()) { $("file").click(); return; }
  try {
    await playlist.add(await ask(desktop().pick_audio()));
  } catch (error) { fail(error); }
}
const addFiles = (files) => playlist.add(files).catch(fail);
/** Открыть песню для прослушивания. Вернуть текст ошибки или пустую строку. */
async function openFile(file, read) {
  const old = track, wasPlaying = engine.playing;
  say(`Открываю «${file.name}»…`);
  $("open").disabled = true;
  try {
    const next = await read();
    track = next; info = null; $("screen").classList.remove("empty"); engine.guard = 0; engine.trim = { A: 0, B: 0 };
    engine.params = params;
    await engine.load(next);
    const title = [next.artist, next.title].filter(Boolean).join(" — ");
    $("name").textContent = title || next.name.replace(/\.[^.]+$/, "");
    const sound = [next.codec, next.bitrate ? `${Math.round(next.bitrate / 1000)} kbps` : ""].filter(Boolean).join(" ");
    $("meta").textContent = `${next.codec ? "Звук видео: " : ""}${sound ? `${sound}, ` : ""}${num(next.source_sr / 1000, 1)} кГц, пики ${signed(next.true_peak)} дБ`;
    if (!file.seconds) file.seconds = next.duration; // MKV браузер измерить не умеет
    $("play").disabled = $("save").disabled = false;
    $("wave").setAttribute("aria-valuemax", Math.round(next.duration));
    if (wasPlaying) await engine.play(); // переключили песню в списке — музыка не замолкает
    setPlaying(engine.playing); drawWave(); say("Считаю громкость…");
    requestAnalysis(0);
    return "";
  } catch (error) {
    if (!engine.buffer) track = old;
    setPlaying(engine.playing); fail(error);
    return error.message || String(error);
  }
  finally { $("open").disabled = false; }
}
function setPlaying(on) { $("play").classList.toggle("on", on); $("play").setAttribute("aria-label", on ? "Пауза" : "Играть"); }
async function toggle() {
  if (!track) return;
  if (engine.playing) engine.pause(); else await engine.play();
  setPlaying(engine.playing);
}
function side(which) {
  engine.setAB(which);
  meter.clipUntil = 0; meter.hold = [0, 0]; meter.skipUntil = performance.now() + 150;
  $("sideA").setAttribute("aria-checked", which === "A"); $("sideB").setAttribute("aria-checked", which === "B");
}

/* ---------- экспорт ---------- */
function showSaved(state) {
  const file = make("span", "file", `Сохранено: ${state.file}`);
  file.title = state.file;
  $("exportText").replaceChildren(file, `${num(state.size / 1048576, 1)} МБ, пик ${num(state.peak, 1)} дБ, перегруза нет`);
}
/** Что и как сохранять: одно и то же для одной песни и для списка */
function order() {
  const format = $("format").value;
  return { params, format, copy_tags: $("tags").checked, label: shownPreset, title: format === "FLAC" ? "FLAC" : format === "V0" ? "MP3 V0" : `MP3 ${format} kbps` };
}
async function save() {
  if (!track || exporting) return;
  exporting = true; $("save").disabled = true;
  const bar = $("progress"), text = $("exportText"), box = text.parentElement;
  bar.hidden = false; bar.value = 0; text.classList.remove("error"); box.classList.remove("done");
  const wanted = order(), song = track;
  try {
    const { job } = await api(`/api/tracks/${track.id}/export`, json(wanted));
    for (;;) {
      await new Promise((r) => setTimeout(r, 200));
      const res = await fetch(`/api/jobs/${job}`);
      const state = await res.json();
      if (!res.ok || state.state === "error") throw new Error(state.text || state.detail);
      bar.value = state.progress; text.textContent = state.text;
      if (state.state === "done") {
        showSaved(state); if (song === track) playlist.saved(wanted);
        box.classList.add("done");
        break;
      }
    }
  } catch (error) { text.textContent = error.message; text.classList.add("error"); }
  bar.hidden = true; exporting = false; $("save").disabled = false;
}

/* ---------- дисплей ---------- */
const css = getComputedStyle(document.documentElement);
const C = Object.fromEntries(["phosphor", "phosphor-dim", "phosphor-mid", "amber", "red"].map((k) => [k, css.getPropertyValue(`--${k}`).trim()]));
let unit = 1; // во сколько раз окно крупнее обычного, см. --u в style.css
const readUnit = () => { unit = parseFloat(css.getPropertyValue("--u")) || 1; };
readUnit(); addEventListener("resize", readUnit);
function surface(canvas) {
  const ratio = (devicePixelRatio || 1) * unit, w = canvas.clientWidth / unit, h = canvas.clientHeight / unit;
  if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(h * ratio)) { canvas.width = Math.round(w * ratio); canvas.height = Math.round(h * ratio); }
  const g = canvas.getContext("2d"); g.setTransform(ratio, 0, 0, ratio, 0, 0); g.clearRect(0, 0, w, h);
  g.font = "13px Bahnschrift, 'DIN Alternate', 'Segoe UI', sans-serif";
  return { g, w, h };
}

const BANDS = 30, LOW = 25, HIGH = 16000, ROWS = 20;
const edge = (i) => LOW * (HIGH / LOW) ** (i / BANDS);
const levels = new Float32Array(BANDS), holds = new Float32Array(BANDS);
let bins = null;
function drawSpectrum() {
  const { g, w, h } = surface($("spectrum")), base = h - 20, cell = w / BANDS, row = base / ROWS;
  const node = engine.analyser;
  if (node) {
    if (!bins || bins.length !== node.frequencyBinCount) bins = new Float32Array(node.frequencyBinCount);
    node.getFloatFrequencyData(bins);
  }
  const hz = node ? engine.ctx.sampleRate / node.fftSize : 1;
  for (let i = 0; i < BANDS; i++) {
    let power = 0;
    if (node) {
      const from = edge(i) / hz, to = edge(i + 1) / hz;
      if (to - from < 1.5) { const mid = (from + to) / 2, a = Math.floor(mid), t = mid - a; power = 10 ** ((bins[a] * (1 - t) + bins[a + 1] * t) / 10); }
      else for (let b = Math.floor(from); b < to; b++) power += 10 ** (bins[b] / 10);
    }
    const db = 10 * Math.log10(power + 1e-12);
    const goal = Math.min(1, Math.max(0, (db + 62) / 50));
    levels[i] = goal > levels[i] ? goal : Math.max(goal, levels[i] - 0.03);
    holds[i] = Math.max(levels[i], holds[i] - 0.006);
    const lit = Math.round(levels[i] * ROWS), top = Math.round(holds[i] * ROWS);
    for (let r = 0; r < ROWS; r++) {
      g.fillStyle = r < lit ? C.phosphor : r === top - 1 && top > 0 ? C.amber : C["phosphor-dim"];
      g.fillRect(i * cell + 1.5, base - (r + 1) * row + 1, cell - 3, row - 2);
    }
  }
  g.fillStyle = C["phosphor-mid"]; g.textBaseline = "bottom";
  for (const [f, label] of [[35, "35 Гц"], [60, "60"], [125, "125"], [250, "250"], [500, "500"], [1000, "1к"], [2000, "2к"], [4000, "4к"], [8000, "8к"]]) {
    g.textAlign = "center"; g.fillText(label, (Math.log(f / LOW) / Math.log(HIGH / LOW)) * w, h);
  }
}

const meter = { v: [0, 0], hold: [0, 0], reduce: 0, clipUntil: 0, limitUntil: 0, skipUntil: 0 };
engine.onmeter = (m) => {
  const now = performance.now();
  for (let i = 0; i < 2; i++) { meter.v[i] = Math.max(m.peak[i], meter.v[i]); meter.hold[i] = Math.max(m.peak[i], meter.hold[i]); }
  meter.reduce = Math.min(meter.reduce, m.reduce);
  if (now < meter.skipUntil) return; // ещё доигрывает прежняя сторона A/B
  if (m.over) meter.clipUntil = now + 1500;
  if (m.reduce < -0.3 && engine.ab === "B") meter.limitUntil = now + 250;
};
function drawMeters() {
  const { g, w, h } = surface($("meters")), left = 20, span = w - left, cells = 32;
  const [first, step, scale] = h < 74 ? [1, 21, 52] : [4, 26, 66]; // на маленьком экране полоски ближе
  const at = (db) => Math.min(1, Math.max(0, (db + 36) / 36));
  g.textBaseline = "middle"; g.textAlign = "left";
  ["Л", "П"].forEach((name, i) => {
    const y = first + i * step, db = 20 * Math.log10(meter.v[i] + 1e-6), hold = 20 * Math.log10(meter.hold[i] + 1e-6);
    g.fillStyle = C["phosphor-mid"]; g.fillText(name, 0, y + 9);
    for (let c = 0; c < cells; c++) {
      const share = (c + 1) / cells, on = share <= at(db) + 1e-3, held = Math.ceil(at(hold) * cells) - 1 === c && hold > -36;
      const hot = share > at(-3);
      g.fillStyle = on || held ? (hot ? C.amber : C.phosphor) : C["phosphor-dim"];
      g.fillRect(left + (c * span) / cells + 1, y, span / cells - 2, 18);
    }
    meter.v[i] *= 0.86; meter.hold[i] *= 0.992;
  });
  g.fillStyle = C["phosphor-mid"]; g.textAlign = "center";
  for (const db of [-30, -20, -10]) g.fillText(num(db), left + at(db) * span, scale);
  g.textAlign = "right"; g.fillText("0", w, scale);
  if (h >= 114) { g.textAlign = "left"; g.fillText("Лимитер прижимает, дБ", left, 91); }
  for (let c = 0; h >= 114 && c < cells; c++) {
    g.fillStyle = engine.ab === "B" && -meter.reduce > (c / cells) * 9 + 0.05 ? C.amber : C["phosphor-dim"];
    g.fillRect(left + (c * span) / cells + 1, 104, span / cells - 2, 10);
  }
  meter.reduce *= 0.88;
  const now = performance.now();
  $("clip").classList.toggle("on", now < meter.clipUntil); $("limit").classList.toggle("on", now < meter.limitUntil);
}

function drawWave() {
  const { g, w, h } = surface($("wave")), peaks = engine.peaks, share = track ? engine.position / track.duration : 0;
  const n = Math.floor(w / 4);
  for (let i = 0; i < n; i++) {
    let v = 0;
    if (peaks) for (let k = Math.floor((i / n) * peaks.length); k < Math.floor(((i + 1) / n) * peaks.length); k++) v = Math.max(v, peaks[k]);
    const tall = Math.max(2, v ** 1.6 * h);
    g.fillStyle = i / n < share ? (engine.ab === "B" ? C.amber : C.phosphor) : peaks ? "#24544d" : C["phosphor-dim"];
    g.fillRect(i * 4, (h - tall) / 2, 2.5, tall);
  }
  if (track) { g.fillStyle = "#fff"; g.fillRect(Math.min(w - 2, share * w), 0, 2, h); }
}

const SEG = ["M4 0h16l-3 3H7z", "M21 1v17l-3-2V4z", "M21 20v17l-3-3V22z", "M4 38h16l-3-3H7z", "M3 20v17l3-3V22z", "M3 1v17l3-2V4z", "M5 19l2-1.5h10l2 1.5-2 1.5H7z"];
const DIGIT = [0x3f, 0x06, 0x5b, 0x4f, 0x66, 0x6d, 0x7d, 0x07, 0x7f, 0x6f];
$("clock").innerHTML = [0, 1, 2, 3].map((i) => (i === 2 ? '<svg viewBox="0 0 6 38"><rect class="seg on" x="1" y="10" width="4" height="4"/><rect class="seg on" x="1" y="24" width="4" height="4"/></svg>' : "")
  + `<svg class="digit" viewBox="0 0 24 38">${SEG.map((d) => `<path class="seg" d="${d}"/>`).join("")}</svg>`).join("");
const digits = [...document.querySelectorAll(".digit")];
let shownTime = -1;
function drawClock() {
  const s = Math.floor(track ? engine.position : 0);
  if (s === shownTime) return;
  shownTime = s;
  const text = String(Math.floor(s / 60)).padStart(2, "0") + String(s % 60).padStart(2, "0");
  digits.forEach((d, i) => [...d.children].forEach((p, b) => p.classList.toggle("on", (DIGIT[+text[i]] >> b) & 1 && !(i === 0 && text[0] === "0"))));
  $("wave").setAttribute("aria-valuenow", s); $("wave").setAttribute("aria-valuetext", time(s));
}
function frame() { drawSpectrum(); drawMeters(); drawWave(); drawClock(); requestAnimationFrame(frame); }

/* ---------- события ---------- */
const playlist = new Playlist($("list"), { api, json, make, say, fail, order, choose: chooseFile, open: openFile });
buildControls();
[...Object.keys(config.presets), DRAFT].forEach((name, i) => {
  const b = document.createElement("button");
  b.type = "button"; b.dataset.name = name; b.title = name === DRAFT ? `Последнее положение ручек. Клавиша ${i + 1}` : `Клавиша ${i + 1}`;
  b.innerHTML = `<b>${i + 1}</b>`; b.append(name);
  b.addEventListener("click", () => choosePreset(name));
  $("presets").append(b);
});
$("version").textContent = `Версия ${config.version}`; $("updates").href = config.updates; $("exportText").textContent = config.place;
const FORMAT_TITLES = { V0: "MP3 V0, переменный", FLAC: "FLAC, без потерь" };
$("format").append(...config.formats.map((f) => new Option(FORMAT_TITLES[f] || `MP3 ${f} kbps`, f)));
$("format").addEventListener("change", (e) => { $("save").textContent = `Сохранить ${e.target.value === "FLAC" ? "FLAC" : "MP3"}`; playlist.refresh(); });
$("tags").addEventListener("change", () => playlist.refresh());
$("open").addEventListener("click", chooseFile);
$("file").addEventListener("change", (e) => { const files = [...e.target.files]; e.target.value = ""; addFiles(files); });
$("play").addEventListener("click", () => toggle().catch(fail));
$("sideA").addEventListener("click", () => side("A"));
$("sideB").addEventListener("click", () => side("B"));
$("match").addEventListener("change", updateMatch);
$("volume").addEventListener("input", (e) => engine.setVolume(+e.target.value));
$("save").addEventListener("click", save);
$("folder").addEventListener("click", () => api("/api/open-output").catch((e) => { $("exportText").textContent = e.message; }));
engine.onend = () => setPlaying(false);
engine.onbusy = (busy) => { if (busy) say("Готовлю новый темп…"); else requestAnalysis(0); };

const wave = $("wave");
const seekTo = (e) => { if (track) { const r = wave.getBoundingClientRect(); engine.seek(((e.clientX - r.left) / r.width) * track.duration); } };
wave.addEventListener("pointerdown", (e) => { wave.setPointerCapture(e.pointerId); seekTo(e); });
wave.addEventListener("pointermove", (e) => { if (e.buttons & 1) seekTo(e); });
wave.addEventListener("keydown", (e) => { const d = { ArrowRight: 5, ArrowLeft: -5 }[e.key]; if (d && track) { engine.seek(engine.position + d); e.preventDefault(); } });

addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.altKey || e.metaKey || e.target.matches("select, input:not([type=checkbox])")) return;
  if (e.code === "Space" && !e.target.matches("button, input")) { e.preventDefault(); toggle().catch(fail); }
  else if (e.code === "KeyA") side("A");
  else if (e.code === "KeyB") side("B");
  else if (/^Digit[1-6]$/.test(e.code)) choosePreset([...Object.keys(config.presets), DRAFT][+e.code[5] - 1]);
});
let depth = 0;
addEventListener("dragenter", (e) => { e.preventDefault(); depth++; $("drop").hidden = false; });
addEventListener("dragleave", () => { if (--depth <= 0) { depth = 0; $("drop").hidden = true; } });
addEventListener("dragover", (e) => e.preventDefault());
addEventListener("drop", (e) => { e.preventDefault(); depth = 0; $("drop").hidden = true; droppedFiles(e.dataTransfer).then(addFiles, fail); });

drawControls();
engine.params = params;
say(config.ffmpeg.found ? "MP3 пишет FFmpeg" : "MP3 пишет встроенный кодировщик LAME, FFmpeg не обязателен");
requestAnimationFrame(frame);
window.studio = { engine, showSaved, playlist, addFiles, get params() { return params; }, get track() { return track; }, get info() { return info; } };
