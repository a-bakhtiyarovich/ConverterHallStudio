"""Локальный сервер: отдаёт страницу, звук для предпрослушивания и делает экспорт."""
from __future__ import annotations

import ctypes
import os
import secrets
import shutil
import tempfile
import threading
import time
import traceback
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

import paths
from audio_io import decode, encode, export, ffmpeg, ir_library, tags
from dsp import chain, limiter, loudness, tempo
from dsp.params import PRESETS, RANGES, Params

from .my_presets import DRAFT, MAX_NAME, MyPresets

STATIC = Path(__file__).resolve().parent / "static"
OUTPUT = paths.OUTPUT
MY_PRESETS = paths.DATA / "settings" / "my_presets.json"
MAX_UPLOAD = 1024 * 1024 * 1024
KEEP_TRACKS = 2
GB_PER_MINUTE = 0.3  # память на минуту песни во время обработки, измерено


class Track:
    def __init__(self, path: Path, name: str):
        self.id = secrets.token_hex(8)
        self.path = path
        self.name = name
        self.audio, self.sr, self.source_sr = decode.load(path)
        self.tags = tags.read(path)
        self.lufs = loudness.integrated_lufs(self.audio, self.sr)
        self.true_peak = limiter.true_peak_max(self.audio)
        self.generation = 0
        self._tempo_lock = threading.Lock()
        self._tempo_cache: tuple[tuple, np.ndarray] | None = None

    def at_tempo(self, p: Params) -> np.ndarray:
        """Звук после смены темпа; последний вариант хранится, чтобы не считать дважды."""
        key = (p.tempo_mode, p.effective_speed, p.effective_pitch)
        if not p.tempo_on or key[1:] == (1.0, 0.0):
            return self.audio
        with self._tempo_lock:
            if self._tempo_cache is None or self._tempo_cache[0] != key:
                self._tempo_cache = None
                self._tempo_cache = (key, tempo.process(self.audio, self.sr, *key))
            return self._tempo_cache[1]

    def info(self) -> dict:
        return {
            "id": self.id, "name": self.name, "sr": self.sr, "source_sr": self.source_sr,
            "frames": int(self.audio.shape[1]), "duration": self.audio.shape[1] / self.sr,
            "lufs": round(self.lufs, 2), "true_peak": round(self.true_peak, 2), **self.tags,
        }


def free_memory_gb() -> float:
    """Свободная оперативная память."""
    status = (ctypes.c_ulonglong * 8)()
    ctypes.cast(status, ctypes.POINTER(ctypes.c_ulong))[0] = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(status):
        return 4.0
    return status[2] / 2**30


class Queue:
    """Сколько минут музыки обрабатывать одновременно: длинные записи занимают гигабайты."""

    def __init__(self, minutes: float):
        self.limit, self.busy = minutes, 0.0
        self.changed = threading.Condition()

    @contextmanager
    def place(self, minutes: float):
        with self.changed:
            # очень длинная песня всё равно пройдёт, но в одиночку
            self.changed.wait_for(lambda: self.busy == 0 or self.busy + minutes <= self.limit)
            self.busy += minutes
        try:
            yield
        finally:
            with self.changed:
                self.busy -= minutes
                self.changed.notify_all()


@dataclass(frozen=True)
class Source:
    """Файл из списка песен: свой путь на диске или временная копия."""

    path: Path
    name: str
    temporary: bool


class Studio:
    """Загруженные треки и задания экспорта."""

    def __init__(self, output: Path):
        self.output = output
        # остатки прошлых запусков, если программу закрыли крестиком чёрного окна
        for old in Path(tempfile.gettempdir()).glob("carrozzeria-hall-*"):
            if time.time() - old.stat().st_mtime > 2 * 86400:
                shutil.rmtree(old, ignore_errors=True)
        self.temp = Path(tempfile.mkdtemp(prefix="carrozzeria-hall-"))
        self.tracks: OrderedDict[str, Track] = OrderedDict()
        self.sources: dict[str, Source] = {}
        self.jobs: dict[str, dict] = {}
        self.queue = Queue(max(5.0, free_memory_gb() / 2 / GB_PER_MINUTE))
        self.lock = threading.Lock()

    def add(self, track: Track) -> None:
        with self.lock:
            self.tracks[track.id] = track
            while len(self.tracks) > KEEP_TRACKS:
                self.tracks.popitem(last=False)

    def temp_path(self, name: str) -> Path:
        suffix = Path(name).suffix.lower()
        if suffix not in decode.SUPPORTED:
            raise decode.AudioError(decode.WRONG_TYPE)
        return self.temp / f"{secrets.token_hex(8)}{suffix}"

    def add_source(self, path: Path, name: str, temporary: bool = False) -> str:
        """Запомнить файл и вернуть его номер: путей страница не знает и не присылает."""
        token = secrets.token_hex(8)
        self.sources[token] = Source(path, name, temporary)
        return token

    def source(self, token: str) -> Source:
        found = self.sources.get(token)
        if found is None:
            raise HTTPException(404, "Файла больше нет в списке. Добавьте его ещё раз.")
        if not found.path.exists():
            raise decode.AudioError("Файл не найден: его перенесли или удалили.")
        return found

    def drop_source(self, token: str) -> None:
        found = self.sources.pop(token, None)
        if found and found.temporary:
            found.path.unlink(missing_ok=True)

    def open_source(self, token: str) -> Track:
        """Открыть для прослушивания: работаем с копией, оригинал не трогаем."""
        found = self.source(token)
        copy = self.temp_path(found.name)
        shutil.copyfile(found.path, copy)
        try:
            track = Track(copy, found.name)
        except BaseException:
            copy.unlink(missing_ok=True)
            raise
        self.add(track)
        return track

    def get(self, track_id: str) -> Track:
        track = self.tracks.get(track_id)
        if track is None:
            raise HTTPException(404, "Трек больше не загружен. Откройте файл ещё раз.")
        return track

    def start_job(self, work: Callable[[Callable[[float, str], None]], export.ExportReport]) -> str:
        """Запустить экспорт в фоне; за ходом следят через /api/jobs."""
        job_id = secrets.token_hex(6)
        job = self.jobs[job_id] = {"state": "running", "progress": 0.0, "text": "Начинаю"}

        def run() -> None:
            try:
                r = work(lambda share, text: job.update(progress=round(share, 3), text=text))
                job.update(state="done", progress=1.0, file=r.path.name, path=str(r.path), seconds=r.seconds,
                           size=r.path.stat().st_size, lufs=round(r.lufs, 1), peak=round(r.file_peak_db, 2),
                           guard_db=round(r.guard_db, 1), limiting_db=round(r.max_reduction_db, 1),
                           tags_copied=r.tags_copied)
            except decode.AudioError as error:  # обычное дело: битый или не тот файл
                job.update(state="error", text=str(error))
            except (ValueError, RuntimeError, OSError) as error:
                traceback.print_exc()
                job.update(state="error", text=str(error))
            except Exception:
                traceback.print_exc()
                job.update(state="error", text=f"Экспорт не удался. {paths.DETAILS}")

        threading.Thread(target=run, daemon=True).start()
        return job_id

    def close(self) -> None:
        shutil.rmtree(self.temp, ignore_errors=True)


def planar(x: np.ndarray, sr: int) -> Response:
    """Отсчёты float32: сначала левый канал, потом правый."""
    data = np.ascontiguousarray(x, dtype="<f4").tobytes()
    return Response(data, media_type="application/octet-stream",
                    headers={"X-Sample-Rate": str(sr), "X-Frames": str(x.shape[1]), "Cache-Control": "no-store"})


def export_options(body: dict) -> tuple[Params, str, str, bool]:
    """Что просит страница: параметры звука, подпись в имени файла, формат, переносить ли теги."""
    fmt = str(body.get("format", "320"))
    if fmt not in encode.FORMATS:
        raise ValueError("Неизвестный формат файла.")
    label = ir_library.safe_name(str(body.get("label") or "Hall Studio"), "Hall Studio")[:40]
    return Params.from_dict(body.get("params")), label, fmt, bool(body.get("copy_tags", True))


def create_app(output: Path = OUTPUT, my_presets: Path | None = None) -> FastAPI:
    app = FastAPI(title="Carrozzeria Hall Studio", docs_url=None, redoc_url=None, openapi_url=None)
    studio = Studio(output)
    app.state.studio = studio
    mine = MyPresets(my_presets or MY_PRESETS)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        # чужая веб-страница не сможет поставить этот заголовок без разрешения браузера
        if request.method != "GET" and request.headers.get("x-studio") != "1":
            return JSONResponse({"detail": "Запрос не из окна программы."}, 403)
        response = await call_next(request)
        if not request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.exception_handler(decode.AudioError)
    @app.exception_handler(ValueError)
    async def readable(_: Request, error: Exception):
        return JSONResponse({"detail": str(error)}, 400)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/config")
    def config():
        irs = ir_library.listing()
        own = mine.to_dict()
        for p in (*own["saved"].values(), own["draft"]):
            if p and p["ir_id"] not in {i["id"] for i in irs}:  # свой WAV убрали из папки
                p["ir_id"] = Params.ir_id
        return {
            "ranges": RANGES,
            "presets": {name: p.to_dict() for name, p in PRESETS.items()},
            "mine": own, "draft_name": DRAFT, "name_length": MAX_NAME,
            "irs": irs,
            "formats": list(encode.FORMATS),
            "limiter": {"phases": limiter.TP_PHASES.tolist(), "lookahead_ms": limiter.LOOKAHEAD_MS,
                        "hold_ms": limiter.HOLD_MS, "release_db_per_s": limiter.RELEASE_DB_PER_S},
            "version": paths.VERSION, "updates": paths.UPDATES, "place": paths.PLACE,
            "encoder": encode.encoder_name(),
            "ffmpeg": {"found": ffmpeg.find() is not None, "install": ffmpeg.INSTALL_COMMAND},
            "output": str(studio.output),
        }

    @app.post("/api/presets/draft")
    def keep_draft(body: dict):
        mine.set_draft(Params.from_dict(body))
        return {"ok": True}

    @app.post("/api/presets")
    def save_preset(body: dict):
        name = mine.save(str(body.get("name") or ""), Params.from_dict(body.get("params")))
        return {"name": name, "saved": mine.to_dict()["saved"]}

    @app.delete("/api/presets")
    def delete_preset(name: str):
        mine.delete(name)
        return {"saved": mine.to_dict()["saved"]}

    async def receive(request: Request, name: str) -> Path:
        """Принять файл со страницы во временную папку."""
        path, size = studio.temp_path(name), 0
        try:
            with open(path, "wb") as fh:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_UPLOAD:
                        raise decode.AudioError("Файл больше 1 ГБ.")
                    fh.write(chunk)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return path

    @app.post("/api/tracks")
    async def upload(request: Request, name: str):
        path = await receive(request, name)
        try:
            track = await run_in_threadpool(Track, path, name)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        studio.add(track)
        return track.info()

    @app.post("/api/files")
    async def add_file(request: Request, name: str):
        return {"token": studio.add_source(await receive(request, name), name, temporary=True)}

    @app.post("/api/files/{token}/open")
    def open_file(token: str):
        return studio.open_source(token).info()

    @app.post("/api/files/{token}/export")
    def export_file(token: str, body: dict):
        found, (p, label, fmt, copy_tags) = studio.source(token), export_options(body)

        def work(report):
            try:
                report(0.0, "Ждёт очереди")
                with studio.queue.place(tags.seconds(found.path) / 60 or 5.0):
                    x, sr, _ = decode.load(found.path)
                    return export.export(found.path, found.name, x, sr, p, label, fmt, copy_tags, studio.output, report)
            finally:
                if found.temporary:
                    studio.drop_source(token)

        return {"job": studio.start_job(work)}

    @app.get("/api/tracks/{track_id}/pcm")
    def pcm(track_id: str, speed: float = 1.0, pitch: float = 0.0):
        track = studio.get(track_id)
        p = Params.from_dict({"tempo_on": True, "tempo_mode": "stretch", "speed": speed, "pitch": pitch})
        return planar(track.at_tempo(p), track.sr)

    @app.get("/api/ir")
    def ir(id: str, sr: int, decay: float = 100.0):
        if sr not in (44100, 48000):
            raise ValueError("Частота должна быть 44100 или 48000.")
        return planar(ir_library.prepared(id, sr, min(100.0, max(20.0, decay))), sr)

    @app.post("/api/ir")
    async def add_ir(request: Request, name: str):
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > ir_library.MAX_BYTES:
                raise decode.AudioError("Файл импульса больше 80 МБ.")
        added = await run_in_threadpool(ir_library.add_user, name, bytes(data))
        return {"id": added, "irs": ir_library.listing()}

    @app.post("/api/tracks/{track_id}/analyze")
    def analyze(track_id: str, body: dict):
        track, p = studio.get(track_id), Params.from_dict(body)
        track.generation += 1
        mine = track.generation
        response = ir_library.prepared(p.ir_id, track.sr, p.reverb_decay) if p.reverb_on and p.reverb_mix > 0 else None
        try:
            result = chain.render(track.audio, track.sr, p, response, source=track.at_tempo(p),
                                  cancelled=lambda: track.generation != mine, measure_only=True)
        except chain.Cancelled:
            return {"stale": True}
        return {"stale": False, "guard_db": result.guard_db, "lufs": round(result.lufs, 2),
                "limiting_db": round(result.max_reduction_db, 2)}

    @app.post("/api/tracks/{track_id}/export")
    def start_export(track_id: str, body: dict):
        track, (p, label, fmt, copy_tags) = studio.get(track_id), export_options(body)
        return {"job": studio.start_job(lambda report: export.export(
            track.path, track.name, track.audio, track.sr, p, label, fmt, copy_tags, studio.output, report,
            track.at_tempo(p)))}

    @app.get("/api/jobs/{job_id}")
    def job_state(job_id: str):
        job = studio.jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "Задание не найдено.")
        return job

    @app.post("/api/open-output")
    def open_output():
        studio.output.mkdir(parents=True, exist_ok=True)
        os.startfile(studio.output)
        return {"ok": True}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
