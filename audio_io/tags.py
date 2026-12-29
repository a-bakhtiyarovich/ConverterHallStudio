"""Чтение тегов для экрана и перенос их из оригинала в готовый файл."""
from __future__ import annotations

from pathlib import Path

import mutagen
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, COMM, ID3, TALB, TIT2, TPE1, ID3NoHeaderError

from . import video

# Комментарий каждой готовой песни; прежний текст в этом поле заменяется
COMMENT = "www.wolf-corp.uz"

# После обработки эти поля стали бы неправдой: длина и громкость изменились
STALE_FRAMES = ("TLEN", "RVA2", "RVAD", "RGAD", "MLLT", "ETCO", "SYLT", "SYTC")


def read(path: Path) -> dict:
    """Название, исполнитель и сведения о потоке; пустые значения, если тегов нет."""
    info = {"title": "", "artist": "", "album": "", "cover": False, "bitrate": 0, "codec": ""}
    if video.is_video(path):
        return {**info, **video.about(path), "cover": video.cover(path) is not None}
    try:
        audio = mutagen.File(path, easy=True)
    except mutagen.MutagenError:
        return info
    if audio is None:
        return info
    info["bitrate"] = int(getattr(audio.info, "bitrate", 0) or 0)
    if audio.tags is not None and hasattr(audio.tags, "get"):
        for key in ("title", "artist", "album"):
            try:
                value = audio.tags.get(key)
            except (KeyError, ValueError):
                value = None
            if isinstance(value, (list, tuple)) and value:
                info[key] = str(value[0])
    if path.suffix.lower() == ".mp3":
        try:
            info["cover"] = bool(ID3(path).getall("APIC"))
        except mutagen.MutagenError:
            pass
    return info


def seconds(path: Path) -> float:
    """Длина по заголовку файла, без раскодирования; 0, если её не узнать."""
    try:
        return video.seconds(path) if video.is_video(path) else float(mutagen.File(path).info.length)
    except (mutagen.MutagenError, video.NoSound, AttributeError, ValueError, OSError):
        return 0.0


def copy(source: Path | None, target: Path, speed: float = 1.0) -> int:
    """Перенести теги и обложку (без source — только вписать комментарий). Вернуть число перенесённых полей."""
    return _copy_to_flac(source, target, speed) if target.suffix.lower() == ".flac" else _copy_to_mp3(source, target, speed)


def _copy_to_flac(source: Path | None, target: Path, speed: float) -> int:
    fields: dict[str, list[str]] = {}
    pictures: list[Picture] = []
    if source is None:
        pass
    elif source.suffix.lower() == ".mp3":
        try:
            tags = ID3(source)
        except ID3NoHeaderError:
            tags = ID3()
        easy = mutagen.File(source, easy=True).tags or {}
        fields = {key: [str(v) for v in easy[key]] for key in easy.keys()}
        lyrics = [f.text for f in tags.getall("USLT") if f.text]
        if lyrics:
            fields["lyrics"] = lyrics
        for frame in tags.getall("APIC"):
            picture = Picture()
            picture.type, picture.mime, picture.desc, picture.data = frame.type, frame.mime, frame.desc, frame.data
            pictures.append(picture)
    elif source.suffix.lower() == ".flac":
        original = FLAC(source)
        fields = {key: list(original[key]) for key in (original.tags.keys() if original.tags else ())}
        pictures = original.pictures
    elif video.is_video(source):
        info, image = read(source), video.cover(source)
        fields = {key: [info[key]] for key in ("title", "artist", "album") if info[key]}
        if image:
            picture = Picture()
            picture.type, (picture.mime, picture.data) = 3, image
            pictures.append(picture)

    ready = FLAC(target)
    for key, values in fields.items():
        name = key.lower()
        if name in ("length", "comment", "description") or name.startswith("replaygain"):
            continue
        if name == "bpm" and speed != 1.0:
            try:
                values = [str(round(float(values[0]) * speed))]
            except (ValueError, IndexError):
                continue
        ready[name] = values
    for picture in pictures:
        if len(picture.data) < 16_000_000:  # предел блока в самом формате FLAC
            ready.add_picture(picture)
    copied = len(ready.tags or ()) + len(ready.pictures)
    ready["comment"] = ready["description"] = COMMENT  # второе поле показывает Windows
    ready.save()
    return copied


def _copy_to_mp3(source: Path | None, target: Path, speed: float) -> int:
    """ID3v2.3 — его понимают магнитолы."""
    tags = ID3()
    if source is None:
        pass
    elif source.suffix.lower() == ".mp3":
        try:
            tags = ID3(source)
        except ID3NoHeaderError:
            tags = ID3()
    else:
        info = read(source)
        for frame, key in ((TIT2, "title"), (TPE1, "artist"), (TALB, "album")):
            if info[key]:
                tags.add(frame(encoding=3, text=info[key]))
        image = video.cover(source) if video.is_video(source) else None
        if image:
            tags.add(APIC(encoding=3, mime=image[0], type=3, desc="", data=image[1]))
    for name in STALE_FRAMES:
        tags.delall(name)
    for frame in tags.getall("TXXX"):
        if frame.desc.lower().startswith("replaygain"):
            tags.delall(frame.HashKey)
    if speed != 1.0 and tags.getall("TBPM"):
        frame = tags.getall("TBPM")[0]
        try:
            frame.text = [str(round(float(str(frame.text[0])) * speed))]
        except (ValueError, IndexError):
            tags.delall("TBPM")
    tags.delall("COMM")
    copied = len(tags)
    # Windows показывает комментарий только на своём языке или без языка (XXX), плееры ищут английский
    for lang in ("eng", "XXX"):
        tags.add(COMM(encoding=3, lang=lang, desc="", text=COMMENT))
    tags.update_to_v23()
    tags.save(target, v2_version=3)
    return copied
