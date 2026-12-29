// Прогоняет обработчики живого звука (worklet.js) на входном файле.
// Вызов: node parity.mjs worklet.js config.json input.f32 wet.f32 output.f32 [--send]
import { readFileSync, writeFileSync } from "node:fs";

const [, , worklet, configPath, inputPath, wetPath, outputPath] = process.argv;
const cfg = JSON.parse(readFileSync(configPath, "utf8"));
const registry = {};
globalThis.sampleRate = cfg.sr;
globalThis.AudioWorkletProcessor = class { constructor() { this.port = { postMessage() {}, onmessage: null }; } };
globalThis.registerProcessor = (name, cls) => { registry[name] = cls; };
(0, eval)(readFileSync(worklet, "utf8"));

const read = (path) => { const b = readFileSync(path); const f = new Float32Array(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength)); return [f.subarray(0, f.length / 2), f.subarray(f.length / 2)]; };
const block = () => [new Float32Array(128), new Float32Array(128)];
const x = read(inputPath), frames = x[0].length;
const pre = new registry["studio-pre"]();
pre.port.onmessage({ data: { ...cfg.pre, snap: true } });
const dry = [new Float32Array(frames), new Float32Array(frames)], send = [new Float32Array(frames), new Float32Array(frames)];
for (let at = 0; at + 128 <= frames; at += 128) {
  const out = [block(), block()];
  pre.process([x.map((c) => c.subarray(at, at + 128))], out);
  for (let ch = 0; ch < 2; ch++) { dry[ch].set(out[0][ch], at); send[ch].set(out[1][ch], at); }
}
const save = (path, [l, r]) => writeFileSync(path, Buffer.concat([l, r].map((c) => Buffer.from(c.buffer, c.byteOffset, c.byteLength))));
if (process.argv.includes("--send")) save(outputPath, send);
else {
  const wet = read(wetPath), post = new registry["studio-post"]({ processorOptions: { limiter: cfg.limiter } });
  post.port.onmessage({ data: { ...cfg.post, snap: true } });
  const result = [new Float32Array(frames), new Float32Array(frames)];
  for (let at = 0; at + 128 <= frames; at += 128) {
    const mix = [0, 1].map((ch) => dry[ch].subarray(at, at + 128).map((v, i) => v + wet[ch][at + i])), out = [block()];
    post.process([mix, x.map((c) => c.subarray(at, at + 128))], out);
    for (let ch = 0; ch < 2; ch++) result[ch].set(out[0][ch], at);
  }
  save(outputPath, result);
}
