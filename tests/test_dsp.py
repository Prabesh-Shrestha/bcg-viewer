import math

import numpy as np

from bcg_viewer.dsp import BandPass

FS = 256.0


def gain(freq, low=0.5, high=10.0, seconds=40):
    bp = BandPass(low, high, FS)
    n = int(seconds * FS)
    y = [bp.step(1000 * math.sin(2 * math.pi * freq * i / FS)) for i in range(n)]
    tail = np.array(y[n // 2:])
    return tail.std() * math.sqrt(2) / 1000


def test_passband_is_flat():
    for f in (1.5, 2.0, 3.0):
        assert 0.9 < gain(f) < 1.05


def test_corners_are_about_minus_3db():
    assert abs(gain(0.5) - 0.707) < 0.08
    assert abs(gain(10.0) - 0.707) < 0.08


def test_stopband_is_attenuated():
    assert gain(0.05) < 0.02      # drift
    assert gain(60.0) < 0.05      # mains hum


def test_dc_is_removed():
    bp = BandPass()
    out = [bp.step(30000.0) for _ in range(int(20 * FS))]
    assert abs(out[-1]) < 1e-6


def test_dropout_does_not_ring():
    bp = BandPass()
    for _ in range(2000):
        bp.step(2000.0)
    y = [bp.step(0.0, valid=False) for _ in range(50)]
    assert max(abs(v) for v in y) < 1e-3
