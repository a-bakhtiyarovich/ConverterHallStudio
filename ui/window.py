"""Отдельное окно программы и системные окна выбора файла.

Окно выбора, которое показывает сам WebView2 по <input type="file">, на некоторых
ПК сразу закрывается. Поэтому в отдельном окне файл выбирается средствами Windows,
а страница получает готовый результат через window.pywebview.api.
"""
from __future__ import annotations

import ctypes
import os
import traceback
from pathlib import Path
from typing import Callable

import webview

import paths
from audio_io import ir_library, tags
from audio_io.decode import AudioError

from .server import STATIC, Studio

ICON = STATIC / "brand" / "wolfcorp.ico"
WIDTH, HEIGHT = 1656, 930  # основная часть и список песен; дальше размер меняет только человек
AUDIO_TYPES = ("Музыка и видео (*.mp3;*.wav;*.flac;*.mp4;*.mkv)", "Все файлы (*.*)")
HALL_TYPES = ("Импульс зала (*.wav)",)


class Bridge:
    """Методы, доступные странице. Имена с подчёркиванием наружу не видны."""

    def __init__(self, studio: Studio):
        self._studio = studio
        self._window = None

    def _pick(self, types: tuple[str, ...], many: bool = False) -> list[Path]:
        chosen = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=many, file_types=types)
        return [Path(p) for p in ([chosen] if isinstance(chosen, str) else chosen or [])]

    @staticmethod
    def _answer(work: Callable[[], dict | None]) -> dict:
        try:
            return {"result": work()}
        except (AudioError, ValueError, OSError) as error:
            return {"error": str(error)}
        except Exception:
            traceback.print_exc()
            return {"error": f"Не удалось открыть файл. {paths.DETAILS}"}

    def _describe(self, path: Path) -> dict:
        # по этой же тройке страница узнаёт перетащенные файлы, чтобы не добавить песню дважды
        about = path.stat()
        return {"token": self._studio.add_source(path, path.name), "name": path.name,
                "seconds": round(tags.seconds(path)), "key": f"{path.name}|{about.st_size}|{about.st_mtime_ns // 1_000_000}"}

    def pick_audio(self) -> dict:
        """Показать окно выбора и вернуть список файлов; пустой, если передумали."""
        return self._answer(lambda: [self._describe(p) for p in self._pick(AUDIO_TYPES, many=True)])

    def pick_hall(self) -> dict:
        def work():
            path = next(iter(self._pick(HALL_TYPES)), None)
            if path is None:
                return None
            added = ir_library.add_user(path.name, path.read_bytes())
            return {"id": added, "irs": ir_library.listing(), "name": path.name}

        return self._answer(work)


def show(studio: Studio, url: str) -> None:
    """Открыть окно; возвращается, когда его закрыли."""
    from webview.platforms import winforms

    if not winforms.is_chromium:  # иначе pywebview молча взял бы движок Internet Explorer
        raise RuntimeError("в Windows нет компонента Microsoft WebView2")
    port = os.environ.get("CHS_DEBUG_PORT")  # для проверок: управлять страницей из теста
    if port:
        webview.settings["REMOTE_DEBUGGING_PORT"] = int(port)
    bridge = Bridge(studio)
    screen = webview.screens[0]
    bridge._window = webview.create_window(
        paths.NAME, url, js_api=bridge, width=min(WIDTH, screen.width - 20), height=min(HEIGHT, screen.height - 60), min_size=(760, 600), background_color="#0a0b0c"
    )
    # без своего имени Windows показала бы на панели задач значок Python
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WolfCorp.CarrozzeriaHallStudio")
    # по этой отметке установщик видит, что программа открыта, и просит её закрыть
    mark = ctypes.windll.kernel32.CreateMutexW(None, False, "WolfCorp.CarrozzeriaHallStudio") if paths.INSTALLED else None
    webview.start(icon=str(ICON))
    if mark:
        ctypes.windll.kernel32.CloseHandle(mark)
