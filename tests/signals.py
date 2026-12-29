"""Тестовые сигналы: синус, свип, короткий «трек» и видео с этим треком."""
from fractions import Fraction
from pathlib import Path

import av
import numpy as np


def sine(freq: float, seconds: float, sr: int = 44100, level: float = 0.5) -> np.ndarray:
    t = np.arange(int(seconds * sr)) / sr
    return np.repeat((level * np.sin(2 * np.pi * freq * t))[None], 2, 0).astype(np.float32)


def sweep(seconds: float = 6.0, sr: int = 44100, level: float = 0.5) -> np.ndarray:
    t = np.arange(int(seconds * sr)) / sr
    k = np.log(18000 / 20) / seconds
    return np.repeat((level * np.sin(2 * np.pi * 20 * (np.exp(k * t) - 1) / k))[None], 2, 0).astype(np.float32)


def track(seconds: float = 10.0, sr: int = 44100, level: float = 0.98) -> np.ndarray:
    """Бочка, бас, хэт и аккорд в стерео — громко, как современный трек."""
    n = int(seconds * sr)
    t = np.arange(n) / sr
    rng = np.random.default_rng(7)
    beat = t % 0.5
    kick = np.sin(2 * np.pi * (45 * beat + 6 * (1 - np.exp(-beat * 30)))) * np.exp(-beat * 9)
    bass = 0.6 * np.sin(2 * np.pi * 55 * t) * (beat > 0.15)
    hat = rng.standard_normal(n) * np.exp(-(t % 0.25) * 60) * 0.25
    chord = [0.16 * sum(np.sin(2 * np.pi * f * t + p) for f in (220, 277.2, 329.6, 440)) for p in (0.0, 1.1)]
    x = np.stack([kick + bass + hat + chord[0], kick + bass - 0.6 * hat + chord[1]])
    return np.clip(x / np.abs(x).max() * level * 1.3, -level, level).astype(np.float32)


def video(path: Path, x: np.ndarray | None, sr: int = 44100, codec: str = "aac", layout: str = "stereo",
          bitrate: int = 192_000, words: dict | None = None) -> None:
    """Записать MP4 или MKV: серая картинка 64×64 и звук x (каналы, N); None — видео без звука."""
    with av.open(str(path), "w") as box:
        box.metadata.update(words or {})
        picture = box.add_stream("mpeg4", rate=10)
        picture.width, picture.height, picture.pix_fmt = 64, 64, "yuv420p"
        sound = box.add_stream(codec, rate=sr, layout=layout, bit_rate=bitrate) if x is not None else None
        for n in range(20):
            frame = av.VideoFrame.from_ndarray(np.full((96, 64), 128, np.uint8), format="yuv420p")
            frame.pts, frame.time_base = n, Fraction(1, 10)
            box.mux(picture.encode(frame))
        box.mux(picture.encode(None))
        if sound is None:
            return
        fifo = av.AudioFifo()
        whole = av.AudioFrame.from_ndarray(np.ascontiguousarray(x, np.float32), format="fltp", layout=layout)
        whole.sample_rate, whole.pts, whole.time_base = sr, 0, Fraction(1, sr)
        fifo.write(whole)
        sound.codec_context.open(strict=False)
        size = sound.codec_context.frame_size or 1024
        shape = av.AudioResampler(sound.codec_context.format.name, layout, sr)
        while (frame := fifo.read(size, partial=True)) is not None:
            for ready in shape.resample(frame):
                box.mux(sound.encode(ready))
        box.mux(sound.encode(None))
