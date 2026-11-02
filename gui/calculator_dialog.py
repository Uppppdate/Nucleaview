"""Dialog for calculating isotope masses after a specified decay interval."""
from __future__ import annotations

from PyQt5.QtWidgets import (
    QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QLineEdit, QWidget,
)

from core.decay_calculator import calculate_decay_masses


class DecayCalculatorDialog(QDialog):
    def __init__(self, nuclides: dict, initial_nuclide: str = "", parent=None):
        super().__init__(parent)
        self.nuclides = nuclides
        self.setWindowTitle("Nucleaview — Decay mass calculator")
        self.resize(760, 560)

        root = QVBoxLayout(self)
        form = QFormLayout()
        self.nuclide_input = QLineEdit(initial_nuclide)
        self.mass_input = QDoubleSpinBox()
        self.mass_input.setDecimals(9)
        self.mass_input.setRange(0.000000001, 1e12)
        self.mass_input.setValue(1.0)
        self.mass_unit = QComboBox()
        self.mass_unit.addItems(["g", "mg", "µg", "kg"])
        mass_row = QHBoxLayout()
        mass_row.addWidget(self.mass_input)
        mass_row.addWidget(self.mass_unit)
        mass_widget = QWidget()
        mass_widget.setLayout(mass_row)

        self.time_input = QDoubleSpinBox()
        self.time_input.setDecimals(9)
        self.time_input.setRange(0.0, 1e15)
        self.time_input.setValue(1.0)
        self.time_unit = QComboBox()
        self.time_unit.addItems(["s", "min", "h", "d", "y"])
        time_row = QHBoxLayout()
        time_row.addWidget(self.time_input)
        time_row.addWidget(self.time_unit)
        time_widget = QWidget()
        time_widget.setLayout(time_row)

        form.addRow("Initial nuclide:", self.nuclide_input)
        form.addRow("Initial mass:", mass_widget)
        form.addRow("Elapsed time:", time_widget)
        root.addLayout(form)

        self.calculate_button = QPushButton("Calculate")
        self.calculate_button.clicked.connect(self.calculate)
        root.addWidget(self.calculate_button)
        self.summary = QLabel("Enter the initial isotope, mass, and elapsed time.")
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Nuclide", "Mass (g)", "Mass (mg)", "Status"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSortingEnabled(True)
        root.addWidget(self.table, stretch=1)

        note = QLabel(
            "Model: coupled Bateman equations with all reported supported branches. "
            "Mass conversion uses IAEA atomic masses when available (mass number A fallback). "
            "Unreported branch remainder is not assigned to a daughter; results are limited "
            "to the IAEA LiveChart ground-state data available in the local database."
        )
        note.setWordWrap(True)
        root.addWidget(note)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        root.addWidget(close_button)

    def calculate(self):
        try:
            result = calculate_decay_masses(
                self.nuclides,
                self.nuclide_input.text().strip(),
                self.mass_input.value(),
                self.mass_unit.currentText(),
                self.time_input.value(),
                self.time_unit.currentText(),
            )
        except (ValueError, ArithmeticError) as exc:
            QMessageBox.warning(self, "Calculation unavailable", str(exc))
            return

        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(result["results"]))
        for row_index, item in enumerate(result["results"]):
            values = [
                item["nuclide"],
                f'{item["mass_g"]:.8g}',
                f'{item["mass_mg"]:.8g}',
                "Stable" if item["stable"] else "Radioactive",
            ]
            for column, value in enumerate(values):
                self.table.setItem(row_index, column, QTableWidgetItem(value))
        self.table.setSortingEnabled(True)
        summary_text = (
            f'After {result["elapsed_seconds"]:.6g} s: {len(result["results"])} nuclides '
            f'tracked; total tracked mass {result["tracked_mass_g"]:.8g} g. '
            f'Untracked mass from unreported/unsupported branches: '
            f'{result["untracked_mass_g"]:.8g} g.'
        )
        adjustments = result.get("normalised_branching", [])
        if adjustments:
            details = "; ".join(
                f'{item["nuclide"]}: {item["reported_total_pct"]:.8g}% → 100% '
                "(proportional scaling for rounding)"
                for item in adjustments
            )
            summary_text += "\\n\\nBranching-data adjustment: " + details
        self.summary.setText(summary_text)
