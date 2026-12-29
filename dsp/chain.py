"""Полная цепочка обработки."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np

from . import filters, limiter, loudness, reverb, stereo, tempo
from .params import Params


class Cancelled(Exception):
    """Расчёт больше не нужен: параметры уже поменялись."""


@dataclass
class Result:
    audio: np.ndarray
    guard_db: float
    lufs: float
    true_peak_db: float
    max_reduction_db: float


def _pre_sections(sr: int, p: Params) -> list[np.ndarray]:
    sections: list[np.ndarray] = []
    if p.hpf_on:
        sections += filters.highpass4(sr, p.hpf_freq)
    if p.bass_on and p.bass_gain:
        sections.append(filters.lowshelf(sr, p.bass_freq, p.bass_gain))
    if p.punch_on and p.punch_gain:
        sections.append(filters.peaking(sr, p.punch_freq, p.punch_gain, p.punch_q))
    if p.treble_gain:
        sections.append(filters.highshelf(sr, filters.TREBLE_FREQ, p.treble_gain))
    return sections


def _trim_tail(x: np.ndarray, sr: int, keep: int) -> np.ndarray:
    """Срезать тишину после хвоста зала, но не короче самого трека."""
    level = np.abs(x[:, keep:]).max(axis=0) if x.shape[1] > keep else np.zeros(0)
    loud = np.nonzero(level > 10 ** (-70 / 20))[0]
    end = keep + (int(loud[-1]) + 1 if len(loud) else 0)
    out = x[:, :end].copy()
    fade = min(end - keep, sr // 5)
    if fade > 1:
        out[:, -fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    return out


def render(
    x: np.ndarray,
    sr: int,
    p: Params,
    ir: np.ndarray | None = None,
    progress: Callable[[float, str], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
    source: np.ndarray | None = None,
    measure_only: bool = False,
) -> Result:
    """Обработать стерео x (2, N) float32.

    ir — подготовленный отклик (reverb.shape_ir) для этой частоты;
    source — уже готовый сигнал после смены темпа, если он посчитан раньше;
    measure_only — посчитать только защиту по громкости, без самого лимитера.
    """

    def step(share: float, text: str) -> None:
        if cancelled and cancelled():
            raise Cancelled
        if progress:
            progress(share, text)

    step(0.02, "Темп и тональность")
    if source is not None:
        y = source
    elif p.tempo_on:
        y = tempo.process(x, sr, p.tempo_mode, p.effective_speed, p.effective_pitch)
    else:
        y = x
    length = y.shape[1]

    use_reverb = p.reverb_on and p.reverb_mix > 0
    if use_reverb and ir is None:
        raise ValueError("Для зала нужен импульсный отклик")

    step(0.2, "Бас")
    if use_reverb:
        tail = ir.shape[1] + reverb.predelay_samples(sr, p.reverb_predelay)
        y = np.pad(y, ((0, 0), (0, tail)))
    y = filters.apply(y, _pre_sections(sr, p))

    if use_reverb:
        step(0.35, "Концертный зал")
        y = reverb.process(y, sr, ir, p.reverb_mix, p.reverb_predelay, p.reverb_lowcut)

    if p.width_on:
        step(0.55, "Ширина стерео")
        y = stereo.process(y, sr, p.width, p.mono_below)

    step(0.65, "Громкость и пики")
    if use_reverb:
        y = _trim_tail(y, sr, length)
    peaks = limiter.true_peaks_db(y)
    level = loudness.integrated_lufs(y, sr) + p.gain
    guard = loudness.guard_gain(level, peaks + p.gain, sr, p.loudness_max, p.ceiling)
    if measure_only:
        over = float(peaks.max()) + p.gain + guard - p.ceiling
        return Result(y, guard, level + guard, min(p.ceiling, p.ceiling + over), max(0.0, over))

    step(0.85, "Лимитер")
    y, curve = limiter.process(y, sr, p.ceiling, p.gain + guard, peaks)
    peak = limiter.true_peak_max(y)
    if peak > p.ceiling:
        # доли децибела между отсчётами, которые мог добавить сам ход усиления
        y = y * np.float32(10 ** ((p.ceiling - peak) / 20))
        peak = p.ceiling
    step(0.97, "Проверка громкости")
    return Result(y, float(guard), loudness.integrated_lufs(y, sr), float(peak), float(-curve.min()) if len(curve) else 0.0)
