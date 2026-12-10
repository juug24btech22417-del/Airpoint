"""Boot the real GUI offscreen, let it run briefly, then quit. Used for CI checks."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import airpoint.ui.app as app_mod  # noqa: E402


def _fake_exec(self):
    loop = QEventLoop()
    QTimer.singleShot(1800, loop.quit)
    loop.exec()
    return 0


QApplication.exec = _fake_exec  # type: ignore[method-assign]

code = app_mod.run_gui([sys.argv[0]])
print("run_gui exit:", code)
print("BOOT_OK" if code == 0 else "BOOT_FAIL")
