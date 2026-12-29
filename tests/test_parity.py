"""Живое предпрослушивание и экспорт должны давать один и тот же звук."""
import json
import shutil
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from audio_io import ir_library
from dsp import chain, limiter, reverb
from dsp.params import PRESETS
from tests import signals

HERE = Path(__file__).resolve().parent
SR = 44100


@unittest.skipUnless(shutil.which("node"), "Node.js не установлен")
class Parity(unittest.TestCase):
    def compare(self, p):
        x = signals.track(6)
        x = x[:, : x.shape[1] // 128 * 128]
        ir = ir_library.prepared(p.ir_id, SR, p.reverb_decay) if p.reverb_on else None
        expected = chain.render(x, SR, p, ir, source=x)  # темп здесь не проверяется
        send = p.reverb_mix / 100 if p.reverb_on else 0
        config = {
            "sr": SR,
            "pre": {"delay": reverb.predelay_samples(SR, p.reverb_predelay), "values": dict(
                hpf=int(p.hpf_on), hpfFreq=p.hpf_freq, bassFreq=p.bass_freq, bassGain=p.bass_gain if p.bass_on else 0,
                punchFreq=p.punch_freq, punchGain=p.punch_gain if p.punch_on else 0, punchQ=p.punch_q, trebleGain=p.treble_gain, send=send, lowcut=p.reverb_lowcut)},
            "post": {"values": dict(widthOn=int(p.width_on), width=p.width / 100, mono=p.mono_below,
                                    gain=p.gain + expected.guard_db, ceiling=p.ceiling), "fade": dict(ab=1, trimA=0, trimB=0)},
            "limiter": dict(phases=limiter.TP_PHASES.tolist(), lookahead_ms=limiter.LOOKAHEAD_MS, hold_ms=limiter.HOLD_MS,
                            release_db_per_s=limiter.RELEASE_DB_PER_S),
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "c.json").write_text(json.dumps(config))
            x.tofile(tmp / "x.f32")
            np.zeros_like(x).tofile(tmp / "wet.f32")
            command = ["node", str(HERE / "parity.mjs"), str(HERE.parent / "ui/static/worklet.js"),
                       *(str(tmp / n) for n in ("c.json", "x.f32", "wet.f32", "out.f32"))]
            if send:  # свёртку в браузере делает ConvolverNode, здесь — та же функция, что в экспорте
                subprocess.run([*command, "--send"], check=True)
                reverb.convolve(np.fromfile(tmp / "out.f32", "f4").reshape(2, -1), ir).tofile(tmp / "wet.f32")
            subprocess.run(command, check=True)
            live = np.fromfile(tmp / "out.f32", "f4").reshape(2, -1)
        delay = limiter.timing(SR)["latency"]
        n = x.shape[1] - delay
        error = live[:, delay:] - expected.audio[:, :n]
        return 20 * np.log10(np.sqrt(np.mean(error**2)) / np.sqrt(np.mean(expected.audio[:, :n] ** 2)) + 1e-12)

    def test_presets_match(self):
        for name in PRESETS:
            with self.subTest(name):
                self.assertLess(self.compare(PRESETS[name]), -75)  # тише любого слышимого различия

    def test_treble_matches(self):
        for gain in (-12, -4, 6):
            with self.subTest(gain):
                self.assertLess(self.compare(replace(PRESETS["Carrozzeria Hall"], treble_gain=gain)), -75)


if __name__ == "__main__":
    unittest.main()
