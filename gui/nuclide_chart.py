"""Interactive chart of nuclide ground states using IAEA LiveChart data."""
from __future__ import annotations

import re

from PyQt5.QtCore import QPoint, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PyQt5.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QGraphicsItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

CELL_SIZE = 18.0

DECAY_COLORS = {
    "Stable": QColor("#e8edf2"),
    "Alpha": QColor("#c68bd4"),
    "Beta-": QColor("#66b5db"),
    "Beta+/EC": QColor("#e2c85a"),
    "Fission": QColor("#73b88a"),
    "Other": QColor("#e79a58"),
    "Unknown": QColor("#7d8995"),
}

FILTER_TO_CATEGORY = {
    "All nuclides": None,
    "Stable": "Stable",
    "Alpha decay": "Alpha",
    "Beta− decay": "Beta-",
    "Beta+/EC": "Beta+/EC",
    "Spontaneous fission": "Fission",
    "Other / unknown": "Other / Unknown",
}


def _normalise_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).casefold())


def decay_category(nuclide) -> str:
    """Return a display category for the first reported ground-state decay mode."""
    if bool(getattr(nuclide, "stable", False)):
        return "Stable"
    if str(getattr(nuclide, "half_life", "")).strip().casefold() == "stable":
        return "Stable"

    modes = []
    for branch in getattr(nuclide, "branches", []) or []:
        if isinstance(branch, dict):
            mode = str(branch.get("mode", "")).strip().upper()
            if mode:
                modes.append(mode)
    if not modes:
        for decay in getattr(nuclide, "decays", []) or []:
            if isinstance(decay, (tuple, list)) and decay:
                mode = str(decay[0]).strip().upper()
                if mode:
                    modes.append(mode)

    if not modes:
        return "Unknown"
    mode = modes[0].replace("−", "-")
    if mode in {"A", "ALPHA"}:
        return "Alpha"
    if mode in {"B-", "BETA-", "BETA_MINUS"}:
        return "Beta-"
    if mode in {"B+", "BETA+", "BETA_PLUS", "EC", "E.C."}:
        return "Beta+/EC"
    if mode in {"SF", "SPONTANEOUS FISSION"}:
        return "Fission"
    return "Other"


def _nuclide_tooltip(nuclide) -> str:
    lines = [
        str(getattr(nuclide, "name", "Unknown")),
        f"Protons Z: {getattr(nuclide, 'Z', '?')}",
        f"Neutrons N: {getattr(nuclide, 'N', '?')}",
        f"Mass number A: {getattr(nuclide, 'A', '?')}",
    ]
    if bool(getattr(nuclide, "stable", False)):
        lines.append("Status: stable")
    else:
        half_life = str(getattr(nuclide, "half_life", "") or "not reported")
        unit = str(getattr(nuclide, "half_life_unit", "") or "")
        lines.append(f"Half-life: {half_life} {unit}".strip())
    branches = getattr(nuclide, "branches", []) or []
    if branches:
        lines.append("Reported decay branches:")
        for branch in branches:
            mode = str(branch.get("mode", "unknown"))
            daughter = str(branch.get("daughter", "unknown"))
            pct = str(branch.get("branching_pct", "")).strip()
            suffix = f" ({pct}%)" if pct else ""
            lines.append(f"  {mode} → {daughter}{suffix}")
    else:
        lines.append("No supported daughter branches are listed in the current ground-state table.")
    lines.append("Source: IAEA LiveChart of Nuclides (ground_states)")
    return "\n".join(lines)


class _NuclideCell(QGraphicsRectItem):
    def __init__(self, x: float, y: float, nuclide, parent_dialog):
        super().__init__(QRectF(x, y, CELL_SIZE - 1.0, CELL_SIZE - 1.0))
        self.nuclide = nuclide
        self.parent_dialog = parent_dialog
        self.category = decay_category(nuclide)
        self.setBrush(QBrush(DECAY_COLORS[self.category]))
        self.setPen(QPen(QColor("#293542"), 0.55))
        self.setToolTip(_nuclide_tooltip(nuclide))

        # The mass number appears only when the user zooms in enough to read it.
        self.mass_label = QGraphicsSimpleTextItem(str(getattr(nuclide, "A", "")), self)
        self.mass_label.setBrush(QBrush(QColor("#18212b")))
        font = QFont("Arial")
        font.setPointSizeF(6.0)
        self.mass_label.setFont(font)
        label_rect = self.mass_label.boundingRect()
        self.mass_label.setPos(
            (CELL_SIZE - 1.0 - label_rect.width()) / 2,
            (CELL_SIZE - 1.0 - label_rect.height()) / 2,
        )
        self.mass_label.setVisible(False)


class _NuclideChartView(QGraphicsView):
    def __init__(self, dialog):
        super().__init__(dialog.scene, dialog)
        self.dialog = dialog
        self._panning = False
        self._press_active = False
        self._press_start = QPoint()
        self._pressed_cell = None
        self._last_pos = QPoint()
        self.setRenderHint(QPainter.Antialiasing, True)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.BoundingRectViewportUpdate)
        self.setBackgroundBrush(QBrush(QColor("#f5f7fa")))
        self.viewport().setCursor(Qt.OpenHandCursor)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if not delta:
            event.ignore()
            return
        scale = self.transform().m11()
        # Use a fine 5% step, matching the main graph's gentle zoom.
        factor = 1.05 if delta > 0 else 1 / 1.05
        if scale * factor > 8.0:
            factor = 8.0 / max(scale, 0.001)
        elif scale * factor < 0.06:
            factor = 0.06 / max(scale, 0.001)
        self.scale(factor, factor)
        self.dialog.refresh_mass_labels()
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            item = self.itemAt(event.pos())
            while item is not None and not isinstance(item, _NuclideCell):
                item = item.parentItem()
            self._pressed_cell = item if isinstance(item, _NuclideCell) else None
            self._press_active = True
            self._panning = False
            self._press_start = event.pos()
            self._last_pos = event.pos()
            self.viewport().setCursor(
                Qt.OpenHandCursor if self._pressed_cell is not None else Qt.ClosedHandCursor
            )
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._press_active:
            if (
                not self._panning
                and (event.pos() - self._press_start).manhattanLength()
                >= QApplication.startDragDistance()
            ):
                self._panning = True
                self.viewport().setCursor(Qt.ClosedHandCursor)
            if self._panning:
                delta = event.pos() - self._last_pos
                self.horizontalScrollBar().setValue(
                    self.horizontalScrollBar().value() - delta.x()
                )
                self.verticalScrollBar().setValue(
                    self.verticalScrollBar().value() - delta.y()
                )
            self._last_pos = event.pos()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._press_active:
            if not self._panning and self._pressed_cell is not None:
                self.dialog.select_nuclide(self._pressed_cell.nuclide)
            self._press_active = False
            self._panning = False
            self._pressed_cell = None
            self.viewport().setCursor(Qt.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class NuclideChartDialog(QDialog):
    """Pan/zoom chart with search, decay-mode coloring, details and tree hand-off."""

    build_requested = pyqtSignal(str)

    def __init__(self, nuclides: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Nucleaview — Nuclide Chart")
        self.resize(1280, 850)
        self.nuclides = nuclides
        self.max_z = max((int(getattr(item, "Z", 0)) for item in nuclides.values()), default=1)
        self.max_n = max((int(getattr(item, "N", 0)) for item in nuclides.values()), default=1)
        self.cells = {}
        self.selected_cell = None

        root = QVBoxLayout(self)
        heading = QLabel(
            "Nuclide chart — IAEA LiveChart ground states. Horizontal axis: neutron number N; "
            "vertical axis: proton number Z. Scroll to zoom; drag empty space to pan."
        )
        heading.setWordWrap(True)
        root.addWidget(heading)

        controls = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Find a nuclide, e.g. U-238")
        self.search_button = QPushButton("Find")
        self.filter_combo = QComboBox()
        self.filter_combo.addItems(list(FILTER_TO_CATEGORY))
        controls.addWidget(self.search_input, stretch=1)
        controls.addWidget(self.search_button)
        controls.addWidget(QLabel("Show:"))
        controls.addWidget(self.filter_combo)
        root.addLayout(controls)

        legend = QHBoxLayout()
        for label, category in [
            ("Stable", "Stable"),
            ("Alpha", "Alpha"),
            ("Beta−", "Beta-"),
            ("Beta+/EC", "Beta+/EC"),
            ("Fission", "Fission"),
            ("Other", "Other"),
            ("Unknown", "Unknown"),
        ]:
            swatch = QLabel(label)
            color = DECAY_COLORS[category].name()
            swatch.setStyleSheet(
                f"background-color: {color}; color: #17212b; "
                "padding: 3px 7px; border: 1px solid #8793a0; border-radius: 3px;"
            )
            legend.addWidget(swatch)
        legend.addStretch(1)
        root.addLayout(legend)

        self.scene = QGraphicsScene(self)
        self.view = _NuclideChartView(self)
        root.addWidget(self.view, stretch=1)

        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(116)
        self.details.setPlaceholderText("Click a square to inspect a nuclide.")
        root.addWidget(self.details)

        bottom = QHBoxLayout()
        self.count_label = QLabel(
            f"{len(nuclides):,} ground-state nuclides loaded. Data: IAEA LiveChart of Nuclides."
        )
        bottom.addWidget(self.count_label, stretch=1)
        self.build_button = QPushButton("Build decay tree")
        self.build_button.setEnabled(False)
        self.close_button = QPushButton("Close")
        bottom.addWidget(self.build_button)
        bottom.addWidget(self.close_button)
        root.addLayout(bottom)

        self._draw_chart()
        self.search_button.clicked.connect(self.find_nuclide)
        self.search_input.returnPressed.connect(self.find_nuclide)
        self.filter_combo.currentTextChanged.connect(self.apply_filter)
        self.build_button.clicked.connect(self._request_build)
        self.close_button.clicked.connect(self.reject)
        QTimer.singleShot(0, self._fit_initial)

    def _draw_chart(self):
        max_y = (self.max_z + 1) * CELL_SIZE
        for nuclide in self.nuclides.values():
            z = int(getattr(nuclide, "Z", 0))
            n = int(getattr(nuclide, "N", 0))
            x = n * CELL_SIZE
            y = (self.max_z - z) * CELL_SIZE
            cell = _NuclideCell(x, y, nuclide, self)
            self.scene.addItem(cell)
            self.cells[_normalise_name(getattr(nuclide, "name", ""))] = cell

        # Axis values ignore chart scaling so they remain legible when the
        # entire nuclide map is first fitted into the window.
        axis_font = QFont("Arial")
        axis_font.setPointSizeF(11.0)
        axis_font.setBold(True)
        axis_color = QBrush(QColor("#263746"))
        for z in range(10, self.max_z + 1, 10):
            item = QGraphicsSimpleTextItem(f"Z={z}")
            item.setBrush(axis_color)
            item.setFont(axis_font)
            item.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
            item.setPos(-62, (self.max_z - z) * CELL_SIZE + 2)
            self.scene.addItem(item)
        for n in range(0, self.max_n + 1, 10):
            item = QGraphicsSimpleTextItem(f"N={n}")
            item.setBrush(axis_color)
            item.setFont(axis_font)
            item.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
            item.setPos(n * CELL_SIZE - 10, max_y + 3)
            self.scene.addItem(item)

        self.scene.setSceneRect(
            QRectF(-76, -18, (self.max_n + 1) * CELL_SIZE + 104, max_y + 62)
        )
        self.apply_filter(self.filter_combo.currentText())

    def _fit_initial(self):
        self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)
        self.refresh_mass_labels()

    def refresh_mass_labels(self):
        show_labels = self.view.transform().m11() >= 0.85
        for cell in self.cells.values():
            cell.mass_label.setVisible(show_labels and cell.isVisible())

    def select_nuclide(self, nuclide):
        key = _normalise_name(getattr(nuclide, "name", ""))
        cell = self.cells.get(key)
        if cell is None:
            return
        if self.selected_cell is not None:
            self.selected_cell.setPen(QPen(QColor("#293542"), 0.55))
        self.selected_cell = cell
        cell.setPen(QPen(QColor("#ffffff"), 2.0))
        self.details.setPlainText(_nuclide_tooltip(nuclide))
        self.build_button.setEnabled(True)

    def apply_filter(self, selected_text: str):
        desired = FILTER_TO_CATEGORY.get(selected_text)
        for cell in self.cells.values():
            category = cell.category
            if desired is None:
                visible = True
            elif desired == "Other / Unknown":
                visible = category in {"Other", "Unknown"}
            else:
                visible = category == desired
            cell.setVisible(visible)
            cell.mass_label.setVisible(
                visible and self.view.transform().m11() >= 0.85
            )
        if self.selected_cell is not None and not self.selected_cell.isVisible():
            self.selected_cell.setPen(QPen(QColor("#293542"), 0.55))
            self.selected_cell = None
            self.details.clear()
            self.build_button.setEnabled(False)

    def find_nuclide(self):
        query = _normalise_name(self.search_input.text())
        cell = self.cells.get(query)
        if cell is None:
            self.count_label.setText("Nuclide not found in the loaded ground-state table.")
            return
        self.filter_combo.setCurrentText("All nuclides")
        self.select_nuclide(cell.nuclide)
        self.view.resetTransform()
        self.view.scale(2.2, 2.2)
        self.view.centerOn(cell)
        self.refresh_mass_labels()
        self.count_label.setText(f"Selected {cell.nuclide.name}.")

    def _request_build(self):
        if self.selected_cell is None:
            return
        name = str(getattr(self.selected_cell.nuclide, "name", ""))
        if name:
            self.build_requested.emit(name)
            self.accept()
