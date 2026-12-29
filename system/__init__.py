"""Всё, о чём программа просит саму систему. Остальной код у Windows и macOS общий."""
import sys

MAC = sys.platform == "darwin"

if MAC:
    from .mac import (FFMPEG_INSTALL, WINDOW_ICON, WINDOW_WORDS, check_window, data_root, ffmpeg_places, free_memory_gb,
                      message, music_folder, open_folder, running, window_room)
else:
    from .windows import (FFMPEG_INSTALL, WINDOW_ICON, WINDOW_WORDS, check_window, data_root, ffmpeg_places, free_memory_gb,
                          message, music_folder, open_folder, running, window_room)

__all__ = ["MAC", "FFMPEG_INSTALL", "WINDOW_ICON", "WINDOW_WORDS", "check_window", "data_root", "ffmpeg_places",
           "free_memory_gb", "message", "music_folder", "open_folder", "running", "window_room"]
