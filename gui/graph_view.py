from PyQt5.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsEllipseItem, QGraphicsLineItem, QGraphicsTextItem
from PyQt5.QtGui import QBrush, QPen, QFont
from PyQt5.QtCore import Qt

class GraphView(QGraphicsView):
    def __init__(self):
        super().__init__()
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.nodes = {}
        self.current_tree = None

    def clear_graph(self):
        self.scene.clear()
        self.nodes.clear()
        self.current_tree = None

    def draw_tree(self, tree):
        self.clear_graph()
        self.current_tree = tree
        # Простейшая раскладка: координаты узлов по уровням
        positions = {}
        self._compute_positions(tree, x=0, y=0, positions=positions)
        # Отрисовка узлов
        for name, (x, y) in positions.items():
            self._add_node(name, x*100, y*100)
        # Отрисовка ребер
        self._add_edges(tree, positions)

    def _compute_positions(self, node, x, y, positions):
        # Помещаем узел в позиции
        positions[node["name"]] = (x, y)
        children = node.get("children", [])
        if not children:
            return
        # Сдвигаем каждого потомка вправо (можно улучшить алгоритм)
        dx = 0
        for child in children:
            self._compute_positions(child, x+1, y+1, positions)

    def _add_node(self, name, x, y):
        radius = 30
        circle = QGraphicsEllipseItem(-radius, -radius, radius*2, radius*2)
        circle.setBrush(QBrush(Qt.green))
        circle.setPen(QPen(Qt.darkGreen))
        circle.setPos(x, y)
        self.scene.addItem(circle)
        text = QGraphicsTextItem(name)
        text.setFont(QFont("Arial", 10))
        text.setDefaultTextColor(Qt.white)
        text.setPos(x-15, y-10)
        self.scene.addItem(text)
        self.nodes[name] = circle

    def _add_edges(self, node, positions):
        for child in node.get("children", []):
            parent = node["name"]
            child_name = child["name"]
            mode = child.get("mode", "")
            x1, y1 = positions[parent]
            x2, y2 = positions[child_name]
            line = QGraphicsLineItem(x1*100, y1*100, x2*100, y2*100)
            line.setPen(QPen(Qt.blue, 2))
            self.scene.addItem(line)
            # Подпись типа распада (в середине отрезка)
            midx = (x1+x2)/2*100
            midy = (y1+y2)/2*100
            label = QGraphicsTextItem(mode)
            label.setFont(QFont("Arial", 8))
            label.setDefaultTextColor(Qt.red)
            label.setPos(midx, midy)
            self.scene.addItem(label)
            self._add_edges(child, positions)
