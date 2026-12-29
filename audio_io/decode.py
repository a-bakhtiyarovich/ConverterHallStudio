"""Чтение исходного файла в float32 без промежуточного пережатия."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from pedalboard.io import AudioFile

from dsp import tempo

from . import ffmpeg, video

SUPPORTED = (".mp3", ".wav", ".flac", *video.SUFFIXES)
WRONG_TYPE = "Нужен файл MP3, WAV, FLAC, MP4 или MKV."
MAX_MINUTES = 30
TOO_LONG = f"Файл длиннее {MAX_MINUTES} минут. Разрежьте его на части."


class AudioError(Exception):
    """Ошибка, текст которой можно показать пользователю."""


def working_rate(sr: int) -> int:
    """MP3 на 320 kbps существует только для 44,1 и 48 кГц."""
    if sr in (44100, 48000):
        return sr
    return 44100 if sr % 11025 == 0 else 48000


def _lame_gap(path: Path) -> tuple[int, int] | None:
    """Служебная тишина в начале и конце MP3 из заголовка LAME (в отсчётах)."""
    with open(path, "rb") as fh:
        head = fh.read(10)
        offset = 0
        if head[:3] == b"ID3":
            offset = 10 + (head[6] << 21 | head[7] << 14 | head[8] << 7 | head[9])
        fh.seek(offset)
        frame = fh.read(4096)
    pos = max(frame.find(b"Xing", 0, 1024), frame.find(b"Info", 0, 1024))
    if pos < 0:
        return None
    flags = int.from_bytes(frame[pos + 4 : pos + 8], "big")
    lame = pos + 8 + 4 * bool(flags & 1) + 4 * bool(flags & 2) + 100 * bool(flags & 4) + 4 * bool(flags & 8)
    if frame[lame : lame + 4] not in (b"LAME", b"Lavf", b"Lavc"):
        return None
    raw = int.from_bytes(frame[lame + 21 : lame + 24], "big")
    delay, padding = raw >> 12, raw & 0xFFF
    if not 0 < delay < 3000:
        return None
    return delay + 529, max(0, padding - 529)


def _read_native(path: Path) -> tuple[np.ndarray, int]:
    if video.is_video(path):
        try:
            x, sr = video.read(path, MAX_MINUTES * 60)
        except video.NoSound:
            raise AudioError("В этом видео нет звука.") from None
        if x is None:
            raise AudioError(TOO_LONG)
        return x, sr
    with AudioFile(str(path)) as fh:
        sr = int(fh.samplerate)
        if fh.frames > MAX_MINUTES * 60 * sr:
            raise AudioError(TOO_LONG)
        x = fh.read(fh.frames)
    if path.suffix.lower() == ".mp3":
        gap = _lame_gap(path)
        if gap and x.shape[1] > sum(gap) + sr // 10:
            x = x[:, gap[0] : x.shape[1] - gap[1]]
    return x, sr


def _read_ffmpeg(path: Path) -> tuple[np.ndarray, int]:
    raw = ffmpeg.run(["-i", str(path), "-map", "0:a:0", "-ac", "2", "-ar", "44100", "-f", "f32le", "-"])
    return np.frombuffer(raw, dtype="<f4").reshape(-1, 2).T, 44100


def load(path: Path) -> tuple[np.ndarray, int, int]:
    """Вернуть (стерео float32 (2, N), рабочая частота, исходная частота)."""
    if path.suffix.lower() not in SUPPORTED:
        raise AudioError(WRONG_TYPE)
    try:
        x, sr = _read_native(path)
    except AudioError:
        raise
    except Exception as native_error:
        if ffmpeg.find() is None:
            raise AudioError("Не удалось прочитать файл: он повреждён или это не аудио.") from native_error
        try:
            x, sr = _read_ffmpeg(path)
        except Exception as error:
            raise AudioError("Не удалось прочитать файл: он повреждён или это не аудио.") from error
    if x.shape[1] < sr // 10:
        raise AudioError("В файле нет звука или он короче 0,1 секунды.")
    if x.shape[0] == 1:
        x = np.repeat(x, 2, axis=0)
    x = np.nan_to_num(np.ascontiguousarray(x[:2], dtype=np.float32))
    target = working_rate(sr)
    return (tempo.resample(x, target, sr) if target != sr else x), target, sr
