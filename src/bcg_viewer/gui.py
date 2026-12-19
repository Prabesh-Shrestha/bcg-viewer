"""Main window: device picker, live plots, chain health banners and press test."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from . import __version__
from .gui_math import device_rate
from .analysis import ROLE, STATUS_COLORS, activity, analyse, diagnose_chain, word_status
from .protocol import SAMPLE_RATE_HZ, WORDS
from .sources import (Discovery, ReplaySource, SerialSource, Stream, TcpSource,
                      list_serial_ports)

STATS_SECONDS = 4.0
TRACE_COLOR = "#4aa3ff"


class MainWindow(QtWidgets.QWidget):
    def __init__(self, stream: Stream, discovery: Discovery, boards=(2, 2), window_s=10.0,
                 initial=None):
        super().__init__()
        self.stream, self.discovery = stream, discovery
        self.source = None
        self.window_s = window_s
        self.boards = list(boards)
        self.rate = 0.0
        self.paused = False

        self.setWindowTitle(f"BCG Viewer {__version__}")
        self.setStyleSheet("QWidget{background:#111418;color:#d0d4da;font-size:12px}"
                           "QPushButton,QComboBox,QDoubleSpinBox,QSpinBox{background:#1d2228;"
                           "border:1px solid #3a424c;border-radius:4px;padding:3px 8px}"
                           "QPushButton:checked{background:#8a2020}"
                           "QPushButton:hover{border-color:#4aa3ff}")
        root = QtWidgets.QVBoxLayout(self)

        # --- connection bar
        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(QtWidgets.QLabel("Device:"))
        self.device_box = QtWidgets.QComboBox()
        self.device_box.setMinimumWidth(360)
        bar.addWidget(self.device_box)
        self.refresh_btn = QtWidgets.QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh_devices)
        bar.addWidget(self.refresh_btn)
        self.connect_btn = QtWidgets.QPushButton("Connect")
        self.connect_btn.clicked.connect(self.toggle_connect)
        bar.addWidget(self.connect_btn)
        ip_btn = QtWidgets.QPushButton("Wi-Fi by IP…")
        ip_btn.clicked.connect(self.connect_by_ip)
        bar.addWidget(ip_btn)
        open_btn = QtWidgets.QPushButton("Open recording…")
        open_btn.clicked.connect(self.open_recording)
        bar.addWidget(open_btn)
        self.reset_btn = QtWidgets.QPushButton("Reset device")
        self.reset_btn.setToolTip("Restart the ESP (USB connections only)")
        self.reset_btn.clicked.connect(self.reset_device)
        bar.addWidget(self.reset_btn)
        bar.addStretch(1)
        self.record_btn = QtWidgets.QPushButton("● Record CSV")
        self.record_btn.setCheckable(True)
        self.record_btn.toggled.connect(self.toggle_record)
        bar.addWidget(self.record_btn)
        root.addLayout(bar)

        # --- display options
        opts = QtWidgets.QHBoxLayout()
        self.filter_chk = QtWidgets.QCheckBox("Band-pass filter")
        self.filter_chk.setChecked(True)
        self.filter_chk.setToolTip("2nd-order Butterworth high-pass + 2nd-order low-pass (F key)")
        opts.addWidget(self.filter_chk)
        self.low_spin = self._spin(0.05, 20.0, stream.low_hz, 0.1, " Hz")
        self.high_spin = self._spin(1.0, 100.0, stream.high_hz, 1.0, " Hz")
        for s in (self.low_spin, self.high_spin):
            s.editingFinished.connect(self.filter_changed)
        opts.addWidget(self.low_spin)
        opts.addWidget(QtWidgets.QLabel("to"))
        opts.addWidget(self.high_spin)
        opts.addSpacing(24)
        self.board_spins = []
        for c in (1, 2):
            opts.addWidget(QtWidgets.QLabel(f"Boards on port {c}:"))
            sp = QtWidgets.QSpinBox()
            sp.setRange(0, 2)
            sp.setValue(self.boards[c - 1])
            sp.valueChanged.connect(lambda v, i=c - 1: self._set_boards(i, v))
            self.board_spins.append(sp)
            opts.addWidget(sp)
        opts.addSpacing(24)
        opts.addWidget(QtWidgets.QLabel("Window:"))
        self.window_spin = self._spin(2, 60, window_s, 1, " s", decimals=0)
        self.window_spin.valueChanged.connect(self._set_window)
        opts.addWidget(self.window_spin)
        opts.addStretch(1)
        opts.addWidget(QtWidgets.QLabel("Space = pause, F = filter on/off"))
        root.addLayout(opts)

        self.header = QtWidgets.QLabel()
        self.header.setTextFormat(QtCore.Qt.TextFormat.RichText)
        root.addWidget(self.header)

        # --- chain banners
        brow = QtWidgets.QHBoxLayout()
        self.banners = {}
        for c in (1, 2):
            lab = QtWidgets.QLabel()
            lab.setWordWrap(True)
            lab.setMinimumHeight(50)
            self.banners[c] = lab
            brow.addWidget(lab)
        root.addLayout(brow)

        # --- plots: rows = W0..W3, columns = chain 1, chain 2
        pg.setConfigOptions(antialias=True, background="#111418", foreground="#d0d4da")
        self.glw = pg.GraphicsLayoutWidget()
        root.addWidget(self.glw, stretch=1)
        self.plots, self.curves = {}, {}
        for w in range(4):
            for c in (1, 2):
                k = f"ch{c}_W{w}"
                p = self.glw.addPlot(row=w, col=c - 1)
                p.showGrid(x=True, y=True, alpha=0.25)
                p.setXRange(-window_s, 0, padding=0)
                if w == 3:
                    p.setLabel("bottom", "seconds")
                self.curves[k] = p.plot(pen=pg.mkPen(TRACE_COLOR, width=1))
                self.plots[k] = p

        # --- press test
        root.addWidget(QtWidgets.QLabel(
            "<b>Press test</b>: press each load cell in turn - its bar should jump "
            "(filtered signal spread over the last 0.5 s, relative to the largest)"))
        self.bars_w = pg.PlotWidget()
        self.bars_w.setMaximumHeight(130)
        self.bars_w.setMouseEnabled(False, False)
        self.bars_w.hideButtons()
        labels = [f"P{c} B{1 + w // 2} {'DC' if w % 2 == 0 else 'AC'}" for c in (1, 2) for w in range(4)]
        self.bars_w.getAxis("bottom").setTicks([list(enumerate(labels))])
        self.bars_w.setYRange(0, 1.05)
        self.bars = pg.BarGraphItem(x=np.arange(8), height=np.zeros(8), width=0.7, brush=TRACE_COLOR)
        self.bars_w.addItem(self.bars)
        root.addWidget(self.bars_w)

        QtGui.QShortcut(QtGui.QKeySequence("Space"), self, activated=self._toggle_pause)
        QtGui.QShortcut(QtGui.QKeySequence("F"), self,
                        activated=lambda: self.filter_chk.setChecked(not self.filter_chk.isChecked()))

        self.refresh_devices()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.update_view)
        self.timer.start(100)
        self.scan_timer = QtCore.QTimer(self)
        self.scan_timer.timeout.connect(self._auto_refresh)
        self.scan_timer.start(2000)

        if initial is not None:
            self.start_source(initial)
        else:
            esp_ports = [p for p in list_serial_ports() if p.is_esp]
            if len(esp_ports) == 1:
                self.start_source(SerialSource(stream, esp_ports[0].device))

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _spin(lo, hi, val, step, suffix, decimals=2):
        s = QtWidgets.QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setDecimals(decimals)
        s.setSingleStep(step)
        s.setValue(val)
        s.setSuffix(suffix)
        return s

    def _set_boards(self, i, v):
        self.boards[i] = v

    def _set_window(self, v):
        self.window_s = float(v)
        self.stream.maxlen = int(max(v, STATS_SECONDS) * SAMPLE_RATE_HZ)
        self.stream.reset()
        for p in self.plots.values():
            p.setXRange(-v, 0, padding=0)

    def _toggle_pause(self):
        self.paused = not self.paused

    # -------------------------------------------------------- connections
    def refresh_devices(self):
        current = self.device_box.currentData()
        self.device_box.clear()
        for p in list_serial_ports():
            tag = "  [ESP32]" if p.is_esp else ""
            self.device_box.addItem(f"USB  {p.device}  {p.description}{tag}", ("serial", p.device))
        for d in self.discovery.current():
            self.device_box.addItem(f"Wi-Fi  {d.device_id}  {d.ip}  (fw {d.firmware})",
                                    ("tcp", d.ip, d.port))
        if self.device_box.count() == 0:
            self.device_box.addItem("no devices found - plug in the USB cable or join its Wi-Fi", None)
        if current is not None:
            i = self.device_box.findData(current)
            if i >= 0:
                self.device_box.setCurrentIndex(i)

    def _auto_refresh(self):
        if self.source is None and not self.device_box.view().isVisible():
            self.refresh_devices()

    def toggle_connect(self):
        if self.source is not None:
            self.stop_source()
            return
        data = self.device_box.currentData()
        if not data:
            return
        if data[0] == "serial":
            self.start_source(SerialSource(self.stream, data[1]))
        else:
            self.start_source(TcpSource(self.stream, data[1], data[2]))

    def connect_by_ip(self):
        text, ok = QtWidgets.QInputDialog.getText(
            self, "Connect over Wi-Fi", "Device IP address (shown in the viewer over USB, "
            "or in your router):")
        if ok and text.strip():
            self.stop_source()
            host, _, port = text.strip().partition(":")
            self.start_source(TcpSource(self.stream, host, int(port) if port else 3333))

    def open_recording(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open recording", "", "CSV files (*.csv)")
        if path:
            self.stop_source()
            self.start_source(ReplaySource(self.stream, path))

    def reset_device(self):
        if isinstance(self.source, SerialSource):
            self.source.request_reset()

    def start_source(self, source):
        self.stop_source()
        self.stream.reset()
        self.stream.info = None
        self.source = source
        source.start()
        self.connect_btn.setText("Disconnect")
        self.reset_btn.setEnabled(isinstance(source, SerialSource))

    def stop_source(self):
        if self.source is not None:
            self.source.stop()
            self.source = None
            self.stream.status = "not connected"
        self.connect_btn.setText("Connect")

    def toggle_record(self, on):
        if on:
            default = f"bcg_{datetime.now():%Y%m%d_%H%M%S}.csv"
            path, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, "Record to", str(Path.home() / default), "CSV files (*.csv)")
            if not path:
                self.record_btn.setChecked(False)
                return
            self.stream.start_recording(path)
            self.record_btn.setText("■ Stop recording")
        else:
            self.stream.stop_recording()
            self.record_btn.setText("● Record CSV")

    def filter_changed(self):
        lo, hi = self.low_spin.value(), self.high_spin.value()
        if lo >= hi:
            self.low_spin.setValue(self.stream.low_hz)
            self.high_spin.setValue(self.stream.high_hz)
            return
        if (lo, hi) != (self.stream.low_hz, self.stream.high_hz):
            self.stream.set_filter(lo, hi)

    # ------------------------------------------------------------- drawing
    def _banner(self, c, verdict, msg):
        col = STATUS_COLORS.get(verdict, "#777")
        return (f"<div style='background:{col};color:white;padding:6px;'>"
                f"<b>PORT {c} &nbsp; {verdict}</b><br>{msg}</div>")

    def update_view(self):
        t, raw, filt, count, gaps = self.stream.snapshot()
        self.rate = device_rate(t)
        filtered = self.filter_chk.isChecked()
        info = self.stream.info
        dev = (f"<b>{info.device_id}</b> fw {info.firmware} &nbsp; Wi-Fi: {info.state}"
               + (f" ({info.ip})" if info.ip not in ("-", "") else "") + " &nbsp;|&nbsp; ") if info else ""
        rate_ok = abs(self.rate - SAMPLE_RATE_HZ) < 20 or isinstance(self.source, ReplaySource)
        rec = (f" &nbsp;|&nbsp; <span style='color:#ff6b5b'>recording {self.stream.recording_path}</span>"
               if self.stream.recording_path else "")
        msg = self.stream.messages[-1] if self.stream.messages else ""
        self.header.setText(
            f"{dev}{self.stream.status} &nbsp;|&nbsp; samples {count} &nbsp;|&nbsp; rate "
            f"<span style='color:{'#5fd16f' if rate_ok else '#ff6b5b'}'>{self.rate:.0f} Hz</span>"
            f" &nbsp;|&nbsp; dropped <span style='color:{'#5fd16f' if gaps == 0 else '#ff6b5b'}'>{gaps}</span>"
            f" &nbsp;|&nbsp; view: <b>{'band-pass %.2g-%.3g Hz' % (self.stream.low_hz, self.stream.high_hz) if filtered else 'raw ADC counts'}</b>"
            f"{' &nbsp;|&nbsp; <b>PAUSED</b>' if self.paused else ''}{rec}"
            + (f"<br><span style='color:#8a929c'>{msg[:160]}</span>" if msg else ""))
        if self.paused:
            return
        if t.size == 0:
            for c in (1, 2):
                self.banners[c].setText(self._banner(c, "NO DATA", "waiting for samples"))
            for k in WORDS:
                self.curves[k].setData([], [])
            return
        res = analyse(raw, int(STATS_SECONDS * SAMPLE_RATE_HZ))
        for c in (1, 2):
            self.banners[c].setText(self._banner(c, *diagnose_chain(c, res, self.boards[c - 1])))
        tt = t - t[-1]
        for w in range(4):
            for c in (1, 2):
                k = f"ch{c}_W{w}"
                st, d = res[k]
                st = word_status(st, w, self.boards[c - 1])
                col = STATUS_COLORS.get(st, "#777")
                y = filt[k] if filtered else raw[k]
                n = min(len(tt), len(y))
                self.curves[k].setData(tt[-n:], y[-n:])
                self.curves[k].setPen(pg.mkPen(TRACE_COLOR if st == "OK" else col, width=1))
                brd, sig = ROLE[w]
                extra = (f"mean {d['mean']:.0f} ({d['mV']:.1f} mV) sd {d['sd']:.1f} "
                         f"min {d['min']} max {d['max']}"
                         + (f" glitches {d['glitches']}" if d.get("glitches") else "")) if d else ""
                self.plots[k].setTitle(
                    f"<span style='color:{col}'><b>Port {c} W{w} {brd} {sig} - {st}</b></span>"
                    f"<span style='font-size:9pt'>&nbsp; {extra}</span>", size="9pt")
        a = activity(filt)
        h = np.array([a[k] for k in WORDS])
        top = h.max()
        hn = h / top if top > 0 else h
        self.bars.setOpts(height=hn, brushes=["#ffb000" if top > 0 and v == top else TRACE_COLOR for v in h])

    def closeEvent(self, ev):
        self.stop_source()
        self.stream.stop_recording()
        super().closeEvent(ev)


def run_gui(stream, discovery, boards, window_s, initial=None, screenshot=None, screenshot_after=8.0):
    app = pg.mkQApp("BCG Viewer")
    win = MainWindow(stream, discovery, boards, window_s, initial)
    win.resize(1400, 950)
    win.show()
    if screenshot:
        def grab():
            win.update_view()
            win.grab().save(screenshot)
            app.quit()
        QtCore.QTimer.singleShot(int(screenshot_after * 1000), grab)
    app.exec()
