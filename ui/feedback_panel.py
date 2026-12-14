# ui/feedback_panel.py
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QTableWidget, QTableWidgetItem, QHeaderView
)
from PySide6.QtCore import Qt, QTimer


class FeedbackPanel(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self._rows: dict[int, int] = {}
        self._pending = {}

        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["节点", "位置(rad)", "速度(rad/s)", "电流(A)",
             "电机温度", "MOS温度", "错误", "在线"]
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table)

        self._timer = QTimer(self)
        self._timer.setInterval(33)   # ~30Hz
        self._timer.timeout.connect(self._flush)
        self._timer.start()

        controller.state_updated.connect(self._on_state_updated)

    def _on_state_updated(self, node_id, state):
        self._pending[node_id] = state

    def _flush(self):
        if not self._pending:
            return
        for node_id, state in self._pending.items():
            self._update_row(node_id, state)
        self._pending.clear()

    def _update_row(self, node_id: int, state):
        if node_id not in self._rows:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self._rows[node_id] = row

        row = self._rows[node_id]
        values = [
            str(node_id),
            f"{state.pos:.4f}",
            f"{state.vel:.4f}",
            f"{state.current:.3f}",
            f"{state.motor_temp:.1f}",
            f"{state.mos_temp:.1f}",
            state.error_name,
            "是" if state.online else "否",
        ]
        for col, v in enumerate(values):
            item = QTableWidgetItem(v)
            item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, col, item)