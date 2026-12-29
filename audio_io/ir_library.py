"""Импульсные отклики: встроенные залы и пользовательские WAV."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from pedalboard.io import AudioFile

from dsp import ir_synth, reverb, tempo

from .decode import AudioError

ROOT = Path(__file__).resolve().parent.parent / "assets" / "ir"
USER = ROOT / "user"
TITLES = {"concert_hall": "Концертный зал", "arena": "Арена"}
MAX_SECONDS = 12
MAX_BYTES = 80 * 1024 * 1024


def safe_name(name: str, fallback: str) -> str:
    """Имя, допустимое в Windows; кириллица и пробелы сохраняются."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:120].strip(" .")
    if not name or re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name):
        return fallback
    return name


def catalogue() -> dict[str, Path]:
    ir_synth.write_builtin(ROOT)
    items = {name: ROOT / f"{name}.wav" for name in TITLES}
    if USER.exists():
        items |= {f"user/{p.stem}": p for p in sorted(USER.iterdir()) if p.suffix.lower() == ".wav"}
    return items


def listing() -> list[dict]:
    return [{"id": key, "title": TITLES.get(key, path.stem)} for key, path in catalogue().items()]


def _read(path: Path) -> tuple[np.ndarray, int]:
    try:
        with AudioFile(str(path)) as fh:
            sr = int(fh.samplerate)
            x = fh.read(min(fh.frames, MAX_SECONDS * sr))
    except Exception as error:
        raise AudioError("Не удалось прочитать WAV с импульсом зала.") from error
    if x.shape[1] < 32 or np.abs(x).max() < 1e-6:
        raise AudioError("Файл импульса пустой: в нём тишина.")
    return (np.repeat(x, 2, axis=0) if x.shape[0] == 1 else x[:2]), sr


def add_user(name: str, data: bytes) -> str:
    """Сохранить пользовательский WAV и вернуть его id."""
    if len(data) > MAX_BYTES:
        raise AudioError("Файл импульса больше 80 МБ.")
    if Path(name).suffix.lower() != ".wav":
        raise AudioError("Импульс зала должен быть в формате WAV.")
    USER.mkdir(parents=True, exist_ok=True)
    stem = safe_name(Path(name).stem, "Мой зал")
    path = USER / f"{stem}.wav"
    number = 2
    while path.exists() and path.read_bytes() != data:
        path = USER / f"{stem} ({number}).wav"
        number += 1
    path.write_bytes(data)
    try:
        _read(path)
    except AudioError:
        path.unlink()
        raise
    return f"user/{path.stem}"


@lru_cache(maxsize=6)
def _prepared(path: Path, mtime: float, sr: int, decay: float) -> np.ndarray:
    ir, source_rate = _read(path)
    if source_rate != sr:
        ir = tempo.resample(ir.astype(np.float32), sr, source_rate)
    return reverb.shape_ir(ir, sr, decay)


def prepared(ir_id: str, sr: int, decay: float) -> np.ndarray:
    """Отклик на нужной частоте, с заданной длиной хвоста и единичной энергией."""
    path = catalogue().get(ir_id)
    if path is None:
        raise AudioError("Такого зала нет в списке. Выберите другой.")
    return _prepared(path, path.stat().st_mtime, sr, round(decay))
