"""Программа целиком через её локальный сервер."""
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import uvicorn

from audio_io import decode, encode
from main import free_port
from system import free_memory_gb
from tests import signals
from ui.my_presets import MyPresets
from ui.server import Queue, create_app
from ui.window import Bridge


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="сервер ")
        cls.root = Path(cls.tmp.name)
        cls.app = create_app(cls.root / "готовое", cls.root / "настройки" / "мои.json")
        port = free_port(0)
        cls.url = f"http://127.0.0.1:{port}"
        cls.server = uvicorn.Server(uvicorn.Config(cls.app, host="127.0.0.1", port=port, log_level="error"))
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()
        while not cls.server.started:
            time.sleep(0.02)
        song = cls.root / "a.mp3"
        encode.write_mp3(song, signals.track(6), 44100, "320")
        cls.song = song.read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join(5)
        cls.app.state.studio.close()
        cls.tmp.cleanup()

    def call(self, path, body=None, headers=None, method=None):
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        request = urllib.request.Request(self.url + path, data, headers if headers is not None else {"X-Studio": "1", "Content-Type": "application/json"}, method=method)
        try:
            with urllib.request.urlopen(request, timeout=60) as r:
                raw = r.read()
                return r.status, json.loads(raw) if "json" in r.headers["Content-Type"] else raw
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"{}") if "json" in error.headers.get("Content-Type", "") else {}

    def upload(self, name="Песня ё №1.mp3"):
        return self.call("/api/tracks?name=" + urllib.parse.quote(name), self.song)

    def test_full_way(self):
        status, track = self.upload()
        self.assertEqual((status, track["name"]), (200, "Песня ё №1.mp3"))
        _, raw = self.call(f"/api/tracks/{track['id']}/pcm")
        self.assertEqual(len(np.frombuffer(raw, "<f4")), 2 * track["frames"])
        _, config = self.call("/api/config")
        params = config["presets"]["Carrozzeria Hall"]
        status, result = self.call(f"/api/tracks/{track['id']}/analyze", params)
        self.assertEqual(status, 200)
        self.assertLessEqual(result["guard_db"], 0)
        _, job = self.call(f"/api/tracks/{track['id']}/export", {"params": params, "format": "V0", "label": "Carrozzeria Hall"})
        for _ in range(300):
            _, state = self.call("/api/jobs/" + job["job"])
            if state["state"] != "running":
                break
            time.sleep(0.1)
        self.assertEqual(state["state"], "done", state)
        self.assertEqual(state["file"], "Песня ё №1 [Carrozzeria Hall].mp3")
        y, _, _ = decode.load(Path(state["path"]))
        self.assertGreater(y.shape[1], track["frames"])

    def test_window_opens_local_file(self):
        # в отдельном окне файл приходит не загрузкой, а путём из системного окна выбора
        song = self.root / "Моя песня ё.mp3"
        song.write_bytes(self.song)
        bridge = Bridge(self.app.state.studio)
        item = bridge._describe(song)
        self.assertEqual((item["name"], item["seconds"]), (song.name, 6))
        _, track = self.call(f"/api/files/{item['token']}/open", {})
        self.assertEqual(track["name"], song.name)
        self.assertEqual(self.call(f"/api/tracks/{track['id']}/analyze", {})[0], 200)
        letter = self.root / "письмо.txt"
        letter.write_text("текст")
        moved = self.root / "унесли.mp3"
        moved.write_bytes(self.song)
        tokens = [(bridge._describe(letter)["token"], "MP3"), (bridge._describe(moved)["token"], "не найден")]
        moved.unlink()
        for token, words in tokens:
            status, answer = self.call(f"/api/files/{token}/open", {})
            self.assertEqual(status, 400)
            self.assertIn(words, answer["detail"])
        self.assertEqual(self.call("/api/files/unknown/open", {})[0], 404)

    def wait(self, job):
        for _ in range(600):
            _, state = self.call("/api/jobs/" + job["job"])
            if state["state"] != "running":
                return state
            time.sleep(0.05)
        self.fail("экспорт не закончился")

    def test_many_files_at_once(self):
        studio = self.app.state.studio
        _, opened = self.upload("слушаю.mp3")
        song = self.root / "одно имя.mp3"
        song.write_bytes(self.song)
        broken = self.root / "битый.mp3"
        broken.write_bytes(b"garbage" * 100)
        local = [studio.add_source(p, p.name) for p in (song, song, broken)]
        _, sent = self.call("/api/files?name=" + urllib.parse.quote("одно имя.mp3"), self.song)
        temporary = studio.sources[sent["token"]].path
        body = {"params": {"bass_gain": 3}, "format": "FLAC", "label": "Пачка"}
        jobs = [self.call(f"/api/files/{t}/export", body)[1] for t in (*local, sent["token"])]
        states = [self.wait(job) for job in jobs]
        self.assertEqual([s["state"] for s in states], ["done", "done", "error", "done"])
        self.assertIn("повреждён", states[2]["text"])
        # одинаковые имена не затирают друг друга, своё остаётся на месте, временное убрано
        done = {s["file"] for s in states if s["state"] == "done"}
        self.assertEqual(done, {"одно имя [Пачка].flac", "одно имя [Пачка] (2).flac", "одно имя [Пачка] (3).flac"})
        self.assertTrue(all((self.root / "готовое" / name).stat().st_size > 100_000 for name in done))
        self.assertTrue(song.exists())
        self.assertFalse(temporary.exists())
        # открытая для прослушивания песня никуда не делась
        self.assertEqual(self.call(f"/api/tracks/{opened['id']}/analyze", {})[0], 200)

    def test_long_songs_wait_for_memory(self):
        self.assertGreater(free_memory_gb(), 0.1)
        queue, together, most = Queue(10), 0, 0
        lock = threading.Lock()

        def song(minutes):
            nonlocal together, most
            with queue.place(minutes):
                with lock:
                    together += minutes
                    most = max(most, together)
                time.sleep(0.03)
                with lock:
                    together -= minutes

        threads = [threading.Thread(target=song, args=(m,)) for m in (4, 5, 30, 4, 3, 6)]
        [t.start() for t in threads]
        [t.join(5) for t in threads]
        self.assertFalse(any(t.is_alive() for t in threads))
        self.assertEqual((most, queue.busy), (30, 0))  # получасовая шла одна, остальные не больше 10 минут разом

    def test_own_presets_survive_restart(self):
        _, config = self.call("/api/config")
        sound = {**config["presets"]["Sub 35Hz"], "bass_gain": 5.5}
        self.assertEqual(self.call("/api/presets/draft", {**sound, "gain": -2})[0], 200)
        self.assertEqual(self.call("/api/presets", {"name": "  Моя   Нива ", "params": sound})[1]["name"], "Моя Нива")
        self.call("/api/presets", {"name": "Дом", "params": {**sound, "ir_id": "user/нет такого"}})
        for name in ("", "sub 35hz", "своя", "д" * 25):
            self.assertEqual(self.call("/api/presets", {"name": name, "params": sound})[0], 400, name)
        # то же имя заменяет настройку, а не заводит вторую
        self.call("/api/presets", {"name": "моя нива", "params": {**sound, "bass_gain": 6}})
        path = self.root / "настройки" / "мои.json"
        again = MyPresets(path)
        self.assertEqual((list(again.saved), again.saved["моя нива"].bass_gain, again.draft.gain), (["моя нива", "Дом"], 6, -2))
        self.assertEqual(self.call("/api/config")[1]["mine"]["saved"]["Дом"]["ir_id"], "concert_hall")
        _, left = self.call("/api/presets?name=" + urllib.parse.quote("моя нива"), method="DELETE")
        self.assertEqual(list(left["saved"]), ["Дом"])

    def test_broken_presets_file_is_kept_aside(self):
        path = self.root / "испорчено" / "мои.json"
        path.parent.mkdir()
        path.write_text('{"saved": {"А": ', "utf-8")
        self.assertEqual(MyPresets(path).to_dict(), {"draft": None, "saved": {}})
        self.assertTrue(path.with_suffix(".broken.json").exists())

    def test_errors_are_readable(self):
        status, answer = self.upload("документ.docx")
        self.assertEqual(status, 400)
        self.assertIn("MP3", answer["detail"])
        status, answer = self.call("/api/tracks?name=x.mp3", b"garbage" * 100)
        self.assertEqual(status, 400)
        self.assertIn("повреждён", answer["detail"])
        self.assertEqual(self.call("/api/tracks/none/analyze", {})[0], 404)
        self.assertEqual(self.call("/api/ir?id=../../main&sr=44100")[0], 400)

    def test_other_sites_cannot_use_it(self):
        self.assertEqual(self.call("/api/open-output", b"", headers={}, method="POST")[0], 403)
        self.assertEqual(self.call("/api/config", headers={"Host": "evil.example"})[0], 400)


if __name__ == "__main__":
    unittest.main()
