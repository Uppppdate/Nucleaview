"""Interactive decay graph with animation, GIF export, zoom/pan and hover details."""
from __future__ import annotations

import math
from pathlib import Path

import imageio.v2 as imageio
import numpy as np
from PyQt5.QtCore import QElapsedTimer, QPoint, QPointF, QRectF, QTimer, Qt, pyqtSignal
from PyQt5.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QTextOption,
)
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
    QProgressDialog,
    QPushButton,
    QVBoxLayout,
)


class _DecayEdgeItem(QGraphicsLineItem):
    """Decay link with a generous hover target and a hidden-on-idle label."""

    def __init__(self, x1: float, y1: float, x2: float, y2: float, hit_width: float = 14.0):
        super().__init__(x1, y1, x2, y2)
        self._hit_width = max(10.0, float(hit_width))
        self._hover_label = None
        self.setAcceptHoverEvents(True)
        self.setZValue(0)

    def set_hover_label(self, label) -> None:
        self._hover_label = label
        if label is not None:
            label.setVisible(False)

    def boundingRect(self):
        margin = self._hit_width / 2.0
        return super().boundingRect().adjusted(-margin, -margin, margin, margin)

    def shape(self):
        path = QPainterPath()
        line = self.line()
        path.moveTo(line.p1())
        path.lineTo(line.p2())
        stroker = QPainterPathStroker()
        stroker.setWidth(self._hit_width)
        return stroker.createStroke(path)

    def hoverEnterEvent(self, event):
        if self._hover_label is not None:
            self._hover_label.setVisible(True)
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event):
        if self._hover_label is not None:
            self._hover_label.setVisible(False)
        super().hoverLeaveEvent(event)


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
        self.copy_button.setStyleSheet(
            "QPushButton { color: #ffffff; background-color: #344454; "
            "border: 1px solid #8fa3b8; border-radius: 4px; padding: 4px 10px; }"
            "QPushButton:hover { background-color: #42566a; }"
            "QPushButton:pressed { background-color: #273644; }"
        )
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
        self.setAcceptHoverEvents(True)
        self.setZValue(2)

    def hoverEnterEvent(self, event):
        self.signal_owner.node_hovered.emit(self.node, event.scenePos())
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event):
        self.signal_owner.node_hovered.emit(None, None)
        super().hoverLeaveEvent(event)


class GraphView(QGraphicsView):
    """Canvas with gently stepped zoom, animated graph drawing and GIF export."""

    node_hovered = pyqtSignal(object, object)
    ANIMATION_TICK_MS = 16
    # Render above typical display resolution to keep circles round and text crisp.
    GIF_WIDTH = 1920
    GIF_HEIGHT = 1280
    GIF_MAX_FRAMES = 240
    GIF_HOLD_MS = 600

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
        self.animation_speed_ms = 300

        self._node_visuals = []
        self._edge_visuals = []
        self._max_depth = 0
        self._animation_total_ms = 0
        self._animation_clock = QElapsedTimer()
        self._animation_timer = QTimer(self)
        self._animation_timer.setInterval(self.ANIMATION_TICK_MS)
        self._animation_timer.timeout.connect(self._advance_animation)
        self._animation_active = False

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
            self.draw_tree(self.current_tree, animate=False)

    def set_animation_speed(self, milliseconds_per_generation: int) -> None:
        new_speed = max(100, min(1500, int(milliseconds_per_generation)))
        if new_speed == self.animation_speed_ms:
            return
        was_active = self._animation_active
        self.animation_speed_ms = new_speed
        if self.current_tree is not None:
            self._animation_total_ms = max(1, (self._max_depth + 1) * new_speed)
            if was_active:
                self.start_animation()
            else:
                self._set_animation_progress(self._animation_total_ms)

    def clear_graph(self):
        self._animation_timer.stop()
        self._animation_active = False
        self._hide_timer.stop()
        self._popup.hide()
        self.scene.clear()
        self.nodes.clear()
        self._node_visuals.clear()
        self._edge_visuals.clear()
        self.current_tree = None
        self._max_depth = 0
        self._animation_total_ms = 0

    def _draw_deduplicated_graph(self, graph, *, animate: bool = True):
        """Render one visual node per nuclide, even when several paths rejoin."""
        self._animation_timer.stop()
        self._animation_active = False
        self._hide_timer.stop()
        self._popup.hide()
        self.scene.clear()
        self.nodes.clear()
        self._node_visuals.clear()
        self._edge_visuals.clear()
        self.current_tree = graph

        node_map = {node["id"]: node for node in graph.get("nodes", [])}
        edges = graph.get("edges", [])
        root_id = graph.get("root")
        if root_id not in node_map:
            raise ValueError("The decay graph has no valid root node.")

        # Longest-path layering gives every shared daughter one column after
        # all of its parents. The evaluated decay network should be acyclic.
        depths = {node_id: (-10**9) for node_id in node_map}
        depths[root_id] = 0
        for _ in range(max(1, len(node_map))):
            changed = False
            for edge in edges:
                source, target = edge["source"], edge["target"]
                if source in depths and target in depths and depths[source] >= 0:
                    candidate = depths[source] + 1
                    if candidate > depths[target]:
                        depths[target] = candidate
                        changed = True
            if not changed:
                break
        for node_id in depths:
            if depths[node_id] < 0:
                depths[node_id] = 0
            node_map[node_id]["_id"] = node_id
            node_map[node_id]["depth"] = depths[node_id]

        layers = {}
        for node_id, depth in depths.items():
            layers.setdefault(depth, []).append(node_id)
        positions = {}
        for depth, ids in layers.items():
            for row, node_id in enumerate(ids):
                positions[node_id] = (depth * self.edge_length, row * self.vertical_spacing)

        # Draw edges first so the unique nuclide nodes remain in front.
        for edge in edges:
            source, target = edge["source"], edge["target"]
            if source not in positions or target not in positions:
                continue
            x1, y1 = positions[source]
            x2, y2 = positions[target]
            dx, dy = x2 - x1, y2 - y1
            distance = math.hypot(dx, dy)
            if distance <= 0:
                continue
            ux, uy = dx / distance, dy / distance
            margin = min(self.node_radius, distance * 0.35)
            start = QPointF(x1 + ux * margin, y1 + uy * margin)
            end = QPointF(x2 - ux * margin, y2 - uy * margin)
            line = _DecayEdgeItem(start.x(), start.y(), end.x(), end.y())
            line.setPen(QPen(Qt.gray, self.edge_width, Qt.SolidLine, Qt.RoundCap))
            self.scene.addItem(line)

            mode = edge.get("mode", "")
            pct = edge.get("branching_pct", "")
            label_text = f"{mode} {str(pct) + '%' if pct else ''}".strip()
            label = None
            if label_text:
                label = QGraphicsTextItem(label_text)
                font = QFont("Arial")
                font.setPointSizeF(max(10.0, min(14.0, 10.0 + self.edge_width * 0.5)))
                label.setFont(font)
                label.setDefaultTextColor(Qt.darkRed)
                rect = label.boundingRect()
                midpoint = QPointF((start.x() + end.x()) / 2, (start.y() + end.y()) / 2)
                angle = math.degrees(math.atan2(dy, dx))
                if angle > 90:
                    angle -= 180
                elif angle < -90:
                    angle += 180
                label.setTransformOriginPoint(rect.center())
                label.setRotation(angle)
                clearance = self.edge_width * 0.75 + font.pointSizeF() * 0.65
                radians = math.radians(angle)
                label.setPos(
                    midpoint.x() - rect.center().x() + math.sin(radians) * clearance,
                    midpoint.y() - rect.center().y() - math.cos(radians) * clearance,
                )
                label.setZValue(1)
                label.setAcceptedMouseButtons(Qt.NoButton)
                label.setAcceptHoverEvents(False)
                self.scene.addItem(label)
            line.set_hover_label(label)
            self._edge_visuals.append({
                "line": line, "start": start, "end": end,
                "depth": depths[target], "label": label,
            })

        for node_id, node in node_map.items():
            x, y = positions[node_id]
            item = _NuclideNodeItem(x, y, self.node_radius, node, self)
            self.scene.addItem(item)
            self.nodes[node_id] = item
            label = QGraphicsTextItem(node.get("name", "Unknown"))
            font = QFont("Arial")
            font.setPointSizeF(max(10.0, min(13.5, 10.0 + (self.node_diameter - 36) * 0.0875)))
            label.setFont(font)
            label.setDefaultTextColor(Qt.white)
            label.setTextWidth(max(26, self.node_diameter - 6))
            option = QTextOption()
            option.setAlignment(Qt.AlignCenter)
            label.document().setDefaultTextOption(option)
            rect = label.boundingRect()
            label.setPos(x - label.textWidth() / 2, y - rect.height() / 2)
            label.setZValue(3)
            label.setAcceptedMouseButtons(Qt.NoButton)
            label.setAcceptHoverEvents(False)
            self.scene.addItem(label)
            self._node_visuals.append({"item": item, "label": label, "depth": depths[node_id]})

        self._max_depth = max(depths.values(), default=0)
        bounds = self.scene.itemsBoundingRect().adjusted(-70, -70, 70, 70)
        if bounds.isNull() or not bounds.isValid():
            bounds = self.scene.sceneRect()
        pan_margin = max(1000, self.edge_length * 8)
        self.scene.setSceneRect(bounds.adjusted(-pan_margin, -pan_margin, pan_margin, pan_margin))
        self.fitInView(bounds, Qt.KeepAspectRatio)
        self._animation_total_ms = max(1, (self._max_depth + 1) * self.animation_speed_ms)
        if animate:
            self.start_animation()
        else:
            self._set_animation_progress(self._animation_total_ms)

    def draw_tree(self, tree, *, animate: bool = True):
        if isinstance(tree, dict) and tree.get("format") == "nucleaview-graph-v2":
            self._draw_deduplicated_graph(tree, animate=animate)
            return

        self._animation_timer.stop()
        self._animation_active = False
        self._hide_timer.stop()
        self._popup.hide()
        self.scene.clear()
        self.nodes.clear()
        self._node_visuals.clear()
        self._edge_visuals.clear()
        self.current_tree = tree

        counter = [0]
        self._ensure_ids(tree, counter)
        positions = {}
        leaf_index = [0]
        self._compute_positions(tree, 0, positions, leaf_index)
        self._max_depth = self._tree_depth(tree)

        # Edges are created first so circles and their labels stay in front.
        self._add_edges(tree, positions, depth=0)
        self._add_nodes(tree, positions, depth=0)

        bounds = self.scene.itemsBoundingRect().adjusted(-70, -70, 70, 70)
        if bounds.isNull() or not bounds.isValid():
            bounds = self.scene.sceneRect()
        pan_margin = max(1000, self.edge_length * 8)
        self.scene.setSceneRect(
            bounds.adjusted(-pan_margin, -pan_margin, pan_margin, pan_margin)
        )
        self.fitInView(bounds, Qt.KeepAspectRatio)

        self._animation_total_ms = max(1, (self._max_depth + 1) * self.animation_speed_ms)
        if animate:
            self.start_animation()
        else:
            self._set_animation_progress(self._animation_total_ms)

    def start_animation(self) -> None:
        if self.current_tree is None:
            return
        self._animation_timer.stop()
        self._animation_active = True
        self._set_animation_progress(0)
        self._animation_clock.start()
        self._animation_timer.start()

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

    def _tree_depth(self, node, depth=0):
        children = node.get("children", [])
        if not children:
            return depth
        return max(self._tree_depth(child, depth + 1) for child in children)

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

    def _add_nodes(self, node, positions, depth):
        node_id = node["_id"]
        x, y = positions[node_id]
        item = _NuclideNodeItem(x, y, self.node_radius, node, self)
        self.scene.addItem(item)
        self.nodes[node_id] = item

        label = QGraphicsTextItem(node.get("name", "Unknown"))
        # Keep the nuclide name readable while scaling it with the node diameter.
        node_font_size = max(10.0, min(13.5, 10.0 + (self.node_diameter - 36) * 0.0875))
        node_font = QFont("Arial")
        node_font.setPointSizeF(node_font_size)
        label.setFont(node_font)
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

        self._node_visuals.append({
            "item": item,
            "label": label,
            "depth": depth,
        })
        for child in node.get("children", []):
            self._add_nodes(child, positions, depth + 1)

    def _add_edges(self, node, positions, depth):
        parent_id = node["_id"]
        x1, y1 = positions[parent_id]
        for child in node.get("children", []):
            child_id = child["_id"]
            x2, y2 = positions[child_id]
            dx, dy = x2 - x1, y2 - y1
            distance = math.hypot(dx, dy)
            if distance > 0:
                ux, uy = dx / distance, dy / distance
                margin = min(self.node_radius, distance * 0.35)
                start = QPointF(x1 + ux * margin, y1 + uy * margin)
                end = QPointF(x2 - ux * margin, y2 - uy * margin)

                line = _DecayEdgeItem(start.x(), start.y(), start.x(), start.y())
                line.setPen(QPen(Qt.gray, self.edge_width, Qt.SolidLine, Qt.RoundCap))
                self.scene.addItem(line)

                mode = child.get("mode", "")
                pct = child.get("branching_pct", "")
                label_text = f"{mode} {str(pct) + '%' if pct else ''}".strip()
                edge_label = None
                if label_text:
                    edge_label = QGraphicsTextItem(label_text)
                    # Thicker decay links get a larger label and more clearance from the line.
                    edge_font_size = max(10.0, min(14.0, 10.0 + self.edge_width * 0.5))
                    edge_font = QFont("Arial")
                    edge_font.setPointSizeF(edge_font_size)
                    edge_label.setFont(edge_font)
                    edge_label.setDefaultTextColor(Qt.darkRed)
                    rect = edge_label.boundingRect()
                    midpoint = QPointF((start.x() + end.x()) / 2, (start.y() + end.y()) / 2)
                    edge_label.setTransformOriginPoint(rect.center())
                    angle = math.degrees(math.atan2(end.y() - start.y(), end.x() - start.x()))
                    if angle > 90:
                        angle -= 180
                    elif angle < -90:
                        angle += 180
                    edge_label.setRotation(angle)
                    # Offset along the text's upper normal so the label follows the line
                    # direction without sitting directly on top of the stroke.
                    clearance = self.edge_width * 0.75 + edge_font_size * 0.65
                    angle_radians = math.radians(angle)
                    offset_x = math.sin(angle_radians) * clearance
                    offset_y = -math.cos(angle_radians) * clearance
                    edge_label.setPos(
                        midpoint.x() - rect.center().x() + offset_x,
                        midpoint.y() - rect.center().y() + offset_y,
                    )
                    edge_label.setZValue(1)
                    edge_label.setAcceptedMouseButtons(Qt.NoButton)
                    edge_label.setAcceptHoverEvents(False)
                    self.scene.addItem(edge_label)

                line.set_hover_label(edge_label)
                self._edge_visuals.append({
                    "line": line,
                    "start": start,
                    "end": end,
                    "depth": depth + 1,
                    "label": edge_label,
                })
            self._add_edges(child, positions, depth + 1)

    def _set_animation_progress(self, elapsed_ms: int) -> None:
        speed = max(100, self.animation_speed_ms)
        elapsed_ms = max(0, min(int(elapsed_ms), self._animation_total_ms))
        root_progress = min(1.0, elapsed_ms / speed)
        for visual in self._node_visuals:
            depth = visual["depth"]
            if depth == 0:
                progress = root_progress
            else:
                # Each generation starts after its incoming edge has grown.
                node_start = (depth + 0.65) * speed
                progress = min(1.0, max(0.0, (elapsed_ms - node_start) / (0.35 * speed)))
            visual["item"].setScale(max(0.001, progress))
            visual["item"].setOpacity(progress)
            visual["label"].setOpacity(progress)

        for visual in self._edge_visuals:
            depth = visual["depth"]
            edge_start = depth * speed
            edge_duration = 0.65 * speed
            progress = min(1.0, max(0.0, (elapsed_ms - edge_start) / edge_duration))
            start, end = visual["start"], visual["end"]
            current_x = start.x() + (end.x() - start.x()) * progress
            current_y = start.y() + (end.y() - start.y()) * progress
            visual["line"].setLine(start.x(), start.y(), current_x, current_y)
            if visual["label"] is not None:
                visual["label"].setOpacity(
                    min(1.0, max(0.0, (progress - 0.55) / 0.45))
                )

    def _advance_animation(self):
        if not self._animation_active:
            self._animation_timer.stop()
            return
        elapsed = self._animation_clock.elapsed()
        self._set_animation_progress(elapsed)
        if elapsed >= self._animation_total_ms:
            self._set_animation_progress(self._animation_total_ms)
            self._animation_timer.stop()
            self._animation_active = False

    def export_gif(self, path: str) -> int:
        """Render the current tree's reveal animation to an animated GIF.

        Returns the number of frames written. Raises RuntimeError if cancelled.
        """
        if self.current_tree is None:
            raise ValueError("Build or load a decay tree before exporting a GIF.")

        bounds = self.scene.itemsBoundingRect().adjusted(-70, -70, 70, 70)
        if bounds.isNull() or not bounds.isValid():
            raise ValueError("The current graph has no renderable content.")

        total_ms = max(1, self._animation_total_ms)
        interval_ms = max(80, math.ceil(total_ms / self.GIF_MAX_FRAMES / 10) * 10)
        times = list(range(0, total_ms + 1, interval_ms))
        if not times or times[-1] != total_ms:
            times.append(total_ms)
        hold_frames = max(1, math.ceil(self.GIF_HOLD_MS / interval_ms))
        frame_count = len(times) + hold_frames

        self._hide_timer.stop()
        self._popup.hide()
        progress = QProgressDialog("Rendering animation frames…", "Cancel", 0, frame_count, self)
        progress.setWindowTitle("Export animated GIF")
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.show()
        QApplication.processEvents()

        writer = None
        frames_written = 0
        try:
            writer = imageio.get_writer(
                path,
                mode="I",
                duration=interval_ms / 1000.0,
                loop=0,
                palettesize=256,
                quantizer="nq",
                subrectangles=True,
            )
            for index, timestamp in enumerate(times):
                if progress.wasCanceled():
                    raise RuntimeError("GIF export was cancelled.")
                QApplication.processEvents()
                if progress.wasCanceled():
                    raise RuntimeError("GIF export was cancelled.")
                self._set_animation_progress(timestamp)
                frame = self._render_frame(bounds)
                writer.append_data(frame)
                frames_written += 1
                progress.setValue(index + 1)
                QApplication.processEvents()

            # Hold on the fully built graph briefly at the end of the GIF.
            self._set_animation_progress(total_ms)
            final_frame = self._render_frame(bounds)
            for hold_index in range(hold_frames):
                if progress.wasCanceled():
                    raise RuntimeError("GIF export was cancelled.")
                writer.append_data(final_frame)
                frames_written += 1
                progress.setValue(len(times) + hold_index + 1)
                QApplication.processEvents()
        except Exception:
            if writer is not None:
                writer.close()
                writer = None
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                pass
            raise
        finally:
            if writer is not None:
                writer.close()
            progress.close()

        # Return the live canvas to the current animation position (or final state).
        if self._animation_active and self._animation_clock.isValid():
            self._set_animation_progress(self._animation_clock.elapsed())
        else:
            self._set_animation_progress(self._animation_total_ms)
        return frames_written

    def _render_frame(self, source_bounds):
        width, height = self.GIF_WIDTH, self.GIF_HEIGHT
        image = QImage(width, height, QImage.Format_RGBA8888)
        image.fill(QColor("#f4f6f8"))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        target = QRectF(image.rect())
        self.scene.render(painter, target, source_bounds, Qt.KeepAspectRatio)
        painter.end()

        bits = image.bits()
        bits.setsize(image.byteCount())
        return np.frombuffer(bits, dtype=np.uint8).reshape((height, width, 4)).copy()

    def _on_node_hovered(self, node, scene_position) -> None:
        if node is None or scene_position is None:
            self._schedule_popup_hide()
            return
        if self._animation_active:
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
        # A 5% step is much less abrupt than the previous 15% step.
        factor = 1.05 if delta > 0 else 1 / 1.05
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
            self._hide_timer.stop()
            self._popup.hide()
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
