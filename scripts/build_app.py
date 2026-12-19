"""Build a standalone app for the current OS with PyInstaller.

    python scripts/build_app.py

Output in dist/:  Windows "BCG Viewer.exe", macOS "BCG Viewer.app",
Linux "BCG Viewer" (single executable). Build on each OS for that OS.
"""
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
args = [
    sys.executable, "-m", "PyInstaller",
    "--noconfirm", "--clean",
    "--name", "BCG Viewer",
    "--windowed",
    "--onefile" if sys.platform != "darwin" else "--onedir",
    "--paths", str(root / "src"),
    "--collect-submodules", "bcg_viewer",
    "--collect-submodules", "pyqtgraph",
    "--exclude-module", "PyQt5", "--exclude-module", "PySide2", "--exclude-module", "PySide6",
    "--exclude-module", "tkinter", "--exclude-module", "matplotlib",
    str(root / "scripts" / "launcher.py"),
]
print(" ".join(args))
sys.exit(subprocess.call(args, cwd=root))
