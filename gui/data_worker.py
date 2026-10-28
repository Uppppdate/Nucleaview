"""Background dataset initialization/refresh so the GUI remains responsive."""
from __future__ import annotations

from PyQt5.QtCore import QThread, pyqtSignal

from core.data_loader import ensure_database, load_nuclides


class DataLoadWorker(QThread):
    loaded = pyqtSignal(object, str, int)
    failed = pyqtSignal(str)

    def __init__(self, force_refresh: bool = False, parent=None):
        super().__init__(parent)
        self.force_refresh = force_refresh

    def run(self) -> None:
        try:
            path = ensure_database(force_refresh=self.force_refresh)
            nuclides = load_nuclides(path)
            self.loaded.emit(nuclides, str(path), len(nuclides))
        except Exception as exc:
            self.failed.emit(str(exc))
