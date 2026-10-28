"""Interactive tree renderer for decay pathways."""
from __future__ import annotations

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QBrush, QFont, QPen
from PyQt5.QtWidgets import (
    QGraphicsEllipseItem, QGraphicsLineItem, QGraphicsScene,
    QGraphicsTextItem, QGraphicsView,
)


class _NuclideNodeItem(QGraphicsEllipseItem):
    def __init__(self, x: float, y: float, radius: float, node: dict, signal_owner):
        super().__init__(-radius, -radius, radius * 2, radius * 2)
        self.node = node
        self.signal_owner = signal_owner
        self.setBrush(QBrush(Qt.darkGreen if node.get("status") == "stable" else Qt.darkCyan))
        self.setPen(QPen(Qt.black, 1.4))
        self.setPos(x, y)
        self.setToolTip(f"{node.get('name', '')}\nStatus: {node.get('status', 'unknown')}")
        self.setZValue(2)

    def mousePressEvent(self, event):
        self.signal_owner.node_selected.emit(self.node)
        super().mousePressEvent(event)


class GraphView(QGraphicsView):
    node_selected = pyqtSignal(dict)

    def __init__(self):
        super().__init__()
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.nodes = {}
        self.current_tree = None
        self.edge_length = 140
        self.node_radius = 31
        self.vertical_spacing = 95
        self.setRenderHint(self.renderHints())
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)

    def clear_graph(self):
        self.scene.clear()
        self.nodes.clear()
        self.current_tree = None

    def draw_tree(self, tree):
        self.clear_graph()
        self.current_tree = tree
        counter = [0]
        self._ensure_ids(tree, counter)
        positions = {}
        leaf_index = [0]
        self._compute_positions(tree, 0, positions, leaf_index)
        self.scene.setSceneRect(-100, -100, 1000, 1000)

        # Draw edges first so that all lines are behind nodes.
        self._add_edges(tree, positions)
        self._add_nodes(tree, positions)
        bounds = self.scene.itemsBoundingRect().adjusted(-80, -80, 80, 80)
        self.scene.setSceneRect(bounds)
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
        label.setTextWidth(self.node_radius * 2.3)
        label.setPos(x - self.node_radius * 1.1, y - 10)
        label.setZValue(3)
        label.setAcceptedMouseButtons(Qt.NoButton)
        self.scene.addItem(label)

        for child in node.get("children", []):
            self._add_nodes(child, positions)

    def _add_edges(self, node, positions):
        parent_id = node["_id"]
        x1, y1 = positions[parent_id]
        for child in node.get("children", []):
            child_id = child["_id"]
            x2, y2 = positions[child_id]
            line = QGraphicsLineItem(x1, y1, x2, y2)
            line.setPen(QPen(Qt.gray, 2))
            line.setZValue(0)
            self.scene.addItem(line)

            mode = child.get("mode", "")
            pct = child.get("branching_pct", "")
            label_text = f"{mode} {pct + '%' if pct else ''}".strip()
            if label_text:
                label = QGraphicsTextItem(label_text)
                label.setFont(QFont("Arial", 8))
                label.setDefaultTextColor(Qt.darkRed)
                label.setPos((x1 + x2) / 2, (y1 + y2) / 2)
                label.setZValue(1)
                label.setAcceptedMouseButtons(Qt.NoButton)
                self.scene.addItem(label)
            self._add_edges(child, positions)
