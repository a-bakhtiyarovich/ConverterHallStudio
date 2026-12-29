"""Сквозная проверка: сделать MP3, обработать всеми пресетами, открыть результат.

python -m tests.smoke_test                  на созданном треке
python -m tests.smoke_test "C:\\путь\\песня.mp3"  на своём файле
"""
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from mutagen.mp3 import MP3

from audio_io import decode, encode, export
from dsp import limiter
from dsp.params import PRESETS
from tests import signals


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    bad = 0
    with tempfile.TemporaryDirectory(prefix="проверка студии ") as tmp:
        root = Path(tmp)
        if len(sys.argv) > 1:
            sources = [Path(sys.argv[1])]
        else:
            sources = [root / "тестовый трек.mp3", root / "свип 20 Гц — 18 кГц.mp3"]
            encode.write_mp3(sources[0], signals.track(20), 44100, "320")
            encode.write_mp3(sources[1], signals.sweep(8), 44100, "320")
        print("MP3 пишет:", encode.encoder_name())
        for source in sources:
            x, sr, _ = decode.load(source)
            print(f"\n{source.name}: {x.shape[1] / sr:.1f} с, пик {limiter.true_peak_max(x):+.2f} дБ")
            for name, p in PRESETS.items():
                started = time.time()
                r = export.export(source, source.name, x, sr, p, name, "320", True, root / "output")
                y, y_sr, _ = decode.load(r.path)
                info = MP3(r.path).info
                n = min(x.shape[1], y.shape[1])
                changed = np.sqrt(np.mean((x[:, :n] - y[:, :n]) ** 2)) / np.sqrt(np.mean(x[:, :n] ** 2))
                ok = y_sr == sr and abs(info.bitrate - 320000) < 100 and r.file_peak_db <= 0 and np.isfinite(y).all()
                ok = ok and (name == "Reset" or changed > 0.05)
                bad += not ok
                print(f"  {'OK ' if ok else 'СБОЙ'} {name:17s} {y.shape[1] / sr:6.1f} с  отличие {changed * 100:4.0f} %  "
                      f"{r.lufs:6.1f} LUFS  пик MP3 {r.file_peak_db:+.2f} дБ  ({time.time() - started:.1f} с)")
    print("\nИтог:", "всё в порядке" if not bad else f"сбоев: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
