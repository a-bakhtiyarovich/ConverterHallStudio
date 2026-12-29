"""Свои настройки пользователя: последнее положение ручек и сохранённые под именем."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from dsp.params import PRESETS, Params

DRAFT = "Своя"
MAX_NAME = 24
MAX_SAVED = 20


class MyPresets:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        self.draft: Params | None = None
        self.saved: dict[str, Params] = {}
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text("utf-8"))
            self.draft = Params.from_dict(data["draft"]) if data.get("draft") else None
            self.saved = {str(name): Params.from_dict(p) for name, p in data.get("saved", {}).items()}
        except FileNotFoundError:
            return
        except (ValueError, AttributeError, TypeError):
            # испорченный файл не выбрасываем: вдруг его захотят поправить руками
            self.draft, self.saved = None, {}
            os.replace(self.path, self.path.with_suffix(".broken.json"))

    def _store(self, draft: Params | None, saved: dict[str, Params]) -> None:
        """Сначала записать рядом, потом подменить: сбой посреди записи не испортит файл."""
        data = {"draft": draft.to_dict() if draft else None, "saved": {n: p.to_dict() for n, p in saved.items()}}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fresh = self.path.with_suffix(".tmp")
        fresh.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
        os.replace(fresh, self.path)
        self.draft, self.saved = draft, saved

    def set_draft(self, p: Params) -> None:
        with self.lock:
            self._store(p, self.saved)

    def save(self, name: str, p: Params) -> str:
        """Сохранить под именем; то же имя без учёта регистра заменяет прежнюю настройку."""
        name = " ".join(name.split())
        if not name:
            raise ValueError("Напишите название настройки.")
        if len(name) > MAX_NAME:
            raise ValueError(f"Название длиннее {MAX_NAME} знаков.")
        if name.casefold() in {n.casefold() for n in (*PRESETS, DRAFT)}:
            raise ValueError(f"Название «{name}» уже занято программой. Выберите другое.")
        with self.lock:
            same = next((n for n in self.saved if n.casefold() == name.casefold()), None)
            if same is None and len(self.saved) >= MAX_SAVED:
                raise ValueError(f"Уже сохранено {MAX_SAVED} настроек. Удалите ненужную.")
            saved = {(name if n == same else n): (p if n == same else old) for n, old in self.saved.items()}
            saved.setdefault(name, p)
            self._store(self.draft, saved)
        return name

    def delete(self, name: str) -> None:
        with self.lock:
            self._store(self.draft, {n: p for n, p in self.saved.items() if n != name})

    def to_dict(self) -> dict:
        return {"draft": self.draft.to_dict() if self.draft else None,
                "saved": {name: p.to_dict() for name, p in self.saved.items()}}
