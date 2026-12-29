"""macOS: те же дела, что в windows.py, средствами самой системы."""
from __future__ import annotations

import re
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

FFMPEG_INSTALL = "brew install ffmpeg"
WINDOW_ICON = False  # значок берётся из самой программы (.app)
TITLE_BAR = 32
# меню вверху экрана; к «О программе», «Скрыть» и «Завершить» pywebview сам добавит имя программы
WINDOW_WORDS = {
    "cocoa.menu.about": "О программе",
    "cocoa.menu.services": "Службы",
    "cocoa.menu.view": "Вид",
    "cocoa.menu.edit": "Правка",
    "cocoa.menu.hide": "Скрыть",
    "cocoa.menu.hideOthers": "Скрыть остальные",
    "cocoa.menu.showAll": "Показать все",
    "cocoa.menu.quit": "Завершить",
    "cocoa.menu.fullscreen": "Во весь экран",
    "cocoa.menu.cut": "Вырезать",
    "cocoa.menu.copy": "Копировать",
    "cocoa.menu.paste": "Вставить",
    "cocoa.menu.selectAll": "Выбрать все",
}


def music_folder() -> Path:
    return Path.home() / "Music"  # Finder показывает её как «Музыка»


def data_root() -> Path:
    return Path.home() / "Library" / "Application Support"


def parse_free_memory(report: str) -> float:
    """Свободная память по отчёту vm_stat: пустая и та, которую система отдаст сразу."""
    size = re.search(r"page size of (\d+) bytes", report)
    pages = {name: int(count) for name, count in re.findall(r"^Pages ([\w ]+):\s+(\d+)\.", report, re.M)}
    ready = sum(pages.get(name, 0) for name in ("free", "inactive", "speculative"))
    return ready * int(size.group(1)) / 2**30 if size and ready else 4.0


def free_memory_gb() -> float:
    try:
        done = subprocess.run(["/usr/bin/vm_stat"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return 4.0
    return parse_free_memory(done.stdout)


def open_folder(path: Path) -> None:
    subprocess.run(["/usr/bin/open", str(path)], check=True)


def message(title: str, text: str) -> None:
    # текст идёт отдельными словами команды, а не внутри скрипта: кавычки в нём ничего не сломают
    script = ["on run argv", 'display dialog (item 2 of argv) with title (item 1 of argv) buttons {"ОК"} default button 1', "end run"]
    subprocess.run(["/usr/bin/osascript", *(part for line in script for part in ("-e", line)), title, text], capture_output=True)


def ffmpeg_places() -> list[Path]:
    """Программа, открытая из Finder, не видит PATH терминала, поэтому Homebrew проверяем сами."""
    return [Path("/opt/homebrew/bin/ffmpeg"), Path("/usr/local/bin/ffmpeg")]


def window_room(screen) -> tuple[int, int]:
    """Сколько места для окна: без строки меню, Dock и заголовка самого окна."""
    from AppKit import NSScreen

    free = NSScreen.screens()[0].visibleFrame().size
    return int(free.width) - 20, int(free.height) - TITLE_BAR


def check_window() -> None:
    """Движок страниц (WebKit) есть в каждой macOS."""


@contextmanager
def running(installed: bool) -> Iterator[None]:
    yield
