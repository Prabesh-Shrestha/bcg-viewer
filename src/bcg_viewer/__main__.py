"""Command line entry point:  bcg-viewer  (or  python -m bcg_viewer)."""
from __future__ import annotations

import argparse
import sys
import time

from . import __version__
from .gui_math import device_rate
from .analysis import ROLE, analyse, diagnose_chain
from .protocol import SAMPLE_RATE_HZ
from .sources import (Discovery, ReplaySource, SerialSource, Stream, TcpSource,
                      list_serial_ports)

EPILOG = """
examples:
  bcg-viewer                         open the window; connects by itself if one ESP is plugged in
  bcg-viewer --port COM5             use this serial port (Linux: /dev/ttyACM1, macOS: /dev/cu.usbmodem1101)
  bcg-viewer --host 192.168.1.42     connect over Wi-Fi to a device running Shell OTA
  bcg-viewer --replay run.csv        play back a recording
  bcg-viewer --text                  terminal report instead of a window
  bcg-viewer --list                  list serial ports and Wi-Fi devices, then exit
"""


def build_parser():
    ap = argparse.ArgumentParser(prog="bcg-viewer", description=__doc__, epilog=EPILOG,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--port", help="serial port to use")
    src.add_argument("--host", help="device IP for a Wi-Fi connection")
    src.add_argument("--replay", metavar="CSV", help="play back a recorded CSV")
    ap.add_argument("--tcp-port", type=int, default=3333, help="device TCP port (default 3333)")
    ap.add_argument("--speed", type=float, default=1.0, help="replay speed multiplier")
    ap.add_argument("--boards", type=int, nargs=2, default=[2, 2], metavar=("P1", "P2"),
                    help="sensor boards daisy-chained on port 1 and port 2: 0, 1 or 2 (default 2 2)")
    ap.add_argument("--low", type=float, default=0.5, help="band-pass low corner, Hz (default 0.5)")
    ap.add_argument("--high", type=float, default=10.0, help="band-pass high corner, Hz (default 10)")
    ap.add_argument("--seconds", type=float, default=10.0, help="plot window, seconds (default 10)")
    ap.add_argument("--csv", help="record every sample to this CSV file")
    ap.add_argument("--text", action="store_true", help="terminal report instead of a window")
    ap.add_argument("--list", action="store_true", help="list devices and exit")
    ap.add_argument("--version", action="version", version=f"bcg-viewer {__version__}")
    ap.add_argument("--screenshot", help=argparse.SUPPRESS)
    ap.add_argument("--screenshot-after", type=float, default=8.0, help=argparse.SUPPRESS)
    return ap


def list_devices(discovery):
    ports = list_serial_ports()
    print("Serial ports:")
    for p in ports:
        print(f"  {p.device:24} {p.description}{'  [ESP32]' if p.is_esp else ''}")
    if not ports:
        print("  none")
    print("Wi-Fi devices (listening 3 s)...")
    time.sleep(3)
    devs = discovery.current()
    for d in devs:
        print(f"  {d.device_id:10} {d.ip:16} port {d.port}  firmware {d.firmware}")
    if not devs:
        print("  none" + (f" ({discovery.error})" if discovery.error else ""))


def run_text(stream, boards):
    while True:
        time.sleep(1)
        t, raw, filt, count, gaps = stream.snapshot()
        rate = device_rate(t)
        res = analyse(raw, int(4 * SAMPLE_RATE_HZ))
        out = ["\033[2J\033[H"]
        info = stream.info
        if info:
            out.append(f"{info.device_id}  firmware {info.firmware}  Wi-Fi {info.state} {info.ip}")
        out.append(f"{stream.status}   samples={count}   rate={rate:.0f} Hz (want 256)   dropped={gaps}\n")
        for c in (1, 2):
            v, msg = diagnose_chain(c, res, boards[c - 1])
            out.append(f"PORT {c}: {v:9} {msg}")
            if boards[c - 1]:
                for w in range(4):
                    st, d = res[f"ch{c}_W{w}"]
                    brd, sig = ROLE[w]
                    extra = (f"mean={d['mean']:8.1f} ({d['mV']:6.1f} mV) sd={d['sd']:7.1f} "
                             f"min={d['min']:5d} max={d['max']:5d} glitches={d.get('glitches', 0)}") if d else ""
                    out.append(f"   W{w} {brd} {sig:8} {st:9} {extra}")
            out.append("")
        for m in list(stream.messages)[-3:]:
            out.append(f"[device] {m[:150]}")
        print("\n".join(out), flush=True)


def main(argv=None):
    args = build_parser().parse_args(argv)
    if any(b not in (0, 1, 2) for b in args.boards):
        sys.exit("--boards values must be 0, 1 or 2 (the firmware reads 2 boards per port)")

    discovery = Discovery()
    discovery.start()
    if args.list:
        list_devices(discovery)
        return

    stream = Stream(max(args.seconds, 4.0), args.low, args.high)
    if args.csv:
        stream.start_recording(args.csv)

    source = None
    if args.port:
        source = SerialSource(stream, args.port)
    elif args.host:
        source = TcpSource(stream, args.host, args.tcp_port)
    elif args.replay:
        source = ReplaySource(stream, args.replay, args.speed)

    try:
        if args.text:
            if source is None:
                esp = [p for p in list_serial_ports() if p.is_esp]
                if not esp:
                    sys.exit("No ESP32 serial port found. Use --port, --host or --list.")
                source = SerialSource(stream, esp[0].device)
            source.start()
            run_text(stream, args.boards)
        else:
            from .gui import run_gui
            run_gui(stream, discovery, args.boards, args.seconds, source,
                    args.screenshot, args.screenshot_after)
    except KeyboardInterrupt:
        pass
    finally:
        stream.stop_recording()


if __name__ == "__main__":
    main()
