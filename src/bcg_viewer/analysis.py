"""Health checks for each ADC word and a plain-language verdict per chain."""
from __future__ import annotations

import numpy as np

from .protocol import SAMPLE_RATE_HZ, counts_to_mv

ROLE = {0: ("Board 1", "DC (U9)"), 1: ("Board 1", "AC (U8)"),
        2: ("Board 2", "DC (U9)"), 3: ("Board 2", "AC (U8)")}

GLITCH_COUNTS = 4096       # an isolated jump bigger than this both ways is a bit error
GLITCH_RATE_LIMIT = 0.002  # more than ~1 bad sample every 2 s -> GLITCHY

STATUS_COLORS = {"OK": "#2e9e44", "GLITCHY": "#e08a00", "STUCK": "#e08a00",
                 "ALL ZERO": "#c0392b", "ALL ONES": "#c0392b", "NO DATA": "#777777",
                 "UNUSED": "#555555"}


def check_word(x: np.ndarray) -> tuple[str, dict]:
    """Classify one word's recent samples. Returns (status, details)."""
    if x.size < 8:
        return "NO DATA", {}
    xi = x.astype(np.int64)
    d = {"mean": float(xi.mean()), "sd": float(xi.std()), "min": int(xi.min()), "max": int(xi.max())}
    d["mV"] = counts_to_mv(d["mean"])
    if (xi == 0xFFFF).all():
        return "ALL ONES", d
    if (xi == 0).all():
        return "ALL ZERO", d
    if d["min"] == d["max"]:
        return "STUCK", d
    a, b = xi[1:-1] - xi[:-2], xi[1:-1] - xi[2:]
    spikes = int(((np.abs(a) > GLITCH_COUNTS) & (np.abs(b) > GLITCH_COUNTS)
                  & (np.sign(a) == np.sign(b))).sum())
    ones = int((xi == 0xFFFF).sum())
    zeros = int((xi == 0).sum()) if np.median(xi) > 200 else 0   # dropped reads
    d["glitches"] = spikes + ones + zeros
    if d["glitches"] / xi.size > GLITCH_RATE_LIMIT:
        return "GLITCHY", d
    return "OK", d


def analyse(raw: dict, n: int) -> dict:
    return {k: check_word(np.asarray(v)[-n:]) for k, v in raw.items()}


def activity(filtered: dict, seconds: float = 0.5) -> dict:
    n = int(seconds * SAMPLE_RATE_HZ)
    return {k: float(np.asarray(v)[-n:].std()) if len(v) >= 8 else 0.0 for k, v in filtered.items()}


def word_status(status: str, w: int, boards: int) -> str:
    """Adjust a word's status for how many boards are expected on its chain."""
    if boards == 0:
        return "UNUSED"
    if boards == 1 and w >= 2:
        return "UNUSED" if status == "ALL ZERO" else status
    return status


def diagnose_chain(c: int, res: dict, boards: int) -> tuple[str, str]:
    s = [res[f"ch{c}_W{w}"][0] for w in range(4)]
    b1, b2 = s[:2], s[2:]
    dead = ("STUCK", "ALL ZERO", "ALL ONES")
    if boards == 0:
        return "UNUSED", "port not used"
    if all(x == "NO DATA" for x in s):
        return "NO DATA", "waiting for samples"
    if all(x == "ALL ONES" for x in s):
        return "ALL ONES", ("Nothing answering on this port: check the cable from the main board to "
                            "board 1's IN jack and that board 1's LED is on")
    if any(x in dead for x in b1):
        return "STUCK", (f"Board 1 reads {b1[0]}/{b1[1]}: its ADC is not converting "
                         "(check VREF0 = 3.0 V and CONVST pulses at CON0)")
    if boards == 1:
        if all(x == "ALL ZERO" for x in b2):
            ok = all(x == "OK" for x in b1)
            return ("OK" if ok else "GLITCHY"), "single board; chain end reads 0 as expected (J1 on 3-4)"
        return "GLITCHY", "expected 1 board but W2/W3 are not 0: is J1 on pins 3-4?"
    if all(x == "ALL ZERO" for x in b2):
        return "ALL ZERO", ("Board 2 not in the chain (W2/W3 = 0). Put board 1's J1 on the MIDDLE "
                            "pins 2-3 and remove its J2")
    if all(x == "ALL ONES" for x in b2):
        return "ALL ONES", ("Board 2's data is not reaching board 1: remove J2/J3/J4 on board 1, cable "
                            "board 1 OUT -> board 2 IN, check board 2's LED")
    if any(x in dead for x in b2):
        return "STUCK", f"Board 2 reads {b2[0]}/{b2[1]}: its ADC is not converting"
    if "GLITCHY" in s:
        bad = ", ".join(f"W{w}" for w in range(4) if s[w] == "GLITCHY")
        return "GLITCHY", (f"Data arrives with errors on {bad}: reseat the cables and jumpers "
                           "(errors only on W2/W3 point at the board 1 -> board 2 cable)")
    return "OK", "both boards streaming clean data"
