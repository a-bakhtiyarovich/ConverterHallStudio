"""Версия программы и папки, в которые она пишет.

Из исходников всё лежит рядом с кодом. У установленной программы песни попадают
в «Музыку», а настройки — в профиль пользователя: обновление и удаление их не трогают.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import system

NAME = "Carrozzeria Hall Studio"
VERSION = "1.1.0"
UPDATES = "https://github.com/a-bakhtiyarovich/ConverterHallStudio/releases/latest"

INSTALLED = bool(getattr(sys, "frozen", False))

if INSTALLED:
    HOME = os.environ.get("CHS_HOME")  # для проверок: не трогать папки пользователя
    DATA = Path(HOME) if HOME else system.data_root() / NAME
    OUTPUT = DATA / "songs" if HOME else system.music_folder() / NAME
    PLACE = f"Готовые файлы: «Музыка», папка {NAME}"
    DETAILS = f"Подробности — в файле {DATA / 'log.txt'}"
else:
    DATA = Path(__file__).resolve().parent
    OUTPUT = DATA / "output"
    PLACE = "Готовые файлы попадают в папку output"
    DETAILS = "Подробности — в чёрном окне программы."
