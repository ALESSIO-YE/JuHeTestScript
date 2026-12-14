# ui/monitor_panel.py
import time
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableWidget,
    QTableWidgetItem, QHeaderView, QPushButton, QCheckBox,
    QComboBox, QLabel
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor


class MonitorPanel(QWidget):
    """报文监视：区分 CAN / CANFD / CANFD 加速帧"""

    MAX_ROWS = 2000

    # --- 帧类型背景色 ---
    COLOR_CAN        = QColor("#E3F2FD")   # 浅蓝
    COLOR_CANFD      = QColor("#FFF3E0")   # 浅橙
    COLOR_CANFD_BRS  = QColor("#FCE4EC")   # 浅粉
    COLOR_ERROR      = QColor("#FFCDD2")   # 浅红
    COLOR_RTR        = QColor("#EDE7F6")   # 浅紫

    def __init__(self, adapter, parent=None):
        super().__init__(parent)
        self._adapter = adapter
        self._paused = False
        self._counter = 0

        self._build_ui()
        self._connect_signals()

    # ==================== UI ====================

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        # --- 工具栏 ---
        bar = QHBoxLayout()

        self.btn_clear = QPushButton("清空")
        self.btn_pause = QPushButton("暂停")
        self.btn_pause.setCheckable(True)

        self.chk_autoscroll = QCheckBox("自动滚动")
        self.chk_autoscroll.setChecked(True)

        self.chk_show_tx = QCheckBox("显示 TX")
        self.chk_show_tx.setChecked(True)
        self.chk_show_rx = QCheckBox("显示 RX")
        self.chk_show_rx.setChecked(True)

        self.cmb_filter = QComboBox()
        self.cmb_filter.addItems([
            "全部",
            "仅 CAN",
            "仅 CANFD",
            "仅 CANFD 加速帧",
            "仅标准帧",
            "仅扩展帧",
        ])

        bar.addWidget(self.btn_clear)
        bar.addWidget(self.btn_pause)
        bar.addWidget(self.chk_autoscroll)
        bar.addWidget(self.chk_show_tx)
        bar.addWidget(self.chk_show_rx)
        bar.addWidget(QLabel("过滤:"))
        bar.addWidget(self.cmb_filter)
        bar.addStretch()
        layout.addLayout(bar)

        # --- 表格 ---
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels([
            "序号", "时间", "方向", "帧类型", "CAN ID",
            "帧格式", "长度", "数据", "备注"
        ])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)
        header.setStretchLastSection(True)
        self.table.setColumnWidth(0, 60)
        self.table.setColumnWidth(1, 100)
        self.table.setColumnWidth(2, 50)
        self.table.setColumnWidth(3, 110)
        self.table.setColumnWidth(4, 100)
        self.table.setColumnWidth(5, 70)
        self.table.setColumnWidth(6, 50)
        self.table.setColumnWidth(7, 260)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.table)

    # ==================== 信号 ====================

    def _connect_signals(self):
        self.btn_clear.clicked.connect(self._on_clear)
        self.btn_pause.toggled.connect(self._on_pause)
        self.cmb_filter.currentTextChanged.connect(lambda _: self._on_clear())

        self._adapter.frame_received.connect(lambda m: self._append("RX", m))
        self._adapter.frame_sent.connect(lambda m: self._append("TX", m))

    # ==================== 操作 ====================

    def _on_clear(self):
        self.table.setRowCount(0)
        self._counter = 0

    def _on_pause(self, checked: bool):
        self._paused = checked
        self.btn_pause.setText("继续" if checked else "暂停")

    # ==================== 追加行 ====================

    def _append(self, direction: str, msg):
        if self._paused:
            return
        if direction == "TX" and not self.chk_show_tx.isChecked():
            return
        if direction == "RX" and not self.chk_show_rx.isChecked():
            return

        info = self._extract_frame_info(msg)
        if info is None:
            return
        if not self._pass_filter(info):
            return

        if self.table.rowCount() >= self.MAX_ROWS:
            self.table.removeRow(0)

        row = self.table.rowCount()
        self.table.insertRow(row)
        self._counter += 1

        values = [
            str(self._counter),
            info["timestamp"],
            direction,
            info["type"],
            info["can_id"],
            info["frame_fmt"],
            str(info["length"]),
            info["data"],
            info["note"],
        ]

        bg = info["row_color"]

        for col, v in enumerate(values):
            item = QTableWidgetItem(v)
            item.setTextAlignment(
                Qt.AlignCenter if col != 7 else Qt.AlignLeft | Qt.AlignVCenter
            )
            if col == 2:
                item.setForeground(
                    QColor("#1565C0") if direction == "TX" else QColor("#2E7D32")
                )
            if bg is not None:
                item.setBackground(bg)
            self.table.setItem(row, col, item)

        if self.chk_autoscroll.isChecked():
            self.table.scrollToBottom()

    # ==================== 帧信息提取 ====================

    def _extract_frame_info(self, msg) -> dict | None:
        try:
            frame = msg.frame
        except AttributeError:
            return None

        try:
            can_id_raw = int(frame.can_id)
        except Exception:
            return None

        eff = int(getattr(frame, "eff", 0))
        is_ext = (eff == 1)

        length = getattr(frame, "can_dlc", None)
        if length is None:
            length = getattr(frame, "len", 0)
        length = int(length)

        rtr = bool(getattr(frame, "rtr", 0))
        is_error = bool(getattr(frame, "err", 0))

        # --- 帧类型判断 ---
        brs = bool(getattr(frame, "brs", 0))
        channel_is_fd = self._adapter.is_canfd_channel()

        # FD 判断：brs 置位、长度 > 8、或通道本身是 CANFD
        is_fd = brs or length > 8 or channel_is_fd

        # 经典 CAN 通道上，即使 hasattr(brs) 也不应算 FD
        if not channel_is_fd and length <= 8:
            is_fd = brs  # 只有明确 BRS 才当 FD

        if rtr:
            ftype = "远程帧"
            row_color = self.COLOR_RTR
        elif is_error:
            ftype = "错误帧"
            row_color = self.COLOR_ERROR
        elif is_fd and brs:
            ftype = "CANFD-BRS"
            row_color = self.COLOR_CANFD_BRS
        elif is_fd:
            ftype = "CANFD"
            row_color = self.COLOR_CANFD
        else:
            ftype = "CAN"
            row_color = self.COLOR_CAN

        if is_error:
            row_color = self.COLOR_ERROR

        # 数据
        data_bytes = bytes(frame.data[:length]) if length > 0 else b""
        data_str = data_bytes.hex(" ").upper()

        # 时间戳
        ts = getattr(frame, "time_stamp", None)
        if ts:
            timestamp = f"{ts:.6f}"
        else:
            timestamp = time.strftime("%H:%M:%S.")

        frame_fmt = "扩展" if is_ext else "标准"
        if is_ext:
            can_id_str = f"0x{can_id_raw & 0x1FFFFFFF:X}"
        else:
            can_id_str = f"0x{can_id_raw & 0x7FF:X}"

        # 备注
        notes = []
        if brs:
            notes.append("BRS")
        notes.append("29位" if is_ext else "11位")
        if rtr:
            notes.append("RTR")
        if is_error:
            notes.append("ERROR")

        return {
            "can_id_raw": can_id_raw,
            "can_id": can_id_str,
            "is_ext": is_ext,
            "is_fd": is_fd,
            "brs": brs,
            "is_error": is_error,
            "rtr": rtr,
            "length": length,
            "data": data_str,
            "timestamp": timestamp,
            "type": ftype,
            "frame_fmt": frame_fmt,
            "note": ", ".join(notes),
            "row_color": row_color,
        }

    # ==================== 过滤 ====================

    def _pass_filter(self, info: dict) -> bool:
        mode = self.cmb_filter.currentText()
        if mode == "全部":
            return True
        if mode == "仅 CAN":
            return (not info["is_fd"]) and (not info["rtr"]) and (not info["is_error"])
        if mode == "仅 CANFD":
            return info["is_fd"] and (not info["brs"]) and (not info["rtr"])
        if mode == "仅 CANFD 加速帧":
            return info["is_fd"] and info["brs"] and (not info["rtr"])
        if mode == "仅标准帧":
            return not info["is_ext"]
        if mode == "仅扩展帧":
            return info["is_ext"]
        return True