"""Параметры обработки: диапазоны, значения по умолчанию и пресеты.

Это единственное место, где заданы диапазоны ручек. Интерфейс получает их
с сервера, поэтому предпрослушивание и экспорт всегда видят одни и те же числа.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, fields

# ключ: (минимум, максимум, шаг)
RANGES: dict[str, tuple[float, float, float]] = {
    "hpf_freq": (20.0, 40.0, 1.0),
    "bass_freq": (30.0, 120.0, 1.0),
    "bass_gain": (-6.0, 12.0, 0.5),
    "punch_freq": (30.0, 250.0, 1.0),
    "punch_gain": (-9.0, 9.0, 0.5),
    "punch_q": (0.5, 4.0, 0.1),
    "treble_gain": (-12.0, 6.0, 0.5),
    "reverb_mix": (0.0, 150.0, 1.0),  # 100 % — зал по силе равен сухому звуку
    "reverb_decay": (20.0, 100.0, 1.0),
    "reverb_predelay": (0.0, 120.0, 1.0),
    "reverb_lowcut": (80.0, 600.0, 10.0),
    "width": (0.0, 200.0, 1.0),
    "mono_below": (40.0, 250.0, 5.0),
    "speed": (0.5, 1.5, 0.01),
    "pitch": (-6.0, 6.0, 0.5),
    "gain": (-12.0, 6.0, 0.5),
    "loudness_max": (-16.0, -6.0, 0.5),
    "ceiling": (-3.0, -0.5, 0.1),
}

TEMPO_MODES = ("tape", "stretch")


@dataclass(frozen=True)
class Params:
    hpf_on: bool = True
    hpf_freq: float = 21.0

    bass_on: bool = True
    bass_freq: float = 75.0
    bass_gain: float = 9.0

    punch_on: bool = False
    punch_freq: float = 60.0
    punch_gain: float = 0.0
    punch_q: float = 1.0

    treble_gain: float = 0.0

    reverb_on: bool = True
    ir_id: str = "concert_hall"
    reverb_mix: float = 110.0
    reverb_decay: float = 100.0
    reverb_predelay: float = 25.0
    reverb_lowcut: float = 160.0

    width_on: bool = True
    width: float = 100.0
    mono_below: float = 100.0

    tempo_on: bool = False
    tempo_mode: str = "tape"
    speed: float = 1.0
    pitch: float = 0.0

    gain: float = 0.0
    loudness_max: float = -9.0
    ceiling: float = -1.0

    @classmethod
    def from_dict(cls, data: dict | None) -> "Params":
        """Собрать параметры из словаря, приводя типы и загоняя числа в диапазон."""
        data = data or {}
        clean: dict = {}
        for f in fields(cls):
            if f.name not in data:
                continue
            value = data[f.name]
            if f.name in RANGES:
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    raise ValueError(f"Параметр {f.name}: нужно число, получено {value!r}")
                if not math.isfinite(number):
                    raise ValueError(f"Параметр {f.name}: недопустимое число")
                low, high, _ = RANGES[f.name]
                clean[f.name] = min(high, max(low, number))
            elif isinstance(f.default, bool):
                clean[f.name] = bool(value)
            else:
                clean[f.name] = str(value)
        if clean.get("tempo_mode", "tape") not in TEMPO_MODES:
            raise ValueError("Параметр tempo_mode: допустимы tape и stretch")
        return cls(**clean)

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def effective_speed(self) -> float:
        return round(self.speed, 2) if self.tempo_on else 1.0

    @property
    def effective_pitch(self) -> float:
        return self.pitch if self.tempo_on and self.tempo_mode == "stretch" else 0.0


PRESETS: dict[str, Params] = {
    # подогнан под измеренный образец: зал почти вровень с песней, подъём самого низа
    "Carrozzeria Hall": Params(),
    "Sub 35Hz": Params(
        hpf_freq=22, bass_freq=48, bass_gain=7, punch_on=True, punch_freq=35, punch_gain=4,
        punch_q=1.1, reverb_mix=30, reverb_decay=45, reverb_predelay=12, reverb_lowcut=300,
        width=110, mono_below=130,
    ),
    "Slowed Arena": Params(
        hpf_freq=22, bass_freq=55, bass_gain=5, punch_on=True, punch_freq=50, punch_gain=1.5,
        punch_q=0.9, ir_id="arena", reverb_mix=85, reverb_decay=90, reverb_predelay=38, reverb_lowcut=260,
        width=120, mono_below=110, tempo_on=True, tempo_mode="tape", speed=0.85,
        loudness_max=-10,
    ),
    "Clean Bass": Params(
        hpf_freq=28, bass_freq=60, bass_gain=4, punch_on=True, punch_freq=180, punch_gain=-2, punch_q=1.0,
        reverb_on=False, reverb_mix=0, width_on=False, width=100, mono_below=100,
        loudness_max=-10,
    ),
    "Reset": Params(
        hpf_on=False, bass_on=False, bass_gain=0, punch_on=False, punch_gain=0,
        reverb_on=False, reverb_mix=0, reverb_decay=100, width_on=False, width=100,
        tempo_on=False, speed=1.0, loudness_max=-6,
    ),
}
