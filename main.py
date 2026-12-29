"""Запуск Carrozzeria Hall Studio.

python main.py            окно программы
python main.py --browser  открыть в браузере
python main.py --no-open  только сервер (для проверки)
"""
from __future__ import annotations

import argparse
import ctypes
import socket
import sys
import threading
import time
import webbrowser

import uvicorn

import paths
from audio_io import encode, ffmpeg
from ui.server import create_app

PORT = 8760


def free_port(preferred: int) -> int:
    for port in (preferred, 0):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
                return probe.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("Нет свободного порта")


def message(text: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, text, paths.NAME, 0x40040)


def main() -> int:
    if paths.INSTALLED:  # у программы без чёрного окна сообщения идут в файл
        paths.DATA.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(paths.DATA / "log.txt", "w", encoding="utf-8", buffering=1)
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=paths.NAME)
    parser.add_argument("--browser", action="store_true", help="открыть в браузере вместо отдельного окна")
    parser.add_argument("--no-open", action="store_true", help="только запустить сервер")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()

    app = create_app()
    port = free_port(args.port)
    url = f"http://127.0.0.1:{port}/"
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    worker = threading.Thread(target=server.run, daemon=True)
    worker.start()
    while not server.started:
        if not worker.is_alive():
            print("Сервер не запустился.")
            return 1
        time.sleep(0.05)

    print(paths.NAME, paths.VERSION, url)
    print("MP3 пишет:", encode.encoder_name())
    if ffmpeg.find() is None:
        print("FFmpeg не найден — это не мешает. Поставить при желании:", ffmpeg.INSTALL_COMMAND)

    try:
        opened = False
        if not args.browser and not args.no_open:
            try:
                from ui import window

                window.show(app.state.studio, url)
                opened = True
            except Exception as error:
                print("Отдельное окно не открылось, включаю браузер:", error)
        if not opened:
            if not args.no_open:
                webbrowser.open(url)
            if paths.INSTALLED and not args.no_open:
                message("Программа открыта в браузере: для своего окна ей нужен компонент Microsoft WebView2.\n\n"
                        "Когда закончите, нажмите «ОК», и она закроется.")
                return 0
            print("Чтобы закрыть программу, закройте это окно.")
            while worker.is_alive():
                worker.join(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.should_exit = True
        worker.join(5)
        app.state.studio.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
