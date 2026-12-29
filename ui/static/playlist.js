// Список песен: добавить много файлов, слушать любой и обработать все одной настройкой.
const TYPES = /\.(mp3|wav|flac|mp4|mkv)$/i;
const TOGETHER = 3; // сколько песен считать одновременно; длинные сервер придержит сам
const clock = (s) => (s ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}` : "");
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

function left(seconds) {
  if (seconds < 55) return `около ${Math.max(10, Math.ceil(seconds / 10) * 10)} секунд`;
  return `около ${Math.max(1, Math.round(seconds / 60))} мин`;
}

// Файлы из перетащенного: папки раскрываются вместе с вложенными
export async function droppedFiles(transfer) {
  const entries = [...transfer.items].map((i) => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
  if (!entries.length) return [...transfer.files];
  const files = [];
  async function walk(entry) {
    if (entry.isFile) { files.push(await new Promise((ok, no) => entry.file(ok, no))); return; }
    const reader = entry.createReader(), inside = [];
    for (;;) {
      const part = await new Promise((ok, no) => reader.readEntries(ok, no));
      if (!part.length) break;
      inside.push(...part);
    }
    inside.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    for (const e of inside) await walk(e);
  }
  for (const e of entries) await walk(e);
  return files;
}

/** host: api, json, make, choose(), open(item, read), order(), say */
export class Playlist {
  constructor(box, host) {
    this.box = box; this.host = host;
    this.items = []; this.current = null; this.running = false; this.stopping = false;
    this.status = "";
    const { make } = host;
    this.count = make("h2", "", "");
    this.clearButton = make("button", "quiet", "Очистить", () => this.clear());
    this.rows = make("div", "songs", ""); this.rows.setAttribute("role", "list");
    this.order = make("p", "order", "");
    this.note = make("p", "", ""); this.note.setAttribute("role", "status");
    this.go = make("button", "key main", "", () => { if (this.running) this.stop(); else this.run(); });
    this.hint = make("p", "hint", "Перетащите сюда песни, видео MP4 и MKV или целую папку. Из видео берётся только звук. Можно выбрать сразу много файлов кнопкой «Добавить».");
    const head = make("header", "", ""), foot = make("footer", "", "");
    head.append(this.count, make("button", "keep", "Добавить", () => host.choose()), this.clearButton);
    foot.append(this.order, this.note, this.go);
    box.append(head, this.rows, foot);
  }

  /** sources: File со страницы или {token, name, seconds, key} из системного окна выбора */
  async add(sources) {
    const fresh = sources.filter((s) => TYPES.test(s.name)).map((s) => (s instanceof File
      ? { name: s.name, file: s, key: `${s.name}|${s.size}|${s.lastModified}`, seconds: 0 } : { ...s }));
    if (!fresh.length) { if (sources.length) throw new Error("Нужны файлы MP3, WAV, FLAC, MP4 или MKV."); return; }
    const known = [...this.items], added = [];
    for (const item of fresh) {
      if ([...known, ...added].some((i) => i.key === item.key)) continue;
      added.push(Object.assign(item, { state: "wait", text: "Ждёт", progress: 0, stamp: "" }));
    }
    const first = added[0] || known.find((i) => i.key === fresh[0].key);
    this.items.push(...added);
    added.forEach((item) => this.build(item));
    this.status = "";
    this.refresh();
    this.measure(added);
    if (!known.length || fresh.length === 1) await this.open(first);
    else this.host.say(added.length ? `Добавлено песен: ${added.length}` : "Эти песни уже в списке");
  }

  /** Длина файлов со страницы: её читает сам браузер по заголовку */
  async measure(items) {
    for (const item of items) {
      if (item.seconds || !item.file) continue;
      const url = URL.createObjectURL(item.file), probe = new Audio();
      probe.preload = "metadata";
      item.seconds = await new Promise((ok) => {
        probe.onloadedmetadata = () => ok(Number.isFinite(probe.duration) ? probe.duration : 0);
        probe.onerror = () => ok(0); setTimeout(() => ok(0), 3000);
        probe.src = url;
      });
      URL.revokeObjectURL(url);
      this.draw(item);
    }
  }

  build(item) {
    const { make } = this.host;
    const row = make("div", "song", ""), pick = make("button", "pick", "", () => this.open(item));
    row.setAttribute("role", "listitem");
    const name = make("b", "", item.name.replace(/\.[^.]+$/, "")), bar = document.createElement("progress");
    name.title = item.name; bar.max = 1;
    item.el = { row, pick, bar, time: make("span", "", ""), text: make("small", "", "") };
    const remove = make("button", "remove", "×", () => this.remove(item));
    remove.title = "Убрать из списка"; remove.setAttribute("aria-label", `Убрать «${item.name}» из списка`);
    item.el.remove = remove;
    pick.append(name, item.el.time, item.el.text, bar);
    row.append(pick, remove);
    this.rows.append(row);
    this.draw(item);
  }

  draw(item) {
    const { row, pick, bar, time, text, remove } = item.el;
    row.className = `song ${item.state}${item === this.current ? " current" : ""}`;
    pick.setAttribute("aria-current", item === this.current);
    time.textContent = clock(item.seconds); text.textContent = text.title = item.text;
    bar.hidden = item.state !== "run"; bar.value = item.progress;
    remove.disabled = item.state === "run";
  }

  /** Подписи внизу: чем и во что будут обработаны песни */
  refresh() {
    const { params, format, copy_tags, label, title } = this.job || this.host.order();
    this.stamp = JSON.stringify([params, format, copy_tags]);
    this.count.textContent = this.items.length ? `Песни: ${this.items.length}` : "Песни";
    if (this.items.length) this.hint.remove(); else this.rows.append(this.hint);
    this.order.replaceChildren(`Настройка: ${label}`, document.createElement("br"), `Качество: ${title}`);
    this.note.textContent = this.status;
    const todo = this.items.filter((i) => !this.ready(i)).length, failed = this.items.filter((i) => i.state === "bad").length;
    this.go.disabled = this.stopping || (!this.running && !todo);
    this.go.textContent = this.stopping ? "Заканчиваю начатое" : this.running ? "Остановить"
      : !this.items.length ? "Обработать все" : !todo ? "Всё готово" : todo === failed ? "Попробовать ещё раз" : todo < this.items.length ? `Обработать ещё ${todo}` : "Обработать все";
    this.clearButton.disabled = this.running || !this.items.length;
  }
  ready(item) { return item.state === "done" && item.stamp === this.stamp; }

  async open(item) {
    if (!item) return;
    if (this.opening) { this.next = item; return; } // быстрые щелчки: откроется последняя
    this.opening = true;
    try {
      const { api, json } = this.host;
      const read = () => (item.token ? api(`/api/files/${item.token}/open`, json({})) : api(`/api/tracks?name=${encodeURIComponent(item.name)}`, { body: item.file }));
      const before = this.current;
      const error = await this.host.open(item, read);
      if (error) { if (item.state !== "run") this.mark(item, "bad", error); } else if (this.items.includes(item)) this.current = item;
      if (before && before.el) this.draw(before);
      this.draw(item);
    } finally { this.opening = false; }
    const next = this.next; this.next = null;
    if (next && next !== item) await this.open(next);
  }

  remove(item) {
    this.items = this.items.filter((i) => i !== item);
    if (item === this.current) this.current = null; // песня остаётся открытой, но уже без списка
    item.el.row.remove();
    this.refresh();
  }
  clear() {
    this.items.forEach((i) => i.el.row.remove());
    this.items = []; this.current = null; this.status = "";
    this.refresh();
  }

  mark(item, state, text, progress = 0) { Object.assign(item, { state, text, progress }); this.draw(item); }
  /** Открытую песню сохранили обычной кнопкой: отметить её и в списке */
  saved(order) {
    if (!this.current) return;
    this.current.stamp = JSON.stringify([order.params, order.format, order.copy_tags]);
    this.mark(this.current, "done", `Готово: ${order.label}, ${order.title}`);
    this.refresh();
  }

  stop() { this.stopping = true; this.refresh(); }
  async run() {
    this.job = this.host.order(); // настройка на весь заход, даже если ручки потом покрутят
    this.running = true; this.refresh();
    const stamp = this.stamp, queue = this.items.filter((i) => !this.ready(i));
    const total = queue.length, started = performance.now();
    let done = 0, bad = 0;
    queue.forEach((i) => this.mark(i, "wait", "Ждёт"));
    const progress = () => {
      const passed = (performance.now() - started) / 1000, finished = done + bad;
      const ahead = queue.filter((i) => this.items.includes(i)).length;
      const partly = this.items.reduce((sum, i) => sum + (i.state === "run" ? i.progress : 0), 0);
      const active = this.items.filter((i) => i.state === "run").length;
      const rest = (passed / (finished + partly)) * (ahead + active - partly);
      this.status = `Готово ${done} из ${total}` + (passed > 4 && Number.isFinite(rest) && ahead + active ? `, осталось ${left(rest)}` : "");
      this.note.textContent = this.status;
    };
    const worker = async () => {
      while (queue.length && !this.stopping) {
        const item = queue.shift();
        if (!this.items.includes(item)) continue;
        try { await this.export(item, progress); item.stamp = stamp; done++; } catch (error) { bad++; this.mark(item, "bad", error.message || String(error)); }
        progress();
      }
    };
    await Promise.all(Array.from({ length: TOGETHER }, worker));
    const stopped = this.stopping;
    this.job = null; this.running = this.stopping = false;
    this.status = `${stopped ? "Остановлено. " : ""}Готово ${done} из ${total}${bad ? `, не получилось: ${bad}` : ""}`;
    this.refresh();
  }

  async export(item, progress) {
    const { api, json } = this.host, { params, format, copy_tags, label, title } = this.job;
    this.mark(item, "run", "Начинаю");
    const token = item.token || (await api(`/api/files?name=${encodeURIComponent(item.name)}`, { body: item.file })).token;
    const { job } = await api(`/api/files/${token}/export`, json({ params, format, copy_tags, label }));
    for (;;) {
      await wait(300);
      const res = await fetch(`/api/jobs/${job}`), state = await res.json();
      if (!res.ok || state.state === "error") throw new Error(state.text || state.detail);
      if (state.state === "done") { this.mark(item, "done", `Готово: ${label}, ${title}`); return; }
      this.mark(item, "run", state.progress ? "Обрабатывается" : state.text, state.progress);
      progress();
    }
  }
}
