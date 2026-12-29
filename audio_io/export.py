"""Экспорт: обработка, запись MP3 или FLAC, проверка готового файла."""
from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from dsp import chain, limiter
from dsp.params import Params

from . import decode, encode, ir_library, tags

# Пик уже раскодированного файла: сжатие MP3 может поднять его над лимитером
FILE_PEAK_LIMIT_DB = -0.1


@dataclass
class ExportReport:
    path: Path
    seconds: float
    lufs: float
    file_peak_db: float
    guard_db: float
    max_reduction_db: float
    tags_copied: int


def place(ready: Path, folder: Path, stem: str) -> Path:
    """Перенести готовый файл в папку, не затирая прежние: занятому имени добавить номер."""
    folder.mkdir(parents=True, exist_ok=True)
    path, number = folder / f"{stem}{ready.suffix}", 2
    while True:
        try:
            path.touch(exist_ok=False)  # занять имя: рядом может сохраняться песня с таким же
            break
        except FileExistsError:
            path = folder / f"{stem} ({number}){ready.suffix}"
            number += 1
    try:
        try:
            os.replace(ready, path)
        except OSError:  # временная папка на другом диске
            shutil.copyfile(ready, path)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def export(
    original: Path, name: str, x: np.ndarray, sr: int, p: Params, label: str, fmt: str, copy_tags: bool,
    folder: Path, progress: Callable[[float, str], None] | None = None, source: np.ndarray | None = None,
) -> ExportReport:
    say = progress or (lambda share, text: None)
    ir = ir_library.prepared(p.ir_id, sr, p.reverb_decay) if p.reverb_on and p.reverb_mix > 0 else None
    result = chain.render(x, sr, p, ir, lambda share, text: say(share * 0.7, text), source=source)

    stem = ir_library.safe_name(f"{Path(name).stem} [{label}]", "Трек")
    suffix = encode.suffix(fmt)
    audio, trim = result.audio, 0.0
    # пишем во временной папке: если программу закроют, в output не останется обрывка
    with tempfile.TemporaryDirectory(prefix="carrozzeria-hall-", ignore_cleanup_errors=True) as temp:
        path = Path(temp) / f"song{suffix}"
        for attempt in range(4):
            say(0.72 + attempt * 0.05, "Запись " + suffix[1:].upper())
            encode.write(path, audio, sr, fmt)
            say(0.85 + attempt * 0.03, "Проверка готового файла")
            decoded, _, _ = decode.load(path)
            peak = limiter.true_peak_max(decoded)
            if peak <= FILE_PEAK_LIMIT_DB:
                break
            step = FILE_PEAK_LIMIT_DB - peak - 0.1
            trim += step
            audio = audio * np.float32(10 ** (step / 20))
        copied = tags.copy(original if copy_tags else None, path, p.effective_speed)
        path = place(path, folder, stem)
    say(1.0, "Готово")
    return ExportReport(
        path, decoded.shape[1] / sr, result.lufs + trim, peak, result.guard_db, result.max_reduction_db, copied
    )
