"""Темп и тональность: режим «плёнка» и независимое растяжение."""
from __future__ import annotations

from math import gcd

import numpy as np
from scipy.signal import firwin, resample_poly


def resample(x: np.ndarray, up: int, down: int) -> np.ndarray:
    """Качественный пересчёт частоты в up/down раз."""
    common = gcd(up, down)
    up, down = up // common, down // common
    if up == down:
        return x
    widest = max(up, down)
    taps = firwin(2 * 32 * widest + 1, 0.96 / widest, window=("kaiser", 9.0)).astype(np.float32)
    return resample_poly(x, up, down, axis=-1, window=taps).astype(np.float32)


def process(x: np.ndarray, sr: int, mode: str, speed: float, pitch: float) -> np.ndarray:
    speed = round(speed, 2)
    if mode == "tape":
        # как плёнка: медленнее — значит ниже
        return resample(x, 100, int(round(speed * 100)))
    if speed == 1.0 and pitch == 0.0:
        return x
    from pedalboard import time_stretch

    # Режим high_quality=True у Rubber Band накапливает ошибку по времени (до 0,2 %)
    # и считает вчетверо дольше, поэтому здесь используется точный по темпу движок.
    return time_stretch(
        np.ascontiguousarray(x, dtype=np.float32), float(sr), stretch_factor=float(speed),
        pitch_shift_in_semitones=float(pitch), high_quality=False, preserve_formants=False,
    )
