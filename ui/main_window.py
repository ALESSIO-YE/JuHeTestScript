# ui/main_window.py
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTabWidget, QDockWidget, QTextEdit
)
from PySide6.QtCore import Qt

from ui.connection_panel import ConnectionPanel
from ui.control_panel import ControlPanel
from ui.feedback_panel import FeedbackPanel
from ui.monitor_panel import MonitorPanel


class MainWindow(QMainWindow):
    def __init__(self, adapter, controller):
        super().__init__()
        self._adapter = adapter
        self._controller = controller
        self.setWindowTitle("MIT 电机上位机 V1.2")
        self.resize(1280, 800)

        # 中央区域：Tab
        tabs = QTabWidget()
        tabs.addTab(ControlPanel(controller), "控制")
        tabs.addTab(FeedbackPanel(controller), "反馈")
        tabs.addTab(MonitorPanel(adapter), "报文监视")
        self.setCentralWidget(tabs)

        # 左侧 Dock：连接面板
        dock = QDockWidget("连接", self)
        dock.setWidget(ConnectionPanel(adapter))
        dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.addDockWidget(Qt.LeftDockWidgetArea, dock)

        # 底部 Dock：日志
        log_dock = QDockWidget("日志", self)
        self._log = QTextEdit()
        self._log.setReadOnly(True)
        log_dock.setWidget(self._log)
        self.addDockWidget(Qt.BottomDockWidgetArea, log_dock)

        controller.log_message.connect(self._log.append)