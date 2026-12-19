# BCG Viewer

Live viewer and health check for the BCG bed-sensor boards. It shows all
eight channels (2 ports × 2 daisy-chained boards × DC/AC), filters them
for the heartbeat band, says in plain words what is wrong when a board or
cable is not working, and records to CSV.

Works with the **Shell OTA** firmware (over USB or Wi-Fi) and with the
`bcg_sensor_test` bring-up firmware (USB).

## Install and run

### Easiest: the standalone app (no Python needed)

Download the file for your computer from the project's GitHub release
(`bcg-viewer-windows.zip`, `bcg-viewer-macos.zip`, `bcg-viewer-linux.tar.gz`),
unpack it and double-click **BCG Viewer**.

- **Windows**: if SmartScreen warns, click *More info → Run anyway*. Allow
  it on *Private networks* if the firewall asks (needed for Wi-Fi).
- **macOS**: the first time, right-click the app → *Open* → *Open* (the app
  is not signed by Apple).
- **Linux**: `chmod +x "BCG Viewer"` once, then run it. See *USB permission*
  below.

### From the source (needs Python 3.9 or newer)

| System  | Run |
|---------|-----|
| Windows | double-click `run_windows.bat` |
| macOS   | double-click `run_mac.command` (if it won't open: `chmod +x run_mac.command`) |
| Linux   | `./run_linux.sh` |

The first run creates a private Python environment in `.venv` and installs
what it needs (`requirements.txt`); later runs start straight away.
Get Python from <https://www.python.org/downloads/> (on Windows tick
*Add python.exe to PATH*).

Manual install, if you prefer:

```sh
python3 -m venv .venv
.venv/bin/pip install -e .        # Windows: .venv\Scripts\pip install -e .
.venv/bin/bcg-viewer              # or: python -m bcg_viewer
```

## Connecting

The viewer lists every serial port (ESP32 ports marked `[ESP32]` and listed
first) and every Shell OTA device it hears on the local Wi-Fi. If exactly
one ESP32 is plugged in it connects by itself.

- **USB**: plug the main board's XIAO into the computer. Linux names it
  `/dev/ttyACM0` (or `ttyACM1`, …), Windows `COM3` (or another number),
  macOS `/dev/cu.usbmodem…`. Pick it and press **Connect**.
- **Wi-Fi**: the computer must be on the same network as the device. Pick
  the `Wi-Fi BCG-XXXX` entry, or use **Wi-Fi by IP…** if discovery is
  blocked (some guest/office networks block it). The IP is shown in the
  header when connected over USB.

Command line options (`bcg-viewer --help`):

```
bcg-viewer --port COM5              specific serial port
bcg-viewer --host 192.168.1.42      Wi-Fi
bcg-viewer --replay recording.csv   play back a recording
bcg-viewer --boards 2 1             boards on port 1 and 2 (0, 1 or 2)
bcg-viewer --low 0.5 --high 10      band-pass corners
bcg-viewer --text                   terminal report, no window
bcg-viewer --list                   list devices and exit
```

## The window

- **Header**: device ID and firmware, Wi-Fi state, sample rate (should be
  256 Hz) and dropped samples (should stay 0).
- **Port banners**: green when both boards on that port are streaming clean
  data, otherwise the fault and what to check (jumpers, cables, power).
- **Plots**: one per channel. `W0/W1` are board 1 (the one cabled to the
  main board), `W2/W3` are board 2. DC = weight channel (U9), AC =
  heartbeat channel (U8).
- **Band-pass filter** (on by default, `F` toggles): 2nd-order Butterworth
  high-pass at 0.5 Hz then 2nd-order Butterworth low-pass at 10 Hz, both
  adjustable. Turn it off to see raw ADC counts (3.0 V full scale,
  65536 counts). The health checks always use the raw data.
- **Press test**: press each load cell in turn; its bar should jump.
- **Record CSV**: saves raw words and filtered values for every sample.
  **Open recording…** plays one back.
- `Space` pauses the display.

## USB permission (Linux)

If the port shows *permission denied*:

```sh
sudo usermod -aG dialout $USER     # Arch/Manjaro: uucp instead of dialout
```

then log out and back in.

## Building the standalone apps

Pushing a tag such as `v1.0.0` to GitHub runs `.github/workflows/build.yml`,
which builds the Windows, macOS and Linux apps and attaches them to that
release. It can also be started by hand from the *Actions* tab.

To build locally for the computer you are on:

```sh
pip install -r requirements-dev.txt
python scripts/build_app.py        # result in dist/
```

## Development

```sh
pip install -e ".[dev]"
pytest
```

Code layout (`src/bcg_viewer/`): `protocol.py` line format, `dsp.py`
filter, `analysis.py` health checks, `sources.py` serial / Wi-Fi / replay
and device discovery, `gui.py` window, `__main__.py` command line.
