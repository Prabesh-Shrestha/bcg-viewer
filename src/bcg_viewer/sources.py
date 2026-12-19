"""Where samples come from: USB serial, Wi-Fi (TCP), or a recorded CSV.

All sources feed one `Stream`, which keeps ring buffers of raw and filtered
values, counts dropped samples and optionally records to CSV.
"""
from __future__ import annotations

import csv
import re
import socket
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field

import numpy as np
import serial
from serial.tools import list_ports

from .dsp import BandPass
from .protocol import (BEACON_PORT, SAMPLE_RATE_HZ, TCP_PORT, WORDS, DeviceInfo,
                       parse_beacon, parse_info, parse_sample)

ESPRESSIF_VID = 0x303A
_FRAGMENT_RE = re.compile(r"[0-9a-fA-F]{16}")   # piece of a cut-off sample line


# ------------------------------------------------------------------ buffers
class Stream:
    """Thread-safe sample store shared by a source (writer) and the UI (reader)."""

    def __init__(self, seconds: float = 10.0, low_hz: float = 0.5, high_hz: float = 10.0):
        self.maxlen = int(seconds * SAMPLE_RATE_HZ)
        self.lock = threading.Lock()
        self.low_hz, self.high_hz = low_hz, high_hz
        self.status = "not connected"
        self.info: DeviceInfo | None = None
        self.messages: deque = deque(maxlen=50)
        self.csv_file = None
        self.csv_writer = None
        self.recording_path = None
        self.reset()

    def reset(self):
        with self.lock:
            self.t = deque(maxlen=self.maxlen)
            self.raw = {k: deque(maxlen=self.maxlen) for k in WORDS}
            self.filt = {k: deque(maxlen=self.maxlen) for k in WORDS}
            self.filters = {k: BandPass(self.low_hz, self.high_hz) for k in WORDS}
            self.count = 0
            self.gaps = 0
            self.prev_seq = None
            # the device may hold a backlog with holes from before we connected
            self.ignore_gaps_until = time.time() + 2.0

    def set_filter(self, low_hz: float, high_hz: float):
        with self.lock:
            self.low_hz, self.high_hz = low_hz, high_hz
            self.filters = {k: BandPass(low_hz, high_hz) for k in WORDS}
            # re-filter what is on screen so the change shows immediately
            for k in WORDS:
                f = self.filters[k]
                self.filt[k] = deque((f.step(v, v not in (0, 0xFFFF)) for v in self.raw[k]),
                                     maxlen=self.maxlen)

    def feed_line(self, line: str):
        sample = parse_sample(line)
        if sample is None:
            info = parse_info(line)
            if info:
                self.info = info
            elif line.strip() and not _FRAGMENT_RE.search(line):
                self.messages.append(line.strip())
            return
        with self.lock:
            if self.prev_seq is not None:
                if sample.seq < self.prev_seq:          # device restarted
                    self.messages.append("device restarted")
                    self.t.clear()
                    for k in WORDS:
                        self.raw[k].clear()
                        self.filt[k].clear()
                elif sample.seq != self.prev_seq + 1 and time.time() > self.ignore_gaps_until:
                    self.gaps += 1
            self.prev_seq = sample.seq
            self.t.append(sample.t_us / 1e6)
            fvals = {}
            for k in WORDS:
                v = sample.words[k]
                self.raw[k].append(v)
                fvals[k] = self.filters[k].step(v, v not in (0, 0xFFFF))
                self.filt[k].append(fvals[k])
            self.count += 1
            if self.csv_writer:
                self.csv_writer.writerow([sample.seq, sample.t_us, sample.raw1, sample.raw2]
                                         + [sample.words[k] for k in WORDS]
                                         + [f"{fvals[k]:.2f}" for k in WORDS])

    def snapshot(self):
        with self.lock:
            return (np.array(self.t),
                    {k: np.array(v) for k, v in self.raw.items()},
                    {k: np.array(v) for k, v in self.filt.items()},
                    self.count, self.gaps)

    # -- recording
    def start_recording(self, path: str):
        self.stop_recording()
        f = open(path, "w", newline="")
        w = csv.writer(f)
        w.writerow(["seq", "t_us", "chain1_raw", "chain2_raw"] + WORDS + [f"f_{k}" for k in WORDS])
        with self.lock:
            self.csv_file, self.csv_writer, self.recording_path = f, w, path

    def stop_recording(self):
        with self.lock:
            f, self.csv_file, self.csv_writer, self.recording_path = self.csv_file, None, None, None
        if f:
            f.close()


# ------------------------------------------------------------------ sources
class Source(threading.Thread):
    label = "source"

    def __init__(self, stream: Stream):
        super().__init__(daemon=True)
        self.stream = stream
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def _feed_bytes(self, pending: bytes, data: bytes) -> bytes:
        pending += data
        *lines, pending = pending.split(b"\n")
        for raw in lines:
            self.stream.feed_line(raw.decode(errors="replace"))
        return pending


class SerialSource(Source):
    """USB serial (Linux /dev/ttyACM*, /dev/ttyUSB*; Windows COMx; macOS /dev/cu.*)."""

    def __init__(self, stream: Stream, port: str, reset_if_silent: bool = True):
        super().__init__(stream)
        self.port = port
        self.label = port
        self.reset_if_silent = reset_if_silent
        self.reset_requested = False

    def _open(self):
        ser = serial.Serial()
        ser.port = self.port
        ser.baudrate = 115200
        ser.timeout = 0.2
        # Opening a port raises DTR and RTS; pyserial then applies DTR before RTS.
        # Ending at DTR=1, RTS=0 never passes through the ESP32's reset state
        # (RTS=1 with DTR=0), so connecting does not restart the device.
        ser.dtr = True
        ser.rts = False
        ser.open()
        return ser

    def request_reset(self):
        self.reset_requested = True

    @staticmethod
    def _reset(ser):
        ser.dtr, ser.rts = False, True
        time.sleep(0.1)
        ser.rts = False

    def run(self):
        ser = None
        pending = b""
        while not self.stopped:
            if ser is None:
                try:
                    ser = self._open()
                    self.stream.status = f"connected to {self.port}"
                    opened_at, got_data, did_reset = time.time(), False, False
                except (serial.SerialException, OSError) as e:
                    self.stream.status = f"cannot open {self.port}: {friendly_serial_error(e)}"
                    time.sleep(1)
                    continue
            try:
                if self.reset_requested:
                    self.reset_requested = False
                    self._reset(ser)
                data = ser.read(4096)
            except (serial.SerialException, OSError):
                self.stream.status = f"{self.port} disconnected - waiting for it to come back"
                try:
                    ser.close()
                except Exception:
                    pass
                ser = None
                time.sleep(1)
                continue
            if data:
                got_data = True
                pending = self._feed_bytes(pending, data)
            elif (self.reset_if_silent and not got_data and not did_reset
                  and time.time() - opened_at > 3):
                # older firmware stalls its USB output if nobody read it; a reset restarts it
                did_reset = True
                self.stream.messages.append("no data for 3 s - resetting the device")
                self._reset(ser)
        if ser:
            ser.close()


class TcpSource(Source):
    """Wi-Fi: connects to the device's TCP stream (Shell OTA firmware)."""

    def __init__(self, stream: Stream, host: str, port: int = TCP_PORT):
        super().__init__(stream)
        self.host, self.port = host, port
        self.label = f"{host}:{port}"

    def run(self):
        while not self.stopped:
            try:
                sock = socket.create_connection((self.host, self.port), timeout=5)
            except OSError as e:
                self.stream.status = f"cannot reach {self.label}: {e.strerror or e} - retrying"
                time.sleep(2)
                continue
            sock.settimeout(0.5)
            self.stream.status = f"connected to {self.label} over Wi-Fi"
            pending, last_data = b"", time.time()
            while not self.stopped:
                try:
                    data = sock.recv(8192)
                    if not data:
                        break
                    last_data = time.time()
                    pending = self._feed_bytes(pending, data)
                except socket.timeout:
                    if time.time() - last_data > 10:
                        break
                except OSError:
                    break
            sock.close()
            if not self.stopped:
                self.stream.status = f"lost {self.label} - reconnecting"
                time.sleep(1)


class ReplaySource(Source):
    """Plays back a CSV recorded by this viewer (or the older test scripts)."""

    def __init__(self, stream: Stream, path: str, speed: float = 1.0, loop: bool = False):
        super().__init__(stream)
        self.path, self.speed, self.loop = path, speed, loop
        self.label = f"replay {path}"

    def run(self):
        with open(self.path, newline="") as f:
            rows = list(csv.DictReader(f))
        if not rows:
            self.stream.status = f"{self.path} has no samples"
            return
        while not self.stopped:
            self.stream.status = f"replaying {self.path}"
            t0_wall, t0 = time.time(), int(rows[0]["t_us"])
            for r in rows:
                if self.stopped:
                    return
                t_us = int(r["t_us"])
                while (time.time() - t0_wall) * self.speed < (t_us - t0) / 1e6:
                    if self.stopped:
                        return
                    time.sleep(0.002)
                self.stream.feed_line(f"S,{r['seq']},{t_us},{r['chain1_raw']},{r['chain2_raw']}")
            if not self.loop:
                self.stream.status = f"replay finished ({len(rows)} samples)"
                return
            self.stream.prev_seq = None


# ---------------------------------------------------------------- discovery
@dataclass
class PortInfo:
    device: str
    description: str
    is_esp: bool


def list_serial_ports() -> list[PortInfo]:
    """All serial ports, ESP32 USB ports first. Works on Linux, Windows and macOS."""
    ports = []
    for p in list_ports.comports():
        if sys.platform == "darwin" and p.device.startswith("/dev/tty."):
            continue  # macOS lists each port twice; /dev/cu.* is the one to open
        is_esp = p.vid == ESPRESSIF_VID or "ttyACM" in p.device or "usbmodem" in p.device
        if p.vid is None and not is_esp and sys.platform.startswith("linux") \
                and p.device.startswith("/dev/ttyS"):
            continue  # legacy on-board serial ports, never the device
        desc = p.description if p.description and p.description != "n/a" else ""
        ports.append(PortInfo(p.device, desc, is_esp))
    ports.sort(key=lambda p: (not p.is_esp, p.device))
    return ports


@dataclass
class WifiDevice:
    device_id: str
    firmware: str
    ip: str
    port: int
    last_seen: float = field(default_factory=time.time)


class Discovery(threading.Thread):
    """Listens for the UDP beacons Shell OTA devices broadcast on the local network."""

    def __init__(self, port: int = BEACON_PORT):
        super().__init__(daemon=True)
        self.port = port
        self.devices: dict[str, WifiDevice] = {}
        self.lock = threading.Lock()
        self.error = None

    def run(self):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            sock.bind(("", self.port))
        except OSError as e:
            self.error = f"Wi-Fi discovery unavailable: {e}"
            return
        while True:
            try:
                data, addr = sock.recvfrom(512)
            except OSError:
                time.sleep(1)
                continue
            b = parse_beacon(data)
            if b:
                dev_id, fw, ip, port = b
                with self.lock:
                    self.devices[dev_id] = WifiDevice(dev_id, fw, ip or addr[0], port)

    def current(self, max_age: float = 10.0) -> list[WifiDevice]:
        now = time.time()
        with self.lock:
            return sorted((d for d in self.devices.values() if now - d.last_seen < max_age),
                          key=lambda d: d.device_id)


def friendly_serial_error(e: Exception) -> str:
    text = str(e)
    if "Permission denied" in text and sys.platform.startswith("linux"):
        return ("permission denied - run:  sudo usermod -aG dialout $USER  "
                "(and uucp on Arch), then log out and back in")
    if "Access is denied" in text or "PermissionError" in text:
        return "port is busy - close other programs using it (serial monitor, Arduino, idf.py)"
    if "Device or resource busy" in text or "Resource busy" in text:
        return "port is busy - close other programs using it (serial monitor, idf.py monitor)"
    return text
