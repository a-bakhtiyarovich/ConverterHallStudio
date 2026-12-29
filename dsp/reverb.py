"""Свёрточный зал с обрезкой баса внутри хвоста."""
from __future__ import annotations

import numpy as np
from scipy import fft as sfft

from . import filters


def _rt60(ir: np.ndarray, sr: int) -> float:
    """Время затухания по кривой Шрёдера (участок −5…−25 дБ, пересчёт на 60 дБ)."""
    energy = np.sum(ir.astype(np.float64) ** 2, axis=0)
    curve = np.cumsum(energy[::-1])[::-1]
    if curve[0] <= 0:
        return 1.0
    level = 10 * np.log10(np.maximum(curve / curve[0], 1e-12))
    start, stop = np.argmax(level <= -5), np.argmax(level <= -25)
    if stop <= start:
        return max(0.1, ir.shape[1] / sr)
    return max(0.1, 3 * (stop - start) / sr)


def shape_ir(ir: np.ndarray, sr: int, decay_percent: float) -> np.ndarray:
    """Укоротить хвост и привести отклик к единичной энергии выше 200 Гц."""
    ir = ir.astype(np.float32, copy=True)
    share = min(1.0, max(0.05, decay_percent / 100))
    if share < 1:
        t = np.arange(ir.shape[1]) / sr
        ir *= (10 ** (-3 * t / _rt60(ir, sr) * (1 / share - 1))).astype(np.float32)
    level = np.abs(ir).max(axis=0)
    loud = np.nonzero(level > level.max() * 10 ** (-75 / 20))[0]
    if len(loud) == 0:
        raise ValueError("Импульсный отклик пустой: в файле тишина")
    ir = ir[:, : loud[-1] + 1]
    fade = min(ir.shape[1], int(0.01 * sr))
    ir[:, -fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    padded = np.pad(ir, ((0, 0), (0, sr // 10)))
    energy = np.mean(np.sum(filters.apply(padded, filters.highpass4(sr, 200)).astype(np.float64) ** 2, axis=1))
    return ir / np.float32(np.sqrt(max(energy, 1e-12)))


def convolve(x: np.ndarray, ir: np.ndarray) -> np.ndarray:
    """Быстрая свёртка канал-в-канал; длина результата равна длине x."""
    n, m = x.shape[1], ir.shape[1]
    size = sfft.next_fast_len(max(4 * m, 65536), real=True)
    hop = size - m + 1
    spectrum = sfft.rfft(ir, size, axis=1)
    out = np.zeros((x.shape[0], n + size), dtype=np.float32)
    batch = 8
    starts = list(range(0, n, hop))
    for ch in range(x.shape[0]):
        for i in range(0, len(starts), batch):
            part = starts[i : i + batch]
            blocks = np.zeros((len(part), size), dtype=np.float32)
            for row, s in enumerate(part):
                chunk = x[ch, s : s + hop]
                blocks[row, : len(chunk)] = chunk
            wet = sfft.irfft(sfft.rfft(blocks, axis=1, workers=-1) * spectrum[ch], size, axis=1, workers=-1)
            for row, s in enumerate(part):
                out[ch, s : s + size] += wet[row]
    return out[:, :n]


def predelay_samples(sr: int, ms: float) -> int:
    return int(ms * sr / 1000 + 0.5)  # как Math.round в engine.js


def process(x: np.ndarray, sr: int, ir: np.ndarray, mix: float, predelay_ms: float, lowcut: float) -> np.ndarray:
    """Сухой сигнал остаётся целым, зал подмешивается сверху."""
    delay = predelay_samples(sr, predelay_ms)
    send = filters.apply(x, filters.highpass4(sr, lowcut))
    if delay:
        send = np.pad(send, ((0, 0), (delay, 0)))[:, : x.shape[1]]
    return x + np.float32(mix / 100) * convolve(send, ir)
