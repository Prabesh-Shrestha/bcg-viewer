"""Display filter: 0.5-10 Hz band-pass (defaults), applied sample by sample.

High-pass then low-pass, each a 2nd-order Butterworth biquad (bilinear
transform with pre-warping), so the band-pass is 4th order overall with
-3 dB corners at the requested frequencies. It removes the weight/DC level and
slow drift and keeps the band where the BCG (heartbeat) signal lives.
"""
from __future__ import annotations

import math

from .protocol import SAMPLE_RATE_HZ


class Biquad:
    """2nd-order Butterworth section, transposed direct form II."""

    def __init__(self, kind: str, fc: float, fs: float = SAMPLE_RATE_HZ):
        if not 0 < fc < fs / 2:
            raise ValueError(f"corner {fc} Hz must be between 0 and {fs / 2} Hz")
        k = math.tan(math.pi * fc / fs)
        q = 1 / math.sqrt(2)
        norm = 1 / (1 + k / q + k * k)
        if kind == "low":
            self.b = (k * k * norm, 2 * k * k * norm, k * k * norm)
        elif kind == "high":
            self.b = (norm, -2 * norm, norm)
        else:
            raise ValueError(kind)
        self.a = (2 * (k * k - 1) * norm, (1 - k / q + k * k) * norm)
        self.z1 = self.z2 = 0.0

    def step(self, x: float) -> float:
        b0, b1, b2 = self.b
        a1, a2 = self.a
        y = b0 * x + self.z1
        self.z1 = b1 * x - a1 * y + self.z2
        self.z2 = b2 * x - a2 * y
        return y


class BandPass:
    """High-pass at `low_hz` then low-pass at `high_hz`.

    The first valid sample is subtracted as an offset so the filter starts
    settled instead of ringing on the DC level. Samples marked invalid (a dead
    link reading all-zeros / all-ones) are replaced by the last good value so a
    dropout does not ring the filter.
    """

    def __init__(self, low_hz: float = 0.5, high_hz: float = 10.0, fs: float = SAMPLE_RATE_HZ):
        if low_hz >= high_hz:
            raise ValueError("low corner must be below high corner")
        self.low_hz, self.high_hz = low_hz, high_hz
        self.hp = Biquad("high", low_hz, fs)
        self.lp = Biquad("low", high_hz, fs)
        self.offset = None
        self.last_good = None

    def step(self, x: float, valid: bool = True) -> float:
        if valid:
            self.last_good = x
        elif self.last_good is None:
            return 0.0
        x = self.last_good
        if self.offset is None:
            self.offset = x
        return self.lp.step(self.hp.step(x - self.offset))
