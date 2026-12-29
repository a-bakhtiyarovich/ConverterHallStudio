import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import numpy as np
from mutagen.easyid3 import EasyID3
from mutagen.flac import FLAC
from mutagen.id3 import APIC, COMM, ID3, TBPM, TIT2, TLEN, TPE1, TXXX
from mutagen.mp3 import MP3, BitrateMode

from audio_io import decode, encode, export, ffmpeg, ir_library, tags
from dsp import chain, limiter
from dsp.params import PRESETS
from tests import signals


class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory(prefix="проверка звука ")
        root = Path(cls.folder.name)
        cls.source, cls.out = root / "Моя песня — тест ё.mp3", root / "готовое сюда"
        encode.write_mp3(cls.source, signals.track(8), 44100, "320")
        tags = ID3()
        tags.add(TIT2(encoding=3, text="Сени кўрдим"))
        tags.add(TPE1(encoding=3, text="Исполнитель"))
        tags.add(TBPM(encoding=3, text="120"))
        tags.add(TLEN(encoding=3, text="8000"))
        tags.add(TXXX(encoding=3, desc="replaygain_track_gain", text="-9 dB"))
        tags.add(APIC(encoding=3, mime="image/png", type=3, desc="", data=b"\x89PNG" + b"0" * 64))
        tags.save(cls.source)
        cls.x, cls.sr, _ = decode.load(cls.source)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def run_export(self, preset, fmt="320", copy_tags=True):
        return export.export(self.source, self.source.name, self.x, self.sr, PRESETS[preset], preset, fmt, copy_tags, self.out)

    def test_decode_keeps_length_and_start(self):
        original = signals.track(8)
        self.assertEqual(self.x.shape, original.shape)
        self.assertGreater(np.corrcoef(self.x[0], original[0])[0, 1], 0.99)

    def test_320_opens_differs_and_does_not_clip(self):
        r = self.run_export("Carrozzeria Hall")
        info = MP3(r.path).info
        self.assertAlmostEqual(info.bitrate, 320000, delta=100)
        self.assertEqual((info.sample_rate, info.channels), (44100, 2))
        y, _, _ = decode.load(r.path)
        self.assertGreater(y.shape[1], self.x.shape[1])  # хвост зала сохранён
        self.assertLessEqual(limiter.true_peak_max(y), 0)
        n = self.x.shape[1]
        self.assertLess(np.corrcoef(self.x[0], y[0, :n])[0, 1], 0.95)

    def test_formats(self):
        for fmt in ("192", "256"):
            bitrate = MP3(self.run_export("Clean Bass", fmt).path).info.bitrate
            self.assertAlmostEqual(bitrate, int(fmt) * 1000, delta=100)
        self.assertEqual(MP3(self.run_export("Clean Bass", "V0").path).info.bitrate_mode, BitrateMode.VBR)

    def test_tags_and_cover_survive(self):
        r = self.run_export("Slowed Arena")
        tags = ID3(r.path)
        self.assertEqual(str(tags["TIT2"]), "Сени кўрдим")
        self.assertEqual(str(tags["TPE1"]), "Исполнитель")
        self.assertEqual(str(tags["TBPM"]), "102")  # 120 × 0,85
        self.assertTrue(tags.getall("APIC"))
        self.assertFalse(tags.getall("TLEN") or tags.getall("TXXX"))
        self.assertAlmostEqual(MP3(r.path).info.length, r.seconds, delta=0.1)
        self.assertGreater(r.seconds, 8 / 0.85 - 0.1)

    def test_flac_is_lossless_and_keeps_tags(self):
        r = self.run_export("Carrozzeria Hall", "FLAC")
        self.assertEqual(r.path.suffix, ".flac")
        file = FLAC(r.path)
        self.assertEqual((file.info.bits_per_sample, file.info.sample_rate, file.info.channels), (24, 44100, 2))
        p = PRESETS["Carrozzeria Hall"]
        exact = chain.render(self.x, self.sr, p, ir_library.prepared(p.ir_id, self.sr, p.reverb_decay)).audio
        y, _, _ = decode.load(r.path)
        self.assertEqual(y.shape, exact.shape)
        self.assertLess(np.abs(y - exact).max(), 2**-22)
        self.assertEqual((file["title"], file["artist"]), (["Сени кўрдим"], ["Исполнитель"]))
        self.assertEqual(file.pictures[0].data, b"\x89PNG" + b"0" * 64)
        self.assertFalse([k for k in file.keys() if k.startswith("replaygain") or k == "length"])

    def test_flac_from_flac_with_slower_tempo(self):
        first = self.run_export("Clean Bass", "FLAC").path
        x, sr, _ = decode.load(first)
        r = export.export(first, first.name, x, sr, PRESETS["Slowed Arena"], "Slowed Arena", "FLAC", True, self.out)
        file = FLAC(r.path)
        self.assertEqual((file["title"], file["bpm"], len(file.pictures)), (["Сени кўрдим"], ["102"], 1))

    def test_flac_without_any_tags(self):
        plain = Path(self.folder.name) / "без тегов.mp3"
        encode.write_mp3(plain, signals.track(2), 44100, "320")
        x, sr, _ = decode.load(plain)
        r = export.export(plain, plain.name, x, sr, PRESETS["Reset"], "Reset", "FLAC", True, self.out)
        self.assertEqual(r.tags_copied, 0)

    def test_no_tags_when_switched_off(self):
        tags = MP3(self.run_export("Clean Bass", copy_tags=False).path).tags
        self.assertEqual(set(tags.keys()), {"COMM::eng", "COMM::XXX"})

    def test_comment_is_replaced_with_site(self):
        song = Path(self.folder.name) / "с чужим комментарием.mp3"
        encode.write_mp3(song, signals.track(2), 44100, "320")
        old = ID3()
        old.add(TIT2(encoding=3, text="Песня"))
        old.add(COMM(encoding=3, lang="rus", desc="", text="скачано с чужого сайта"))
        old.add(COMM(encoding=3, lang="eng", desc="iTunSMPB", text="00000000 00000210"))
        old.save(song)
        x, sr, _ = decode.load(song)
        for fmt in ("320", "FLAC"):
            with self.subTest(fmt):
                r = export.export(song, song.name, x, sr, PRESETS["Reset"], "Reset", fmt, True, self.out)
                self.assertEqual(r.tags_copied, 1)
                if fmt == "FLAC":
                    file = FLAC(r.path)
                    self.assertEqual((file["title"], file["comment"], file["description"]), (["Песня"], ["www.wolf-corp.uz"], ["www.wolf-corp.uz"]))
                else:
                    tags = ID3(r.path)
                    self.assertEqual({(f.lang, f.desc, str(f)) for f in tags.getall("COMM")}, {("eng", "", "www.wolf-corp.uz"), ("XXX", "", "www.wolf-corp.uz")})
                    self.assertEqual(str(tags["TIT2"]), "Песня")

    def test_old_files_are_not_overwritten(self):
        first, second = self.run_export("Reset"), self.run_export("Reset")
        self.assertNotEqual(first.path, second.path)
        self.assertTrue(first.path.exists() and second.path.exists())

    def test_broken_file_gives_clear_error(self):
        bad = Path(self.folder.name) / "битый.mp3"
        bad.write_bytes(b"not audio" * 500)
        with self.assertRaises(decode.AudioError):
            decode.load(bad)

    def test_sound_from_video(self):
        song, words = signals.track(6), {"title": "Darkman", "artist": "Исполнитель", "comment": "с чужого сайта"}
        for name, codec in (("клип ё.mp4", "aac"), ("клип ё.mkv", "aac"), ("клип ac3.mkv", "ac3")):
            with self.subTest(name):
                path = Path(self.folder.name) / name
                signals.video(path, song, codec=codec, words=words)
                x, sr, source = decode.load(path)
                self.assertEqual((sr, source), (44100, 44100))
                self.assertAlmostEqual(x.shape[1], song.shape[1], delta=2048)
                n = min(x.shape[1], song.shape[1])
                self.assertGreater(np.corrcoef(x[0, :n], song[0, :n])[0, 1], 0.98)  # начало не сдвинуто
                info = tags.read(path)
                self.assertEqual((info["title"], info["artist"]), ("Darkman", "Исполнитель"))
                self.assertEqual(info["codec"], {"aac": "AAC", "ac3": "AC-3"}[codec])
                self.assertAlmostEqual(info["bitrate"], 192000, delta=40000)
                self.assertAlmostEqual(tags.seconds(path), 6, delta=0.1)
                for fmt in ("320", "FLAC"):
                    ready = export.export(path, path.name, x, sr, PRESETS["Clean Bass"], "Clean Bass", fmt, True, self.out).path
                    file = FLAC(ready) if fmt == "FLAC" else MP3(ready, ID3=EasyID3)
                    self.assertEqual((file["title"], file["artist"]), (["Darkman"], ["Исполнитель"]))
                    self.assertAlmostEqual(file.info.length, 6, delta=0.1)
                    comment = file["comment"][0] if fmt == "FLAC" else str(ID3(ready).getall("COMM")[0])
                    self.assertEqual(comment, "www.wolf-corp.uz")

    def test_video_mono_surround_and_hi_rate(self):
        root, tone = Path(self.folder.name), signals.sine(1000, 2, 48000, 0.25)
        signals.video(root / "моно.mp4", tone[:1], 48000, layout="mono")
        mono, _, _ = decode.load(root / "моно.mp4")
        self.assertEqual(mono.shape[0], 2)
        self.assertAlmostEqual(float(np.abs(mono[:, 9600:-9600]).max()), 0.25, delta=0.02)
        around = np.zeros((6, tone.shape[1]), np.float32)
        around[2] = tone[0]  # голос в центральной колонке не должен пропасть
        signals.video(root / "кино.mkv", around, 48000, "ac3", "5.1", 448_000)
        front, sr, _ = decode.load(root / "кино.mkv")
        self.assertEqual((front.shape[0], sr), (2, 48000))
        self.assertAlmostEqual(float(np.abs(front[:, 9600:-9600]).max()), 0.25 * 0.707, delta=0.03)

    def test_video_errors_are_clear(self):
        root = Path(self.folder.name)
        signals.video(root / "немое.mp4", None)
        (root / "битое.mkv").write_bytes(b"not a video" * 500)
        for name, words in (("немое.mp4", "нет звука"), ("битое.mkv", "Не удалось прочитать")):
            with self.subTest(name), self.assertRaisesRegex(decode.AudioError, words):
                decode.load(root / name)
            self.assertEqual(tags.seconds(root / name), 0)
        signals.video(root / "длинное.mp4", signals.sine(300, 3))
        with unittest.mock.patch.object(decode, "MAX_MINUTES", 0.02), self.assertRaisesRegex(decode.AudioError, "длиннее"):
            decode.load(root / "длинное.mp4")

    def test_unusual_sample_rate_is_converted(self):
        from scipy.io import wavfile

        path = Path(self.folder.name) / "hi-res.wav"
        wavfile.write(path, 96000, signals.sine(1000, 2, 96000).T)
        x, sr, source = decode.load(path)
        self.assertEqual((sr, source, x.shape[1]), (48000, 96000, 96000))

    def test_user_impulse(self):
        import io

        from scipy.io import wavfile

        rng = np.random.default_rng(3)
        ir = rng.standard_normal(24000) * np.exp(-np.arange(24000) / 4000) * 0.3
        data = io.BytesIO()
        wavfile.write(data, 48000, ir.astype("f4"))
        name = ir_library.add_user("Мой зал — проверка.wav", data.getvalue())
        try:
            ready = ir_library.prepared(name, 44100, 100)
            self.assertEqual(ready.shape[0], 2)
            self.assertIn(name, [i["id"] for i in ir_library.listing()])
        finally:
            ir_library.catalogue()[name].unlink()
        with self.assertRaises(decode.AudioError):
            ir_library.add_user("пусто.wav", b"RIFF")
        with self.assertRaises(decode.AudioError):
            ir_library.prepared("../../main", 44100, 100)


@unittest.skipUnless(os.environ.get("CHS_FFMPEG") or ffmpeg.find(), "FFmpeg не установлен")
class ExportFFmpeg(Export):
    """Те же проверки, когда MP3 пишет FFmpeg."""

    def test_encoder_is_ffmpeg(self):
        self.assertEqual(encode.encoder_name(), "FFmpeg")


if __name__ == "__main__":
    unittest.main()
