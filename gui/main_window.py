"""Main Nucleaview window."""
from __future__ import annotations

import json
from pathlib import Path

from PyQt5.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from core.decay_logic import build_decay_tree
from gui.data_worker import DataLoadWorker
from gui.graph_view import GraphView


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Nucleaview — Radioactive Decay Explorer")
        self.resize(1250, 760)
        self.nuclides = {}
        self.database_path = ""
        self._data_worker = None

        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        self.instruction = QLabel(
            "Enter a nuclide (for example, U-238), select the first decay mode, "
            "then press Build. Data are downloaded on first launch and cached locally."
        )
        self.instruction.setWordWrap(True)
        root.addWidget(self.instruction)

        top = QHBoxLayout()
        self.iso_input = QLineEdit()
        self.iso_input.setPlaceholderText("Nuclide, e.g. U-238")
        self.decay_input = QComboBox()
        self.decay_input.addItems(["Alpha", "Beta"])
        self.build_button = QPushButton("Build")
        self.clear_button = QPushButton("Clear")
        self.save_button = QPushButton("Save")
        self.load_button = QPushButton("Load")
        self.update_button = QPushButton("Update Data")
        for widget in (
            QLabel("Nuclide:"), self.iso_input, QLabel("First decay:"),
            self.decay_input, self.build_button, self.clear_button,
            self.save_button, self.load_button, self.update_button,
        ):
            top.addWidget(widget)
        root.addLayout(top)

        self.graph_view = GraphView()
        root.addWidget(self.graph_view, stretch=1)
        self.status_label = QLabel("Preparing local nuclide database…")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        self.build_button.setEnabled(False)
        self.graph_view.node_selected.connect(self.show_nuclide_info)

        self.build_button.clicked.connect(self.on_build)
        self.clear_button.clicked.connect(self.on_clear)
        self.save_button.clicked.connect(self.on_save)
        self.load_button.clicked.connect(self.on_load)
        self.update_button.clicked.connect(self.on_update_data)
        self.iso_input.returnPressed.connect(self.on_build)

        self._start_data_load(force_refresh=False)

    def _start_data_load(self, *, force_refresh: bool) -> None:
        if self._data_worker is not None and self._data_worker.isRunning():
            return
        self.update_button.setEnabled(False)
        if not self.nuclides:
            self.build_button.setEnabled(False)
            self.status_label.setText(
                "Downloading the IAEA LiveChart dataset and creating the local cache. "
                "This is normally needed only on first launch."
            )
        else:
            self.status_label.setText("Refreshing the IAEA LiveChart dataset…")
        worker = DataLoadWorker(force_refresh=force_refresh, parent=self)
        self._data_worker = worker
        worker.loaded.connect(self._on_data_loaded)
        worker.failed.connect(self._on_data_failed)
        worker.finished.connect(lambda: self.update_button.setEnabled(True))
        worker.start()

    def _on_data_loaded(self, nuclides, path: str, count: int) -> None:
        self.nuclides = nuclides
        self.database_path = path
        self.build_button.setEnabled(True)
        self.status_label.setText(
            f"Ready: {count:,} nuclides loaded. Local database: {path}"
        )

    def _on_data_failed(self, message: str) -> None:
        if self.nuclides:
            self.build_button.setEnabled(True)
            self.status_label.setText(
                "Data update failed; the previously loaded local database is still available."
            )
        else:
            self.status_label.setText(
                "Could not load nuclide data. Check your internet connection and retry with Update Data."
            )
        QMessageBox.warning(
            self,
            "Nuclide Data",
            f"{message}\n\nYou can retry with Update Data. "
            "After a successful download the local cache works offline.",
        )

    def on_update_data(self) -> None:
        self._start_data_load(force_refresh=True)

    def on_build(self) -> None:
        name = self.iso_input.text().strip()
        if not name:
            QMessageBox.warning(self, "Input Required", "Enter a nuclide such as U-238.")
            return
        if not self.nuclides:
            QMessageBox.warning(self, "Data Not Ready", "Load the nuclide data before building a tree.")
            return
        try:
            tree = build_decay_tree(self.nuclides, name, self.decay_input.currentText())
        except ValueError as exc:
            QMessageBox.warning(self, "Nuclide Not Found", str(exc))
            return
        self.graph_view.draw_tree(tree)
        self.instruction.hide()

    def on_clear(self) -> None:
        self.graph_view.clear_graph()
        self.instruction.show()

    def show_nuclide_info(self, node: dict) -> None:
        info = node.get("nuclide_info", {})
        name = node.get("name", "Unknown")
        lines = [name]
        if info:
            lines.extend([
                f"Atomic number Z: {info.get('Z', 'unknown')}",
                f"Neutron number N: {info.get('N', 'unknown')}",
                f"Mass number A: {info.get('A', 'unknown')}",
                f"Stable: {'Yes' if info.get('stable') else 'No / not evaluated as stable'}",
                f"Half-life: {info.get('half_life') or 'not reported'} {info.get('half_life_unit', '')}".strip(),
            ])
            seconds = info.get("half_life_seconds")
            if seconds:
                lines.append(f"Half-life (seconds): {seconds}")
        lines.append(f"Tree status: {node.get('status', 'unknown')}")
        mode = node.get("mode")
        if mode:
            lines.append(f"Incoming decay: {mode}")
        branch = node.get("branching_pct")
        if branch:
            lines.append(f"Reported branching: {branch}%")
        QMessageBox.information(self, f"Nuclide: {name}", "\n".join(lines))

    def on_save(self) -> None:
        tree = self.graph_view.current_tree
        if tree is None:
            QMessageBox.information(self, "Nothing to Save", "Build or load a tree first.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Decay Tree", "decay_tree.json", "Nucleaview JSON (*.json)"
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as stream:
                json.dump(tree, stream, ensure_ascii=False, indent=2)
        except OSError as exc:
            QMessageBox.critical(self, "Save Error", str(exc))

    def on_load(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Load Decay Tree", str(Path.home()), "Nucleaview JSON (*.json)"
        )
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as stream:
                tree = json.load(stream)
            if not isinstance(tree, dict) or not isinstance(tree.get("children"), list) or not tree.get("name"):
                raise ValueError("The selected file is not a valid Nucleaview tree.")
            self.graph_view.draw_tree(tree)
            self.instruction.hide()
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            QMessageBox.critical(self, "Load Error", str(exc))
