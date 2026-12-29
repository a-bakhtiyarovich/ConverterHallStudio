"""Ширина стерео: расширяются только верх и середина, бас остаётся в центре."""
from __future__ import annotations

import numpy as np

from . import filters


def process(x: np.ndarray, sr: int, width_percent: float, mono_below: float) -> np.ndarray:
    mid = (x[0] + x[1]) * 0.5
    side = (x[0] - x[1]) * 0.5
    side = filters.apply(side[None, :], [filters.highpass(sr, mono_below)])[0] * np.float32(width_percent / 100)
    return np.stack([mid + side, mid - side])
