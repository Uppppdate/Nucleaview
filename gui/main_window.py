from PyQt5.QtWidgets import QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLineEdit, QLabel, QFileDialog, QMessageBox
from core.data_loader import load_nuclides
from core.decay_logic import build_decay_tree
from gui.graph_view import GraphView
import json

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Radioactive Decay Tree")
        central = QWidget()
        self.setCentralWidget(central)

        # Панель ввода и кнопок
        top_layout = QHBoxLayout()
        self.iso_input = QLineEdit()
        self.iso_input.setPlaceholderText("Enter isotope (e.g. U-238)")
        self.decay_input = QLineEdit()
        self.decay_input.setPlaceholderText("Decay type (Alpha/Beta)")
        build_btn = QPushButton("Build")
        clear_btn = QPushButton("Clear")
        save_btn = QPushButton("Save")
        load_btn = QPushButton("Load")
        top_layout.addWidget(QLabel("Isotope:"))
        top_layout.addWidget(self.iso_input)
        top_layout.addWidget(QLabel("Decay:"))
        top_layout.addWidget(self.decay_input)
        top_layout.addWidget(build_btn)
        top_layout.addWidget(clear_btn)
        top_layout.addWidget(save_btn)
        top_layout.addWidget(load_btn)

        # Виджет графа
        self.graph_view = GraphView()
        main_layout = QVBoxLayout(central)
        main_layout.addLayout(top_layout)
        main_layout.addWidget(self.graph_view)

        # Загрузка данных
        self.nuclides = load_nuclides("data/nuclides.csv")

        # Связь сигналов
        build_btn.clicked.connect(self.on_build)
        clear_btn.clicked.connect(self.on_clear)
        save_btn.clicked.connect(self.on_save)
        load_btn.clicked.connect(self.on_load)

    def on_build(self):
        name = self.iso_input.text().strip()
        decay = self.decay_input.text().strip()
        if not name or not decay:
            QMessageBox.warning(self, "Input Error", "Please enter isotope and decay type.")
            return
        tree = build_decay_tree(self.nuclides, name, decay)
        self.graph_view.draw_tree(tree)

    def on_clear(self):
        self.graph_view.clear_graph()

    def on_save(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Tree", "", "JSON Files (*.json)")
        if path:
            try:
                tree = self.graph_view.current_tree
                with open(path, 'w') as f:
                    json.dump(tree, f)
            except Exception as e:
                QMessageBox.critical(self, "Save Error", str(e))

    def on_load(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load Tree", "", "JSON Files (*.json)")
        if path:
            try:
                with open(path) as f:
                    tree = json.load(f)
                self.graph_view.draw_tree(tree)
            except Exception as e:
                QMessageBox.critical(self, "Load Error", str(e))
