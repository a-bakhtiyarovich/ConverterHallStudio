"""Громкость по ITU-R BS.1770 и защита от перегруза перед лимитером."""
from __future__ import annotations

import math

import numpy as np

from . import filters

# Насколько сильно лимитер может давить самые громкие места, дБ
MAX_LIMITING_DB = 6.0
SILENCE = -120.0


def _k_weighting(sr: float) -> list[np.ndarray]:
    k = math.tan(math.pi * 1681.974450955533 / sr)
    q = 0.7071752369554196
    vh = 10 ** (3.999843853973347 / 20)
    vb = vh**0.4996667741545416
    a0 = 1 + k / q + k * k
    shelf = np.array([
        (vh + vb * k / q + k * k) / a0, 2 * (k * k - vh) / a0, (vh - vb * k / q + k * k) / a0,
        1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0,
    ])
    k = math.tan(math.pi * 38.13547087602444 / sr)
    q = 0.5003270373238773
    a0 = 1 + k / q + k * k
    rlb = np.array([1.0, -2.0, 1.0, 1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0])
    return [shelf, rlb]


def integrated_lufs(x: np.ndarray, sr: int) -> float:
    """Интегральная громкость с двумя порогами (−70 LUFS и −10 LU)."""
    hop = sr // 10
    y = filters.apply(x, _k_weighting(sr))
    count = y.shape[1] // hop
    if count < 4:
        y = np.pad(y, ((0, 0), (0, 4 * hop - y.shape[1])))
        count = 4
    steps = np.sum(y[:, : count * hop].reshape(y.shape[0], count, hop).astype(np.float64) ** 2, axis=(0, 2))
    blocks = np.convolve(steps, np.ones(4), "valid") / (4 * hop)
    loud = blocks[blocks > 10 ** ((-70 + 0.691) / 10)]
    if len(loud) == 0:
        return SILENCE
    loud = loud[loud > loud.mean() / 10]
    return float(-0.691 + 10 * np.log10(loud.mean()))


def guard_gain(lufs: float, peaks_db: np.ndarray, sr: int, loudness_max: float, ceiling: float) -> float:
    """Сколько убрать перед лимитером (≤ 0 дБ).

    Срабатывает, если трек громче заданного предела или если лимитеру пришлось
    бы прижимать громкие места сильнее, чем на MAX_LIMITING_DB.
    """
    block = max(1, sr // 20)
    count = max(1, len(peaks_db) // block)
    tops = peaks_db[: count * block].reshape(count, -1).max(axis=1) if len(peaks_db) >= block else peaks_db
    loudest = float(np.percentile(tops, 99.5))
    return min(0.0, loudness_max - lufs, ceiling + MAX_LIMITING_DB - loudest)
