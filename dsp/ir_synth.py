"""Синтез импульсных откликов: концертный зал и арена.

Ранние отражения считаются методом мнимых источников для прямоугольного
зала, поздний хвост — шум, где у каждой полосы частот своё время затухания.
Результат всегда одинаковый (фиксированное зерно генератора).

Запуск: python -m dsp.ir_synth
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from scipy.io import wavfile

SR = 48000
SPEED_OF_SOUND = 343.0
BANDS = np.array([125, 250, 500, 1000, 2000, 4000, 8000, 16000], dtype=float)

ROOMS = {
    "concert_hall": dict(
        size=(27.0, 45.0, 17.0), source=(12.0, 7.0, 1.8), listener=(14.5, 27.0, 1.5),
        # времена затухания и плавный вход сняты с образца «Carrozzeria»
        rt60=(1.95, 1.9, 1.85, 1.85, 1.75, 1.45, 1.1, 0.75),
        tilt=(0, 0, 0, 0, 0.5, 2.0, 2.5, 2.5),
        reflect=0.82, build=(0.0, 0.038), early=0.28, length=2.6, seed=1977,
    ),
    "arena": dict(
        size=(68.0, 96.0, 26.0), source=(30.0, 14.0, 3.0), listener=(37.0, 55.0, 2.0),
        rt60=(4.3, 4.2, 3.9, 3.5, 2.8, 1.9, 1.1, 0.6),
        tilt=(0, 0, 0, 0, 0, 1.0, 1.5, 1.5),
        reflect=0.76, build=(0.030, 0.160), early=0.45, length=5.0, seed=2004,
    ),
}


def _early_reflections(room: dict, n: int) -> np.ndarray:
    size, source = np.array(room["size"]), np.array(room["source"])
    listener = np.array(room["listener"])
    ears = (listener + [-0.09, 0, 0], listener + [0.09, 0, 0])
    direct = np.linalg.norm(source - listener)
    out = np.zeros((2, n + 64))
    order = range(-3, 4)
    for nx in order:
        for ny in order:
            for nz in range(-2, 3):
                bounces = abs(nx) + abs(ny) + abs(nz)
                if bounces == 0 or bounces > 4:
                    continue  # прямой звук остаётся в «сухом» канале
                index = np.array([nx, ny, nz])
                image = np.where(index % 2 == 0, index * size + source, (index + 1) * size - source)
                for ch, ear in enumerate(ears):
                    vector = image - ear
                    dist = np.linalg.norm(vector)
                    side = vector[0] / dist * (-1 if ch == 0 else 1)
                    level = room["reflect"] ** bounces * direct / dist * (0.75 + 0.45 * side)
                    pos = (dist - direct) / SPEED_OF_SOUND * SR
                    i = int(pos)
                    if i >= n:
                        continue
                    frac = pos - i
                    # каждое следующее отражение глуше: чуть «размазанный» импульс
                    blur = min(0.45, 0.12 * bounces)
                    for k, w in ((0, 1 - frac), (1, frac)):
                        out[ch, i + k] += level * w * (1 - blur)
                        out[ch, i + k + 1] += level * w * blur
    return out[:, :n]


def _late_tail(room: dict, n: int) -> np.ndarray:
    rng = np.random.default_rng(room["seed"])
    t = np.arange(n) / SR
    freqs = np.fft.rfftfreq(n, 1 / SR)
    pos = np.interp(np.log2(np.maximum(freqs, 1.0)), np.log2(BANDS), np.arange(len(BANDS)))
    out = np.zeros((2, n))
    for ch in range(2):
        spectrum = np.fft.rfft(rng.standard_normal(n))
        for band, (rt, tilt) in enumerate(zip(room["rt60"], room["tilt"])):
            weight = np.sqrt(np.clip(1 - np.abs(pos - band), 0, 1)) * 10 ** (tilt / 20)
            out[ch] += np.fft.irfft(spectrum * weight, n) * 10 ** (-3 * t / rt)
    start, full = room["build"]
    ramp = np.clip((t - start) / (full - start), 0, 1)
    return out * np.sin(ramp * np.pi / 2) ** 2


def synthesize(name: str) -> np.ndarray:
    room = ROOMS[name]
    n = int(room["length"] * SR)
    early, late = _early_reflections(room, n), _late_tail(room, n)
    early /= np.sqrt(np.sum(early**2) / 2)
    late /= np.sqrt(np.sum(late**2) / 2)
    ir = room["early"] * early + late
    fade = int(0.15 * SR)
    ir[:, -fade:] *= np.cos(np.linspace(0, np.pi / 2, fade)) ** 2
    return (ir / np.abs(ir).max() * 0.89).astype(np.float32)


def write_builtin(folder: Path, overwrite: bool = False) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for name in ROOMS:
        path = folder / f"{name}.wav"
        if overwrite or not path.exists():
            wavfile.write(path, SR, synthesize(name).T)
            written.append(path)
    return written


if __name__ == "__main__":
    target = Path(__file__).resolve().parent.parent / "assets" / "ir"
    for item in write_builtin(target, overwrite=True):
        print("Создан", item)
