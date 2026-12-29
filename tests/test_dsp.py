import unittest

import numpy as np
from scipy.signal import resample_poly

from audio_io import ir_library
from dsp import chain, filters, limiter, loudness, reverb, stereo, tempo
from dsp.params import PRESETS, Params
from tests import signals

SR = 44100


def level_db(x, freq, sr=SR):
    x = x[..., sr // 2 :]
    window = np.hanning(x.shape[-1])
    t = np.arange(x.shape[-1]) / sr
    return 20 * np.log10(2 * np.abs(np.sum(x * window * np.exp(-2j * np.pi * freq * t), axis=-1)) / window.sum() + 1e-12)


def independent_true_peak(x):
    """Пик через отдельную, более точную передискретизацию (8×)."""
    return 20 * np.log10(np.abs(resample_poly(x.astype(np.float64), 8, 1, axis=1, window=("kaiser", 12.0))).max())


class Filters(unittest.TestCase):
    def test_subsonic_cut_and_bass_shelf(self):
        cut = filters.highpass4(SR, 25)
        self.assertLess(level_db(filters.apply(signals.sine(10, 3), cut), 10)[0], level_db(signals.sine(10, 3), 10)[0] - 28)
        self.assertAlmostEqual(level_db(filters.apply(signals.sine(100, 3), cut), 100)[0], level_db(signals.sine(100, 3), 100)[0], delta=0.1)
        shelf = [filters.lowshelf(SR, 80, 9)]
        self.assertAlmostEqual(level_db(filters.apply(signals.sine(20, 3), shelf), 20)[0] - level_db(signals.sine(20, 3), 20)[0], 9, delta=0.3)
        self.assertAlmostEqual(level_db(filters.apply(signals.sine(2000, 3), shelf), 2000)[0] - level_db(signals.sine(2000, 3), 2000)[0], 0, delta=0.05)

    def test_treble_leaves_voice_and_bass_alone(self):
        shelf = [filters.highshelf(SR, filters.TREBLE_FREQ, -6)]
        change = lambda f: level_db(filters.apply(signals.sine(f, 3), shelf), f)[0] - level_db(signals.sine(f, 3), f)[0]
        self.assertAlmostEqual(change(60), 0, delta=0.05)
        self.assertAlmostEqual(change(1000), 0, delta=0.1)
        self.assertAlmostEqual(change(6000), -3, delta=0.05)
        self.assertAlmostEqual(change(14000), -6, delta=0.3)

    def test_punch_band_peaks_at_its_frequency(self):
        punch = [filters.peaking(SR, 60, 5, 1.0)]
        self.assertAlmostEqual(level_db(filters.apply(signals.sine(60, 3), punch), 60)[0] - level_db(signals.sine(60, 3), 60)[0], 5, delta=0.05)


class Hall(unittest.TestCase):
    def test_fast_convolution_equals_direct(self):
        rng = np.random.default_rng(1)
        x, ir = rng.standard_normal((2, 100000)).astype("f4"), rng.standard_normal((2, 3000)).astype("f4")
        expected = np.stack([np.convolve(x[c], ir[c])[: x.shape[1]] for c in range(2)])
        self.assertLess(np.abs(reverb.convolve(x, ir) - expected).max(), 2e-2)

    def test_tail_has_no_bass(self):
        ir = ir_library.prepared("concert_hall", SR, 100)
        for freq, low, high in ((50, -90, -30), (1000, -14, 8)):
            x = signals.sine(freq, 4)
            wet = reverb.process(x, SR, ir, 100, 20, 200) - x
            difference = level_db(wet, freq).mean() - level_db(x, freq)[0]
            self.assertGreater(difference, low)
            self.assertLess(difference, high)

    def test_decay_shortens_tail_and_keeps_energy(self):
        long, short = (ir_library.prepared("arena", SR, d) for d in (100, 40))
        self.assertLess(short.shape[1], long.shape[1] * 0.7)
        self.assertAlmostEqual(float(np.sum(short**2) / np.sum(long**2)), 1, delta=0.1)


class Stereo(unittest.TestCase):
    def test_bass_goes_to_centre_and_top_widens(self):
        # спад 12 дБ/окт от 110 Гц: на 35 Гц около −20 дБ, ещё +6 дБ даёт ширина 200 %
        for freq, check in ((35, lambda d: -15 < d < -13), (3000, lambda d: 5 < d < 7)):
            x = signals.sine(freq, 3) * np.array([[1], [-1]], dtype="f4")  # чистая разница каналов
            y = stereo.process(x, SR, 200, 110)
            self.assertTrue(check(level_db(y, freq)[0] - level_db(x, freq)[0]), freq)


class Tempo(unittest.TestCase):
    def test_tape_slows_and_lowers(self):
        y = tempo.process(signals.sine(1000, 4), SR, "tape", 0.85, 0)
        self.assertAlmostEqual(y.shape[1] / SR, 4 / 0.85, delta=0.01)
        self.assertAlmostEqual(level_db(y, 850)[0], level_db(signals.sine(1000, 4), 1000)[0], delta=0.1)

    def test_stretch_keeps_pitch(self):
        y = tempo.process(signals.sine(1000, 4), SR, "stretch", 0.8, 0)
        self.assertAlmostEqual(y.shape[1] / SR, 5, delta=0.05)
        self.assertGreater(level_db(y, 1000)[0], level_db(y, 800)[0] + 30)


    def test_stretch_keeps_rhythm(self):
        # щелчки раз в секунду должны остаться на своих местах до самого конца
        x = np.zeros((2, 40 * SR), dtype=np.float32) + 0.02 * signals.sine(220, 40)
        for second in range(1, 39):
            x[:, second * SR : second * SR + 60] += 0.8
        y = np.abs(tempo.process(x, SR, "stretch", 0.9, 0)[0])
        for second in (2, 20, 38):
            at = int(second / 0.9 * SR)
            found = np.convolve(y[at - 4000 : at + 4000], np.ones(80), "same").argmax() - 4000
            self.assertLess(abs(found) / SR, 0.015)


class Loudness(unittest.TestCase):
    def test_reference_sine(self):
        # эталон BS.1770: 997 Гц, 0 дБ в одном канале → −3,01 LUFS
        x = signals.sine(997, 5, 48000, 1.0)
        x[1] = 0
        self.assertAlmostEqual(loudness.integrated_lufs(x, 48000), -3.01, delta=0.05)
        x = signals.sine(997, 5, 44100, 1.0)
        x[1] = 0
        self.assertAlmostEqual(loudness.integrated_lufs(x, 44100), -3.01, delta=0.05)


class Limiter(unittest.TestCase):
    def test_never_exceeds_ceiling(self):
        x = signals.track(6) * 3
        y, _ = limiter.process(x, SR, -1.0)
        self.assertLess(independent_true_peak(y), -0.85)

    def test_quiet_signal_is_untouched(self):
        x = signals.track(3) * 0.3
        y, curve = limiter.process(x, SR, -1.0)
        self.assertEqual(float(np.abs(y - x).max()), 0.0)
        self.assertEqual(float(curve.min()), 0.0)

    def test_low_bass_stays_clean(self):
        # 35 Гц с прижимом 6 дБ: гармоники не должны вылезать
        y, _ = limiter.process(signals.sine(35, 5, level=1.78), SR, -1.0)
        harmonics = max(level_db(y, 35 * k)[0] for k in (2, 3, 4, 5, 7))
        self.assertLess(harmonics - level_db(y, 35)[0], -40)


class Chain(unittest.TestCase):
    def test_every_preset_is_safe(self):
        x = signals.track(8)
        for name, p in PRESETS.items():
            with self.subTest(name):
                r = chain.render(x, SR, p, ir_library.prepared(p.ir_id, SR, p.reverb_decay))
                self.assertTrue(np.isfinite(r.audio).all())
                self.assertLess(independent_true_peak(r.audio), p.ceiling + 0.15)
                self.assertLessEqual(r.lufs, p.loudness_max + 0.6)

    def test_extreme_bass_is_safe(self):
        p = Params(bass_freq=60, bass_gain=12, punch_on=True, punch_freq=50, punch_gain=9, gain=6, loudness_max=-6, reverb_on=False)
        r = chain.render(signals.track(8), SR, p)
        self.assertLess(independent_true_peak(r.audio), -0.85)

    def test_reset_is_transparent(self):
        x = signals.track(4) * 0.4
        r = chain.render(x, SR, PRESETS["Reset"])
        self.assertLess(float(np.abs(r.audio - x).max()), 1e-6)

    def test_bad_values_are_rejected_or_clamped(self):
        self.assertEqual(Params.from_dict({"bass_gain": 999}).bass_gain, 12)
        for bad in ({"bass_gain": "громко"}, {"speed": float("nan")}, {"tempo_mode": "x"}):
            with self.assertRaises(ValueError):
                Params.from_dict(bad)


if __name__ == "__main__":
    unittest.main()
