"""Запись готового файла: MP3 (LAME через FFmpeg или встроенный) и FLAC без потерь."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from pedalboard.io import AudioFile

from . import ffmpeg

# название в интерфейсе: (аргументы ffmpeg, качество для встроенного кодировщика)
MP3_FORMATS: dict[str, tuple[list[str], str]] = {
    "320": (["-b:a", "320k"], "320 kbps"),
    "256": (["-b:a", "256k"], "256 kbps"),
    "192": (["-b:a", "192k"], "192 kbps"),
    "V0": (["-q:a", "0"], "V0"),
}
FORMATS = (*MP3_FORMATS, "FLAC")
FLAC_BITS = 24


def suffix(fmt: str) -> str:
    return ".flac" if fmt == "FLAC" else ".mp3"


def write(path: Path, x: np.ndarray, sr: int, fmt: str) -> None:
    if fmt == "FLAC":
        with AudioFile(str(path), "w", sr, 2, bit_depth=FLAC_BITS) as fh:
            fh.write(np.ascontiguousarray(x, dtype=np.float32))
    else:
        write_mp3(path, x, sr, fmt)


def encoder_name() -> str:
    return "FFmpeg" if ffmpeg.find() else "встроенный LAME"


def write_mp3(path: Path, x: np.ndarray, sr: int, fmt: str) -> None:
    if fmt not in MP3_FORMATS:
        raise ValueError("Неизвестный формат MP3: " + fmt)
    ff_args, native_quality = MP3_FORMATS[fmt]
    if ffmpeg.find():
        data = memoryview(np.ascontiguousarray(x.T, dtype="<f4")).cast("B")
        ffmpeg.run(
            ["-y", "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", "pipe:0",
             "-c:a", "libmp3lame", *ff_args, "-id3v2_version", "3", str(path)],
            data,
        )
    else:
        with AudioFile(str(path), "w", sr, 2, quality=native_quality) as fh:
            fh.write(np.ascontiguousarray(x, dtype=np.float32))
