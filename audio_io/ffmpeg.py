"""Поиск FFmpeg. Он не обязателен: без него MP3 пишет встроенный кодировщик LAME."""
from __future__ import annotations

import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

INSTALL_COMMAND = "winget install --id Gyan.FFmpeg --exact"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _candidates() -> list[Path]:
    found: list[Path] = []
    custom = os.environ.get("CHS_FFMPEG")
    if custom:
        found.append(Path(custom))
    on_path = shutil.which("ffmpeg")
    if on_path:
        found.append(Path(on_path))
    # winget кладёт ссылку сюда, но уже открытые окна ещё не видят новый PATH
    local = os.environ.get("LOCALAPPDATA")
    if local:
        root = Path(local) / "Microsoft" / "WinGet"
        found.append(root / "Links" / "ffmpeg.exe")
        found += sorted(root.glob("Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe"), reverse=True)
    return found


@lru_cache(maxsize=1)
def find() -> str | None:
    """Путь к ffmpeg, который умеет писать MP3, или None."""
    for path in _candidates():
        if not path.is_file():
            continue
        try:
            done = subprocess.run(
                [str(path), "-hide_banner", "-encoders"], capture_output=True, timeout=20, creationflags=NO_WINDOW
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if done.returncode == 0 and b"libmp3lame" in done.stdout:
            return str(path)
    return None


def run(args: list[str], data: bytes | memoryview | None = None) -> bytes:
    """Запустить ffmpeg и вернуть stdout; при ошибке — понятное исключение."""
    exe = find()
    if exe is None:
        raise RuntimeError("FFmpeg не найден. Установка: " + INSTALL_COMMAND)
    command = [exe, "-hide_banner", "-nostdin", "-loglevel", "error", *args]
    done = subprocess.run(command, input=data, capture_output=True, creationflags=NO_WINDOW)
    if done.returncode != 0:
        raise RuntimeError("FFmpeg: " + done.stderr.decode("utf-8", "replace").strip()[-400:])
    return done.stdout
