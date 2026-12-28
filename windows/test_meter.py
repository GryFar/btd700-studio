"""In-memory checks for the FLAC comparison. No audio hardware, files, or playback."""
import ctypes as c
import math
import os
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import flac_meter as fm
fm.load_modules()
np = fm.np


class MeterTests(unittest.TestCase):
    def test_flac_is_lossless_after_conversion(self):
        raw = np.random.default_rng(47).integers(-32768, 32768, (44100, 2), dtype=np.int16)
        data = raw.astype(np.float32) / 32768
        decoder = fm.av.CodecContext.create("flac", "r")
        out = []
        for pkt in fm.flac_frames(fm.to_cd(data, 44100)):
            if pkt.size:
                for frame in decoder.decode(pkt):
                    out.append(frame.to_ndarray().reshape(-1, 2))
        np.testing.assert_array_equal(np.concatenate(out), raw)

    def test_noise_and_quiet_reset(self):
        m = fm.Meter(44100)
        noise = np.random.default_rng(47).uniform(-1, 1, (44100, 2)).astype(np.float32)
        record, = m.feed(noise)
        kind, rate, kbps, peak = record.split()
        self.assertEqual((kind, rate), ("PCM", "44100"))
        self.assertTrue(1300 < int(kbps) < 1500)
        self.assertTrue(-0.05 < float(peak) <= 0)
        self.assertEqual(list(m.feed(np.zeros((20000, 2), dtype=np.float32))), ["IDLE"])
        self.assertFalse(m.sizes)
        self.assertEqual(m.used, 0)
        self.assertFalse(m.data.any())

    def test_zero_input_never_reports_a_rate(self):
        m = fm.Meter(48000)
        for _ in range(20):
            for line in m.feed(np.zeros((4800, 2), dtype=np.float32)):
                self.assertEqual(line, "IDLE")
        self.assertFalse(m.sizes)

    def test_mix_frequency_and_channel_order(self):
        for hz in (44100, 48000, 96000):
            t = np.arange(hz, dtype=np.float32) / hz
            source = np.stack((0.5 * np.sin(2 * math.pi * 1000 * t), t * 0.0), axis=1)
            x = np.concatenate([fr.to_ndarray().reshape(-1, 2) for fr in fm.to_cd(source, hz)])
            self.assertEqual(x.shape, (44100, 2))
            self.assertEqual(np.max(np.abs(x[:, 1])), 0)
            self.assertAlmostEqual(np.max(np.abs(x[:, 0])) / 32768.0, 0.5, places=3)
            lines = []
            m = fm.Meter(hz)
            for start in range(0, hz, 487):
                lines.extend(m.feed(source[start:start + 487]))
            self.assertEqual(len(lines), 1)
            self.assertEqual(lines[0].split()[0:2], ["PCM", str(hz)])
            self.assertAlmostEqual(float(lines[0].split()[-1]), -6.02, delta=0.02)

    def test_only_three_blocks_in_average(self):
        m = fm.Meter(44100)
        for level in (1, 0.3, 0.05, 0.8, 0.1):
            samples = np.random.default_rng(7).uniform(-level, level, (44100, 2))
            line, = m.feed(samples)
            self.assertEqual(int(line.split()[2]), round(sum(m.sizes) * 8 / len(m.sizes) / 1000))
        self.assertEqual(len(m.sizes), 3)

    def test_levels_and_bands(self):
        m=fm.Levels(44100)
        t=np.arange(4410)/44100
        src=np.stack([0.5*np.sin(2000*math.pi*t),-0.25*np.sin(2000*math.pi*t)],axis=1)
        self.assertFalse(list(m.feed(src[:211])))
        row,=m.feed(src[211:])
        v=row.split()
        self.assertEqual(len(v),19)
        self.assertEqual(v[:3],['LV','-6.0','-12.0'])
        self.assertEqual(np.argmax(list(map(int,v[3:]))),8)
        self.assertFalse(m.data.any())
        self.assertFalse(list(m.feed(np.zeros_like(src))))

    def test_stereo_equal_phase_independence(self):
        for hz in (44100,48000,96000):
            m=fm.Levels(hz)
            src=np.random.default_rng(22).normal(0,0.2,m.n)
            self.assertEqual(list(m.feed(np.stack((src,-src),axis=1))),
                             list(m.feed(np.stack((src,src),axis=1))))
            self.assertEqual(len(list(m.feed(np.ones((hz,2))))),10)

    def test_optional_rms_stereo(self):
        for hz in (44100, 48000, 96000):
            for x, y in [(0.5, 0), (0.25, -0.25), (0.9, -0.2)]:
                m = fm.Meter(hz, rms=True)
                signal = np.tile([x, y], (hz, 1)).astype(np.float32)
                self.assertFalse(list(m.feed(signal[:4409])))
                result, = m.feed(signal[4409:])
                tag, rate, size, peak, label, rms = result.split()
                self.assertEqual((tag, rate, label), ("PCM", str(hz), "RMS"))
                self.assertAlmostEqual(float(peak), 20 * math.log10(max(abs(x), abs(y))), delta=0.01)
                self.assertAlmostEqual(float(rms), 10 * math.log10((x*x + y*y) / 2), delta=0.001)
                self.assertFalse(m.data.any())

    def test_rms_never_reused_for_silence(self):
        m = fm.Meter(44100, rms=True)
        self.assertIn(" RMS ", next(m.feed(np.ones((44100, 2)))))
        self.assertEqual(list(m.feed(np.zeros((44100, 2)))), ["IDLE"])

    def test_packed_s24(self):
        frame = bytes.fromhex("000080 ffff7f 000000 ffffff")
        result = fm.samples_from(c.c_char_p(frame), 2, 6, 1)
        np.testing.assert_array_equal(result, [[-1, 1 - 2**-23], [0, -2**-23]])

    def test_non_btd_endpoint_never_activated(self):
        from contextlib import contextmanager
        @contextmanager
        def fake():
            yield 0, [1, 2]
        with patch.object(fm.ca, "endpoints", fake), patch.object(fm.ca, "getid", return_value="unused"), \
             patch.object(fm.ca, "name", return_value=("Other device", "Speakers")), \
             patch.object(fm.ca, "api") as activate:
            with self.assertRaisesRegex(fm.SourceError, "NO_BTD700"):
                with fm.btd_render():
                    self.fail("unexpected endpoint")
            activate.assert_not_called()

    def test_parent_lifetime(self):
        child = subprocess.Popen([sys.executable, "-B", "-I", "-c", "import time; time.sleep(0.35)"],
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        with child, fm.parent_alive(child.pid) as alive:
            self.assertTrue(alive())
            child.wait(timeout=5)
            self.assertFalse(alive())


if __name__ == "__main__":
    unittest.main()
