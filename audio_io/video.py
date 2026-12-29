"""Звук из видео MP4 и MKV: картинка не раскодируется и никуда не сохраняется."""
from __future__ import annotations

from pathlib import Path

import av
import numpy as np
from av.stream import Disposition

SUFFIXES = (".mp4", ".mkv")
CODECS = {"aac": "AAC", "mp3": "MP3", "ac3": "AC-3", "eac3": "E-AC-3", "dts": "DTS", "opus": "Opus", "vorbis": "Vorbis",
          "flac": "FLAC", "alac": "ALAC", "truehd": "TrueHD"}
COVERS = {"mjpeg": "image/jpeg", "png": "image/png"}


class NoSound(Exception):
    """В видео нет ни одной звуковой дорожки."""


def is_video(path: Path) -> bool:
    return path.suffix.lower() in SUFFIXES


def _sound(container):
    """Главная звуковая дорожка: в MKV их бывает несколько."""
    stream = container.streams.best("audio")
    if stream is None:
        raise NoSound
    return stream


def _length(container, stream) -> float:
    if stream.duration:
        return float(stream.duration * stream.time_base)
    return (container.duration or 0) / av.time_base


def seconds(path: Path) -> float:
    with av.open(str(path)) as container:
        return _length(container, _sound(container))


def about(path: Path) -> dict:
    """Название, исполнитель и качество звука."""
    with av.open(str(path)) as container:
        stream, words = _sound(container), {k.lower(): v for k, v in container.metadata.items()}
        length, bitrate = _length(container, stream), stream.bit_rate or 0
        if not bitrate and length:  # MKV не хранит битрейт, считаем по самим данным
            bitrate = sum(packet.size for packet in container.demux(stream)) * 8 / length
        name = stream.codec_context.name
        return {
            "title": words.get("title", ""), "artist": words.get("artist", ""), "album": words.get("album", ""),
            "bitrate": int(bitrate), "codec": CODECS.get(name, "PCM" if name.startswith("pcm_") else name.upper()),
        }


def cover(path: Path) -> tuple[str, bytes] | None:
    """Обложка, если она вложена в файл отдельной картинкой."""
    with av.open(str(path)) as container:
        for stream in container.streams.video:
            if stream.disposition & Disposition.attached_pic and stream.codec_context.name in COVERS:
                for packet in container.demux(stream):
                    if packet.size:
                        return COVERS[stream.codec_context.name], bytes(packet)
    return None


def read(path: Path, max_seconds: float) -> tuple[np.ndarray | None, int]:
    """Вернуть (float32 (каналы, N), частота); вместо звука None, если он длиннее max_seconds."""
    parts, total, sr, resampler = [], 0, 0, None
    with av.open(str(path)) as container:
        stream = _sound(container)
        if _length(container, stream) > max_seconds:
            return None, 0
        stream.thread_type = "AUTO"

        def keep(frames) -> None:
            nonlocal total
            for frame in frames:
                parts.append(frame.to_ndarray())
                total += frame.samples

        for packet in container.demux(stream):
            try:
                frames = packet.decode()
            except av.error.InvalidDataError:
                continue  # испорченный кусочек пропускаем, как это делают плееры
            for frame in frames:
                if resampler is None:
                    # частоту берём у готового звука: у HE-AAC в заголовке она вдвое ниже
                    sr, layout = frame.sample_rate, "mono" if frame.layout.nb_channels == 1 else "stereo"
                    resampler = av.AudioResampler("fltp", layout, sr)
                keep(resampler.resample(frame))
            if sr and total > max_seconds * sr:
                return None, 0
        if resampler is not None:
            keep(resampler.resample(None))
    if not parts:
        raise ValueError("звук не раскодировался")
    return np.concatenate(parts, axis=1), sr
