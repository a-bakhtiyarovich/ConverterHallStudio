"""Windows: папки, память, сообщения и отметка для установщика."""
from __future__ import annotations

import ctypes
import os
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

APP_ID = "WolfCorp.CarrozzeriaHallStudio"
FFMPEG_INSTALL = "winget install --id Gyan.FFmpeg --exact"
WINDOW_ICON = True  # значок окна задаёт сама программа
WINDOW_WORDS: dict[str, str] = {}  # своего меню у окна в Windows нет


def music_folder() -> Path:
    """Папка «Музыка»: её могли перенести на другой диск, поэтому спрашиваем Windows."""
    known = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("4BD8D571-6D19-48D3-BE97-422220080E43").bytes_le)
    found = ctypes.c_wchar_p()
    failed = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(known), 0, None, ctypes.byref(found))
    path = found.value
    ctypes.windll.ole32.CoTaskMemFree(found)
    return Path(path) if not failed and path else Path.home() / "Music"


def data_root() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home())


def free_memory_gb() -> float:
    """Свободная оперативная память."""
    status = (ctypes.c_ulonglong * 8)()
    ctypes.cast(status, ctypes.POINTER(ctypes.c_ulong))[0] = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(status):
        return 4.0
    return status[2] / 2**30


def open_folder(path: Path) -> None:
    os.startfile(path)


def message(title: str, text: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, text, title, 0x40040)


def ffmpeg_places() -> list[Path]:
    """winget кладёт ссылку сюда, но уже открытые окна ещё не видят новый PATH."""
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return []
    root = Path(local) / "Microsoft" / "WinGet"
    return [root / "Links" / "ffmpeg.exe",
            *sorted(root.glob("Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe"), reverse=True)]


def window_room(screen) -> tuple[int, int]:
    """Сколько места на экране для окна: ширина и высота."""
    return screen.width - 20, screen.height - 60


def check_window() -> None:
    """Без WebView2 pywebview молча взял бы движок Internet Explorer."""
    from webview.platforms import winforms

    if not winforms.is_chromium:
        raise RuntimeError("в Windows нет компонента Microsoft WebView2")


@contextmanager
def running(installed: bool) -> Iterator[None]:
    """Пока окно открыто."""
    # без своего имени Windows показала бы на панели задач значок Python
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    # по этой отметке установщик видит, что программа открыта, и просит её закрыть
    mark = ctypes.windll.kernel32.CreateMutexW(None, False, APP_ID) if installed else None
    try:
        yield
    finally:
        if mark:
            ctypes.windll.kernel32.CloseHandle(mark)
