"""Версия программы и папки, в которые она пишет.

Из исходников всё лежит рядом с кодом. У установленной программы песни попадают
в «Музыку», а настройки — в профиль Windows: обновление и удаление их не трогают.
"""
from __future__ import annotations

import ctypes
import os
import sys
import uuid
from pathlib import Path

NAME = "Carrozzeria Hall Studio"
VERSION = "1.1.0"
UPDATES = "https://github.com/a-bakhtiyarovich/ConverterHallStudio/releases/latest"

INSTALLED = bool(getattr(sys, "frozen", False))


def _music() -> Path:
    """Папка «Музыка»: её могли перенести на другой диск, поэтому спрашиваем Windows."""
    known = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("4BD8D571-6D19-48D3-BE97-422220080E43").bytes_le)
    found = ctypes.c_wchar_p()
    failed = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(known), 0, None, ctypes.byref(found))
    path = found.value
    ctypes.windll.ole32.CoTaskMemFree(found)
    return Path(path) if not failed and path else Path.home() / "Music"


if INSTALLED:
    HOME = os.environ.get("CHS_HOME")  # для проверок: не трогать папки пользователя
    DATA = Path(HOME) if HOME else Path(os.environ.get("LOCALAPPDATA") or Path.home()) / NAME
    OUTPUT = DATA / "songs" if HOME else _music() / NAME
    PLACE = f"Готовые файлы: «Музыка», папка {NAME}"
    DETAILS = f"Подробности — в файле {DATA / 'log.txt'}"
else:
    DATA = Path(__file__).resolve().parent
    OUTPUT = DATA / "output"
    PLACE = "Готовые файлы попадают в папку output"
    DETAILS = "Подробности — в чёрном окне программы."
