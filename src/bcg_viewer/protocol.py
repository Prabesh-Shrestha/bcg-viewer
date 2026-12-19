"""Text protocol spoken by the BCG firmware (Shell OTA and bcg_sensor_test).

Sample line, one per sample at 256 Hz:
    S,<seq>,<t_us>,<chain1 hex64>,<chain2 hex64>

Info line, every few seconds (Shell OTA only):
    I,<device id>,<firmware version>,<ip or ->,<setup|online|offline>

Wi-Fi discovery beacon (UDP broadcast, Shell OTA only):
    BCGBEACON,<device id>,<firmware version>,<ip>,<tcp port>

Each 64-bit chain is four 16-bit words, MSB first. With two sensor boards
daisy-chained on a port:
    W0 = board 1 U9 DC channel     W1 = board 1 U8 AC channel
    W2 = board 2 U9 DC channel     W3 = board 2 U8 AC channel
"""
from __future__ import annotations

import re
from dataclasses import dataclass

SAMPLE_RATE_HZ = 256.0
ADC_REF_MV = 3000.0          # REF3230 reference = ADC full scale
TCP_PORT = 3333
BEACON_PORT = 3334

WORDS = [f"ch{c}_W{w}" for c in (1, 2) for w in range(4)]

# search, not match: a log message can be printed into the middle of a line
_SAMPLE_RE = re.compile(r"S,(\d+),(-?\d+),([0-9a-fA-F]{16}),([0-9a-fA-F]{16})")
_INFO_RE = re.compile(r"(?:^|\s)I,([^,\s]+),([^,\s]+),([^,\s]+),(\w+)")


@dataclass
class Sample:
    seq: int
    t_us: int
    raw1: str
    raw2: str
    words: dict


@dataclass
class DeviceInfo:
    device_id: str
    firmware: str
    ip: str
    state: str


def split_chain(raw: int) -> list[int]:
    return [(raw >> (48 - 16 * w)) & 0xFFFF for w in range(4)]


def parse_sample(line: str) -> Sample | None:
    m = _SAMPLE_RE.search(line)
    if not m:
        return None
    seq, t_us = int(m.group(1)), int(m.group(2))
    raw1, raw2 = m.group(3).lower(), m.group(4).lower()
    words = {}
    for c, raw in ((1, int(raw1, 16)), (2, int(raw2, 16))):
        for w, v in enumerate(split_chain(raw)):
            words[f"ch{c}_W{w}"] = v
    return Sample(seq, t_us, raw1, raw2, words)


def parse_info(line: str) -> DeviceInfo | None:
    m = _INFO_RE.search(line)
    if not m:
        return None
    return DeviceInfo(*m.groups())


def parse_beacon(payload: bytes) -> tuple[str, str, str, int] | None:
    try:
        parts = payload.decode("ascii").strip().split(",")
    except UnicodeDecodeError:
        return None
    if len(parts) != 5 or parts[0] != "BCGBEACON":
        return None
    try:
        return parts[1], parts[2], parts[3], int(parts[4])
    except ValueError:
        return None


def counts_to_mv(counts: float) -> float:
    return counts / 65536.0 * ADC_REF_MV
