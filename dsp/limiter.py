"""Лимитер истинного пика с упреждением.

Пики ищутся с учётом того, что происходит между отсчётами (4× передискретизация).
Усиление прижимается заранее, держится HOLD_MS — чтобы не искажать низкий бас —
и плавно отпускается. Тот же алгоритм по отсчётам работает в worklet.js.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy.ndimage import minimum_filter1d

TAPS = 24
FIR_DELAY = TAPS // 2
LOOKAHEAD_MS = 5.0
HOLD_MS = 16.0
RELEASE_DB_PER_S = 40.0
FLOOR_DB = -140.0


def _phases() -> np.ndarray:
    k = np.arange(TAPS)
    out = []
    for p in (1, 2, 3):
        pos = k - FIR_DELAY + p / 4
        window = np.i0(8.0 * np.sqrt(np.clip(1 - (pos / FIR_DELAY) ** 2, 0, 1))) / np.i0(8.0)
        h = np.sinc(pos) * window
        out.append(h / h.sum())
    return np.array(out)


TP_PHASES = _phases()


def timing(sr: int) -> dict[str, float]:
    # округление «половина вверх», как Math.round в worklet.js
    look = max(1, int(LOOKAHEAD_MS * sr / 1000 + 0.5))
    hold = int(HOLD_MS * sr / 1000 + 0.5)
    return {
        "look": look,
        "window": look + hold + 1,
        "rate": RELEASE_DB_PER_S / sr,
        "latency": look + FIR_DELAY,
    }


def true_peaks_db(x: np.ndarray) -> np.ndarray:
    """Истинный пик (дБ) на каждый отсчёт; значение n относится к моменту n − FIR_DELAY."""
    n = x.shape[1] + FIR_DELAY
    padded = np.pad(x, ((0, 0), (0, FIR_DELAY)))
    peak = np.zeros(n, dtype=np.float32)
    peak[FIR_DELAY:] = np.abs(x).max(axis=0)
    jobs = [(ch, h) for ch in range(x.shape[0]) for h in TP_PHASES.astype(np.float32)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for part in pool.map(lambda job: np.abs(np.convolve(padded[job[0]], job[1])[:n]), jobs):
            np.maximum(peak, part, out=peak)
    return 20 * np.log10(np.maximum(peak, 1e-7))


def true_peak_max(x: np.ndarray) -> float:
    return float(true_peaks_db(x).max()) if x.shape[1] else FLOOR_DB


def gain_curve(peaks_db: np.ndarray, frames: int, sr: int, ceiling: float) -> np.ndarray:
    """Кривая усиления в дБ (≤ 0) для каждого отсчёта сигнала."""
    t = timing(sr)
    look, window, rate = t["look"], t["window"], t["rate"]
    total = frames + t["latency"]
    need = np.zeros(total)
    m = min(total, len(peaks_db))
    need[:m] = np.minimum(0.0, ceiling - peaks_db[:m])
    # минимум по последним window отсчётам
    padded = np.concatenate([np.zeros(window - 1), need])
    held = minimum_filter1d(padded, window, mode="constant", cval=0.0, origin=(window - 1) // 2)[window - 1 :]
    # отпускание с постоянной скоростью: r[n] = min(held[n], r[n-1] + rate)
    ramp = rate * np.arange(1, total + 1)
    released = np.minimum(0.0, np.minimum.accumulate(np.minimum(held - ramp, 0.0)) + ramp)
    # плавный подход к пику
    acc = np.cumsum(np.concatenate([np.zeros(look), released]))
    smooth = (acc[look:] - acc[:-look]) / look
    return smooth[t["latency"] :]


def process(x: np.ndarray, sr: int, ceiling: float, gain_db: float = 0.0, peaks_db: np.ndarray | None = None):
    """Вернуть (сигнал, кривая усиления). peaks_db — пики x до gain_db."""
    if peaks_db is None:
        peaks_db = true_peaks_db(x)
    curve = gain_curve(peaks_db + gain_db, x.shape[1], sr, ceiling)
    gain = (10 ** ((curve + gain_db) / 20)).astype(np.float32)
    return x * gain, curve
