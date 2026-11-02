"""Main Nucleaview window."""
from __future__ import annotations

import json
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.decay_logic import build_decay_tree
from gui.calculator_dialog import DecayCalculatorDialog
from gui.data_worker import DataLoadWorker
from gui.graph_view import GraphView
from gui.nuclide_chart import NuclideChartDialog


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Nucleaview — Radioactive Decay Explorer")
        self.resize(1320, 790)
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
        self.decay_input.addItems(["All decay modes", "Alpha", "Beta−", "Beta+", "Electron capture", "Beta (all modes)"])
        self.build_button = QPushButton("Build")
        self.clear_button = QPushButton("Clear")
        self.save_button = QPushButton("Save")
        self.load_button = QPushButton("Load")
        self.update_button = QPushButton("Update Data")
        self.gif_button = QPushButton("Save GIF")
        self.chart_button = QPushButton("Nuclide Chart")
        self.calculator_button = QPushButton("Calculate Mass")
        for widget in (
            QLabel("Nuclide:"), self.iso_input, QLabel("First decay:"),
            self.decay_input, self.build_button, self.clear_button,
            self.save_button, self.load_button, self.gif_button, self.chart_button, self.calculator_button, self.update_button,
        ):
            top.addWidget(widget)
        root.addLayout(top)

        workspace = QHBoxLayout()
        self.graph_view = GraphView()
        workspace.addWidget(self.graph_view, stretch=1)
        workspace.addWidget(self._create_graph_settings_panel(), stretch=0)
        root.addLayout(workspace, stretch=1)

        self.status_label = QLabel("Preparing local nuclide database…")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        self.build_button.setEnabled(False)
        self.chart_button.setEnabled(False)
        self.build_button.clicked.connect(self.on_build)
        self.clear_button.clicked.connect(self.on_clear)
        self.save_button.clicked.connect(self.on_save)
        self.load_button.clicked.connect(self.on_load)
        self.update_button.clicked.connect(self.on_update_data)
        self.gif_button.clicked.connect(self.on_export_gif)
        self.chart_button.clicked.connect(self.on_open_nuclide_chart)
        self.calculator_button.clicked.connect(self.on_open_calculator)
        self.iso_input.returnPressed.connect(self.on_build)

        self._start_data_load(force_refresh=False)

    def _create_graph_settings_panel(self) -> QWidget:
        panel = QFrame()
        panel.setFrameShape(QFrame.StyledPanel)
        panel.setMinimumWidth(230)
        panel.setMaximumWidth(285)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        title = QLabel("Graph Settings")
        title.setStyleSheet("font-size: 15px; font-weight: bold;")
        layout.addWidget(title)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft)

        self.edge_length_input = QSpinBox()
        self.edge_length_input.setRange(90, 300)
        self.edge_length_input.setSingleStep(10)
        self.edge_length_input.setSuffix(" px")
        self.edge_length_input.setValue(self.graph_view.edge_length)
        form.addRow("Link length:", self.edge_length_input)

        self.edge_width_input = QDoubleSpinBox()
        self.edge_width_input.setRange(0.5, 8.0)
        self.edge_width_input.setSingleStep(0.5)
        self.edge_width_input.setDecimals(1)
        self.edge_width_input.setSuffix(" px")
        self.edge_width_input.setValue(self.graph_view.edge_width)
        form.addRow("Link thickness:", self.edge_width_input)

        self.node_size_input = QSpinBox()
        self.node_size_input.setRange(36, 76)
        self.node_size_input.setSingleStep(2)
        self.node_size_input.setSuffix(" px")
        self.node_size_input.setValue(self.graph_view.node_diameter)
        form.addRow("Node size:", self.node_size_input)

        self.animation_speed_input = QSpinBox()
        self.animation_speed_input.setRange(100, 1500)
        self.animation_speed_input.setSingleStep(50)
        self.animation_speed_input.setSuffix(" ms / level")
        self.animation_speed_input.setValue(self.graph_view.animation_speed_ms)
        form.addRow("Animation speed:", self.animation_speed_input)
        layout.addLayout(form)

        help_label = QLabel(
            "Navigation\n"
            "• Mouse wheel: zoom in / out (5% per step)\n"
            "• Hold left mouse button and drag: move the graph\n"
            "• Build animates the tree by generation\n"
            "• Animation speed controls milliseconds per generation\n"
            "• Save GIF exports the reveal animation\n"
            "• Hover over a node: view and copy nuclide data"
        )
        help_label.setWordWrap(True)
        layout.addWidget(help_label)
        layout.addStretch(1)

        self.edge_length_input.valueChanged.connect(self._apply_graph_settings)
        self.edge_width_input.valueChanged.connect(self._apply_graph_settings)
        self.node_size_input.valueChanged.connect(self._apply_graph_settings)
        self.animation_speed_input.valueChanged.connect(self.graph_view.set_animation_speed)
        return panel

    def _apply_graph_settings(self, *_args) -> None:
        self.graph_view.set_graph_settings(
            edge_length=self.edge_length_input.value(),
            edge_width=self.edge_width_input.value(),
            node_diameter=self.node_size_input.value(),
        )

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
        self.chart_button.setEnabled(True)
        self.build_button.setEnabled(True)
        self.status_label.setText(
            f"Ready: {count:,} nuclides loaded. Local database: {path}"
        )

    def _on_data_failed(self, message: str) -> None:
        if self.nuclides:
            self.build_button.setEnabled(True)
            self.chart_button.setEnabled(True)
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

    def on_open_calculator(self) -> None:\n        if not self.nuclides:\n            QMessageBox.information(self, "Nuclide Data", "Load nuclide data before calculating decay.")\n            return\n        dialog = DecayCalculatorDialog(self.nuclides, self.iso_input.text().strip(), self)\n        dialog.exec_()\n\n    def on_update_data(self) -> None:
        self._start_data_load(force_refresh=True)

    def on_open_nuclide_chart(self) -> None:
        if not self.nuclides:
            QMessageBox.information(self, "Nuclide Data", "Load nuclide data before opening the chart.")
            return
        dialog = NuclideChartDialog(self.nuclides, self)
        dialog.build_requested.connect(self._build_from_chart)
        dialog.exec_()

    def _build_from_chart(self, name: str) -> None:
        self.iso_input.setText(name)
        self.on_build()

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

    def on_export_gif(self) -> None:
        if self.graph_view.current_tree is None:
            QMessageBox.information(self, "Nothing to Export", "Build or load a tree first.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Decay Animation", "decay_animation.gif", "Animated GIF (*.gif)"
        )
        if not path:
            return
        if not path.lower().endswith(".gif"):
            path += ".gif"
        self.gif_button.setEnabled(False)
        self.status_label.setText("Rendering animated GIF…")
        try:
            frame_count = self.graph_view.export_gif(path)
            self.status_label.setText(f"GIF saved: {path} ({frame_count} frames)")
            QMessageBox.information(
                self, "GIF Export Complete", f"Saved {frame_count} frames to:\n{path}"
            )
        except Exception as exc:
            self.status_label.setText("GIF export did not complete.")
            QMessageBox.warning(self, "GIF Export Failed", str(exc))
        finally:
            self.gif_button.setEnabled(True)

    def on_clear(self) -> None:
        self.graph_view.clear_graph()
        self.instruction.show()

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
            if not isinstance(tree, dict) or not (\n                (tree.get("format") == "nucleaview-graph-v2" and isinstance(tree.get("nodes"), list) and isinstance(tree.get("edges"), list) and tree.get("root"))\n                or (isinstance(tree.get("children"), list) and tree.get("name"))\n            ):
                raise ValueError("The selected file is not a valid Nucleaview tree.")
            self.graph_view.draw_tree(tree)
            self.instruction.hide()
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            QMessageBox.critical(self, "Load Error", str(exc))
