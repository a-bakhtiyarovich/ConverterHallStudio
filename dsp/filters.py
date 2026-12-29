"""Биквадратные фильтры (формулы RBJ Audio EQ Cookbook).

Точно такие же формулы записаны в ui/static/worklet.js: звук в
предпрослушивании и в готовом файле считается одинаково.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.signal import sosfilt

# Добротности двух звеньев фильтра Баттерворта 4-го порядка (24 дБ/окт)
BUTTER4_Q = (0.541196100146197, 1.306562964876377)
BUTTER2_Q = math.sqrt(0.5)
# Середина склона ручки «Верх»: голос ниже, тарелки и шипящие выше
TREBLE_FREQ = 6000.0


def _section(b0, b1, b2, a0, a1, a2) -> np.ndarray:
    return np.array([b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0], dtype=np.float64)


def highpass(sr: float, freq: float, q: float = BUTTER2_Q) -> np.ndarray:
    w0 = 2 * math.pi * freq / sr
    cos, alpha = math.cos(w0), math.sin(w0) / (2 * q)
    return _section((1 + cos) / 2, -(1 + cos), (1 + cos) / 2, 1 + alpha, -2 * cos, 1 - alpha)


def lowshelf(sr: float, freq: float, gain_db: float) -> np.ndarray:
    a = 10 ** (gain_db / 40)
    w0 = 2 * math.pi * freq / sr
    cos = math.cos(w0)
    k = 2 * math.sqrt(a) * (math.sin(w0) / 2 * math.sqrt(2))  # крутизна S = 1
    return _section(
        a * ((a + 1) - (a - 1) * cos + k),
        2 * a * ((a - 1) - (a + 1) * cos),
        a * ((a + 1) - (a - 1) * cos - k),
        (a + 1) + (a - 1) * cos + k,
        -2 * ((a - 1) + (a + 1) * cos),
        (a + 1) + (a - 1) * cos - k,
    )


def highshelf(sr: float, freq: float, gain_db: float) -> np.ndarray:
    a = 10 ** (gain_db / 40)
    w0 = 2 * math.pi * freq / sr
    cos = math.cos(w0)
    k = 2 * math.sqrt(a) * (math.sin(w0) / 2 * math.sqrt(2))  # крутизна S = 1
    return _section(
        a * ((a + 1) + (a - 1) * cos + k),
        -2 * a * ((a - 1) + (a + 1) * cos),
        a * ((a + 1) + (a - 1) * cos - k),
        (a + 1) - (a - 1) * cos + k,
        2 * ((a - 1) - (a + 1) * cos),
        (a + 1) - (a - 1) * cos - k,
    )


def peaking(sr: float, freq: float, gain_db: float, q: float) -> np.ndarray:
    a = 10 ** (gain_db / 40)
    w0 = 2 * math.pi * freq / sr
    cos, alpha = math.cos(w0), math.sin(w0) / (2 * q)
    return _section(1 + alpha * a, -2 * cos, 1 - alpha * a, 1 + alpha / a, -2 * cos, 1 - alpha / a)


def highpass4(sr: float, freq: float) -> list[np.ndarray]:
    return [highpass(sr, freq, q) for q in BUTTER4_Q]


def apply(x: np.ndarray, sections: list[np.ndarray]) -> np.ndarray:
    """Прогнать сигнал через каскад фильтров с двойной точностью."""
    if not sections:
        return x
    sos = np.vstack(sections)
    return sosfilt(sos, x.astype(np.float64, copy=False), axis=-1).astype(np.float32)
