# main.py
import sys
from PySide6.QtWidgets import QApplication

from driver.can_adapter import CanAdapter
from core.motor_controller import MotorController
from ui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)

    adapter = CanAdapter()
    controller = MotorController(adapter)

    # 预注册几个节点
    for nid in (1, 2, 3, 4):
        controller.register_node(nid)

    win = MainWindow(adapter, controller)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()