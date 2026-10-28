"""Interactive decay graph with zooming, panning and a copyable hover card."""
from __future__ import annotations

import math

from PyQt5.QtCore import QPoint, QPointF, QTimer, Qt, pyqtSignal
from PyQt5.QtGui import QBrush, QCursor, QFont, QPainter, QPen, QTextOption
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)


class _NuclideInfoPopup(QFrame):
    """A small interactive card shown while the pointer is over a nuclide."""

    def __init__(self, graph_view: "GraphView"):
        super().__init__(graph_view.viewport())
        self.graph_view = graph_view
        self.setObjectName("nuclideInfoPopup")
        self.setFrameShape(QFrame.StyledPanel)
        self.setStyleSheet(
            "#nuclideInfoPopup { background: #202a35; border: 1px solid #8293a6; "
            "border-radius: 7px; color: #f4f6f8; }"
            "QLabel { color: #f4f6f8; font-weight: bold; }"
            "QPlainTextEdit { background: #18212b; color: #f4f6f8; "
            "border: 1px solid #526273; selection-background-color: #426b91; }"
            "QPushButton { padding: 4px 10px; }"
        )
        self.setFixedSize(315, 235)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(9, 8, 9, 8)
        layout.setSpacing(6)
        self.title = QLabel("Nuclide information")
        self.title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.title)

        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.text.setFocusPolicy(Qt.StrongFocus)
        layout.addWidget(self.text, stretch=1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.copy_button = QPushButton("Copy information")
        self.copy_button.clicked.connect(self.copy_information)
        buttons.addWidget(self.copy_button)
        layout.addLayout(buttons)
        self.hide()

    def set_information(self, node: dict) -> None:
        name = str(node.get("name", "Unknown"))
        info = node.get("nuclide_info") or {}
        lines = []
        if info:
            lines.extend([
                f"Atomic number Z: {info.get('Z', 'unknown')}",
                f"Neutron number N: {info.get('N', 'unknown')}",
                f"Mass number A: {info.get('A', 'unknown')}",
                f"Stable: {'Yes' if info.get('stable') else 'No / not marked stable'}",
            ])
            half_life = str(info.get("half_life") or "Not reported")
            half_life_unit = str(info.get("half_life_unit") or "")
            lines.append(f"Half-life: {half_life} {half_life_unit}".rstrip())
            seconds = info.get("half_life_seconds")
            if seconds:
                lines.append(f"Half-life (seconds): {seconds}")
        else:
            lines.append("Detailed nuclide properties are not included in this saved tree.")

        lines.append(f"Tree status: {node.get('status', 'unknown')}")
        mode = node.get("mode")
        if mode:
            lines.append(f"Incoming decay: {mode}")
        branch = node.get("branching_pct")
        if branch:
            lines.append(f"Reported branching: {branch}%")

        self.title.setText(f"Nuclide: {name}")
        self.text.setPlainText("\n".join(lines))
        self.copy_button.setText("Copy information")

    def copy_information(self) -> None:
        QApplication.clipboard().setText(
            f"{self.title.text()}\n{self.text.toPlainText()}".strip()
        )
        self.copy_button.setText("Copied")
        QTimer.singleShot(1200, lambda: self.copy_button.setText("Copy information"))

    def enterEvent(self, event):
        self.graph_view._popup_entered()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.graph_view._schedule_popup_hide()
        super().leaveEvent(event)


class _NuclideNodeItem(QGraphicsEllipseItem):
    def __init__(self, x: float, y: float, radius: float, node: dict, signal_owner):
        super().__init__(-radius, -radius, radius * 2, radius * 2)
        self.node = node
        self.signal_owner = signal_owner
        self.setBrush(QBrush(Qt.darkGreen if node.get("status") == "stable" else Qt.darkCyan))
        self.setPen(QPen(Qt.black, 1.4))
        self.setPos(x, y)
        self.setToolTip(f"{node.get('name', '')}\nStatus: {node.get('status', 'unknown')}")
        self.setAcceptHoverEvents(True)
        self.setZValue(2)

    def hoverEnterEvent(self, event):
        self.signal_owner.node_hovered.emit(self.node, event.scenePos())
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event):
        self.signal_owner.node_hovered.emit(None, None)
        super().hoverLeaveEvent(event)


class GraphView(QGraphicsView):
    """Graphics canvas: mouse wheel zooms; left-drag pans anywhere on the canvas."""

    node_hovered = pyqtSignal(object, object)

    def __init__(self):
        super().__init__()
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.nodes = {}
        self.current_tree = None

        self.edge_length = 140
        self.edge_width = 2.0
        self.node_diameter = 62
        self.node_radius = self.node_diameter / 2
        self.vertical_spacing = 105

        self._panning = False
        self._last_pan_pos = QPoint()
        self.setRenderHint(QPainter.Antialiasing, True)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.viewport().setCursor(Qt.OpenHandCursor)

        self._popup = _NuclideInfoPopup(self)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(450)
        self._hide_timer.timeout.connect(self._hide_popup_if_pointer_is_outside)

        self.node_hovered.connect(self._on_node_hovered)

    def set_graph_settings(
        self,
        *,
        edge_length: int | None = None,
        edge_width: float | None = None,
        node_diameter: int | None = None,
    ) -> None:
        if edge_length is not None:
            self.edge_length = max(90, min(300, int(edge_length)))
        if edge_width is not None:
            self.edge_width = max(0.5, min(8.0, float(edge_width)))
        if node_diameter is not None:
            self.node_diameter = max(36, min(76, int(node_diameter)))
            self.node_radius = self.node_diameter / 2
        self.vertical_spacing = max(95, self.node_diameter + 24)
        if self.current_tree is not None:
            self.draw_tree(self.current_tree)

    def clear_graph(self):
        self._hide_timer.stop()
        self._popup.hide()
        self.scene.clear()
        self.nodes.clear()
        self.current_tree = None

    def draw_tree(self, tree):
        self._hide_timer.stop()
        self._popup.hide()
        self.scene.clear()
        self.nodes.clear()
        self.current_tree = tree
        counter = [0]
        self._ensure_ids(tree, counter)
        positions = {}
        leaf_index = [0]
        self._compute_positions(tree, 0, positions, leaf_index)

        # Edges are drawn first, so the circular nodes always sit on top.
        self._add_edges(tree, positions)
        self._add_nodes(tree, positions)
        bounds = self.scene.itemsBoundingRect().adjusted(-70, -70, 70, 70)
        if bounds.isNull() or not bounds.isValid():
            bounds = self.scene.sceneRect()
        # Keep generous empty space around the graph so the scroll bars have
        # room to move it even when fitInView initially scales it to the viewport.
        pan_margin = max(1000, self.edge_length * 8)
        self.scene.setSceneRect(
            bounds.adjusted(-pan_margin, -pan_margin, pan_margin, pan_margin)
        )
        self.fitInView(bounds, Qt.KeepAspectRatio)

    def fit_graph(self) -> None:
        if self.current_tree is None:
            return
        bounds = self.scene.itemsBoundingRect().adjusted(-70, -70, 70, 70)
        self.fitInView(bounds, Qt.KeepAspectRatio)

    def _ensure_ids(self, node, counter):
        if "_id" not in node:
            counter[0] += 1
            node["_id"] = counter[0]
        for child in node.get("children", []):
            self._ensure_ids(child, counter)

    def _compute_positions(self, node, depth, positions, leaf_index):
        children = node.get("children", [])
        if not children:
            y = leaf_index[0] * self.vertical_spacing
            leaf_index[0] += 1
        else:
            child_centers = [
                self._compute_positions(child, depth + 1, positions, leaf_index)
                for child in children
            ]
            y = sum(child_centers) / len(child_centers)
        positions[node["_id"]] = (depth * self.edge_length, y)
        return y

    def _add_nodes(self, node, positions):
        node_id = node["_id"]
        x, y = positions[node_id]
        item = _NuclideNodeItem(x, y, self.node_radius, node, self)
        self.scene.addItem(item)
        self.nodes[node_id] = item

        label = QGraphicsTextItem(node.get("name", "Unknown"))
        label.setFont(QFont("Arial", 9))
        label.setDefaultTextColor(Qt.white)
        label.setTextWidth(max(26, self.node_diameter - 6))
        option = QTextOption()
        option.setAlignment(Qt.AlignCenter)
        label.document().setDefaultTextOption(option)
        label_rect = label.boundingRect()
        label.setPos(x - label.textWidth() / 2, y - label_rect.height() / 2)
        label.setZValue(3)
        label.setAcceptedMouseButtons(Qt.NoButton)
        label.setAcceptHoverEvents(False)
        self.scene.addItem(label)

        for child in node.get("children", []):
            self._add_nodes(child, positions)

    def _add_edges(self, node, positions):
        parent_id = node["_id"]
        x1, y1 = positions[parent_id]
        for child in node.get("children", []):
            child_id = child["_id"]
            x2, y2 = positions[child_id]
            dx, dy = x2 - x1, y2 - y1
            distance = math.hypot(dx, dy)
            if distance <= 0:
                self._add_edges(child, positions)
                continue
            ux, uy = dx / distance, dy / distance
            # End lines at the node boundaries instead of passing through circles.
            margin = min(self.node_radius, distance * 0.35)
            start = QPointF(x1 + ux * margin, y1 + uy * margin)
            end = QPointF(x2 - ux * margin, y2 - uy * margin)

            line = QGraphicsLineItem(start.x(), start.y(), end.x(), end.y())
            line.setPen(QPen(Qt.gray, self.edge_width, Qt.SolidLine, Qt.RoundCap))
            line.setZValue(0)
            self.scene.addItem(line)

            mode = child.get("mode", "")
            pct = child.get("branching_pct", "")
            label_text = f"{mode} {str(pct) + '%' if pct else ''}".strip()
            if label_text:
                label = QGraphicsTextItem(label_text)
                label.setFont(QFont("Arial", 8))
                label.setDefaultTextColor(Qt.darkRed)
                rect = label.boundingRect()
                midpoint = QPointF((start.x() + end.x()) / 2, (start.y() + end.y()) / 2)
                label.setTransformOriginPoint(rect.center())
                angle = math.degrees(math.atan2(end.y() - start.y(), end.x() - start.x()))
                if angle > 90:
                    angle -= 180
                elif angle < -90:
                    angle += 180
                label.setRotation(angle)
                label.setPos(midpoint.x() - rect.center().x(), midpoint.y() - rect.center().y())
                label.setZValue(1)
                label.setAcceptedMouseButtons(Qt.NoButton)
                label.setAcceptHoverEvents(False)
                self.scene.addItem(label)
            self._add_edges(child, positions)

    def _on_node_hovered(self, node, scene_position) -> None:
        if node is None or scene_position is None:
            self._schedule_popup_hide()
            return
        self._hide_timer.stop()
        self._popup.set_information(node)
        point = self.mapFromScene(scene_position)
        margin = 12
        popup_width = self._popup.width()
        popup_height = self._popup.height()
        x = point.x() + margin
        y = point.y() + margin
        viewport_rect = self.viewport().rect()
        if x + popup_width > viewport_rect.width():
            x = point.x() - popup_width - margin
        if y + popup_height > viewport_rect.height():
            y = viewport_rect.height() - popup_height - 8
        self._popup.move(max(4, x), max(4, y))
        self._popup.show()
        self._popup.raise_()

    def _popup_entered(self) -> None:
        self._hide_timer.stop()

    def _schedule_popup_hide(self) -> None:
        if self._popup.isVisible():
            self._hide_timer.start()

    def _hide_popup_if_pointer_is_outside(self) -> None:
        if not self._popup.isVisible():
            return
        local_pos = self._popup.mapFromGlobal(QCursor.pos())
        if not self._popup.rect().contains(local_pos):
            self._popup.hide()

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if not delta:
            event.ignore()
            return
        current_scale = self.transform().m11()
        factor = 1.15 if delta > 0 else 1 / 1.15
        if factor > 1 and current_scale >= 5.0:
            event.accept()
            return
        if factor < 1 and current_scale <= 0.10:
            event.accept()
            return
        factor = min(factor, 5.0 / max(current_scale, 0.001))
        factor = max(factor, 0.10 / max(current_scale, 0.001))
        self.scale(factor, factor)
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._panning = True
            self._last_pan_pos = event.pos()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._panning:
            delta = event.pos() - self._last_pan_pos
            self._last_pan_pos = event.pos()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._panning:
            self._panning = False
            self.viewport().setCursor(Qt.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)
