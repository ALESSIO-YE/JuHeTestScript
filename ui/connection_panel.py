# ui/connection_panel.py
import os
import sys

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QFormLayout,
    QComboBox, QPushButton, QLabel, QGroupBox, QCheckBox, QLineEdit
)
from PySide6.QtCore import Qt


def get_resource_path(relative_path: str) -> str:
    """定位内置资源，兼容开发环境和 PyInstaller 打包环境"""
    if hasattr(sys, "_MEIPASS"):
        base_dir = sys._MEIPASS
    else:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_dir, relative_path)


class ConnectionPanel(QWidget):
    """连接面板：设备/通道/波特率配置，支持 CANFD 加速帧开关"""

    def __init__(self, adapter, parent=None):
        super().__init__(parent)
        self._adapter = adapter
        self._build_ui()
        self._connect_signals()
        self._auto_load_dev_info()

    # ==================== UI 构建 ====================

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        # --- 设备选择 ---
        dev_group = QGroupBox("设备")
        dev_form = QFormLayout(dev_group)

        self.cmb_dev = QComboBox()
        self.cmb_chn = QComboBox()
        self.cmb_type = QComboBox()
        self.cmb_type.addItems(["can", "canfd"])
        self.cmb_frame = QComboBox()
        self.cmb_frame.addItems(["standard", "extended"])
        self.cmb_baud = QComboBox()
        self.cmb_dbaud = QComboBox()

        # 加速帧勾选框
        self.chk_brs = QCheckBox("启用加速帧 (BRS)")
        self.chk_brs.setChecked(True)
        self.chk_brs.setToolTip(
            "CANFD 数据段使用数据域波特率（加速帧）\n"
            "关闭则整帧使用仲裁域波特率"
        )

        dev_form.addRow("设备类型", self.cmb_dev)
        dev_form.addRow("通道", self.cmb_chn)
        dev_form.addRow("协议", self.cmb_type)
        dev_form.addRow("帧格式", self.cmb_frame)
        dev_form.addRow("仲裁波特率", self.cmb_baud)
        dev_form.addRow("数据波特率", self.cmb_dbaud)
        dev_form.addRow("", self.chk_brs)
        self.chk_custom_baud = QCheckBox("自定义波特率")
        self.chk_custom_baud.setChecked(False)
        self.edit_custom_baud = QLineEdit()
        self.edit_custom_baud.setPlaceholderText("1000kbps(80%),5000kbps(75%),(60,03800F04,01800803)")
        self.edit_custom_baud.setEnabled(False)
        self.chk_custom_baud.toggled.connect(self.edit_custom_baud.setEnabled)
        dev_form.addRow("", self.chk_custom_baud)
        dev_form.addRow("波特率代码", self.edit_custom_baud)
        layout.addWidget(dev_group)

        # --- 操作按钮 ---
        btn_group = QGroupBox("操作")
        btn_layout = QVBoxLayout(btn_group)

        self.btn_open = QPushButton("打开设备")
        self.btn_init = QPushButton("初始化通道")
        self.btn_start = QPushButton("启动通信")
        self.btn_stop = QPushButton("停止通信")
        self.btn_close = QPushButton("关闭设备")

        for b in (self.btn_open, self.btn_init, self.btn_start,
                  self.btn_stop, self.btn_close):
            btn_layout.addWidget(b)
        layout.addWidget(btn_group)

        # --- 状态显示 ---
        status_group = QGroupBox("状态")
        status_layout = QVBoxLayout(status_group)
        self.lbl_dev = QLabel("设备：未打开")
        self.lbl_chn = QLabel("通道：未初始化")
        self.lbl_run = QLabel("通信：未启动")
        status_layout.addWidget(self.lbl_dev)
        status_layout.addWidget(self.lbl_chn)
        status_layout.addWidget(self.lbl_run)
        layout.addWidget(status_group)

        layout.addStretch()

    # ==================== 信号连接 ====================

    def _connect_signals(self):
        self.cmb_dev.currentTextChanged.connect(self._on_dev_changed)
        self.cmb_type.currentTextChanged.connect(self._on_type_changed)


        self.btn_open.clicked.connect(self._on_open)
        self.btn_init.clicked.connect(self._on_init)
        self.btn_start.clicked.connect(self._on_start)
        self.btn_stop.clicked.connect(self._on_stop)
        self.btn_close.clicked.connect(self._on_close)

        self._adapter.error_occurred.connect(self._on_error)

    # ==================== 自动加载设备信息 ====================

    def _auto_load_dev_info(self):
        """自动加载内置 dev_info.json"""
        path = get_resource_path(os.path.join("resources", "dev_info.json"))
        if not os.path.exists(path):
            self._set_status(dev=f"找不到设备信息: {path}")
            return
        if self._adapter.load_device_info(path):
            self.cmb_dev.clear()
            self.cmb_dev.addItems(self._adapter.get_device_list())
            self._set_status(dev="设备信息已加载")
        else:
            self._set_status(dev="加载设备信息失败")

    # ==================== 设备/通道联动 ====================

    def _on_dev_changed(self, dev_name: str):
        if not dev_name:
            return

        # 通道列表
        n = self._adapter.get_device_channels(dev_name)
        self.cmb_chn.clear()
        self.cmb_chn.addItems([str(i) for i in range(n)])

        # 仲裁域波特率列表
        self.cmb_baud.clear()
        self.cmb_baud.addItems(self._adapter.get_device_baudrates(dev_name))

        # 数据域波特率列表
        self.cmb_dbaud.clear()
        self.cmb_dbaud.addItems(self._adapter.get_device_data_baudrates(dev_name))

        # 根据 is_canfd 自动切换协议
        is_canfd = self._adapter.is_device_canfd(dev_name)
        self.cmb_type.setCurrentText("canfd" if is_canfd else "can")

        # 默认选中 1M
        for cmb in (self.cmb_baud, self.cmb_dbaud):
            idx = cmb.findText("1M")
            if idx >= 0:
                cmb.setCurrentIndex(idx)

        self._on_type_changed(self.cmb_type.currentText())

    def _on_type_changed(self, can_type: str):
        """CANFD 才启用数据波特率和 BRS；经典 CAN 禁用"""
        is_fd = (can_type == "canfd")
        self.cmb_dbaud.setEnabled(is_fd)
        self.chk_brs.setEnabled(is_fd)
        if not is_fd:
            self.chk_brs.setChecked(False)

    # ==================== 生命周期操作 ====================

    def _on_open(self):
        dev_name = self.cmb_dev.currentText()
        if not dev_name:
            self._set_status(dev="请先选择设备")
            return

        if self._adapter.open_device(dev_name, 0):
            self._set_status(dev=f"设备已打开: {dev_name}")
        else:
            self._set_status(dev="打开设备失败")

    def _on_init(self):
        chn_idx = self.cmb_chn.currentIndex()
        if chn_idx < 0:
            self._set_status(chn="请先选择通道")
            return

        can_type = self.cmb_type.currentText()
        frame_type = self.cmb_frame.currentText()
        dev_name = self.cmb_dev.currentText()

        # 仲裁域波特率
        abit = self._adapter.get_device_baudrate_value(
            dev_name, self.cmb_baud.currentText()
        )

        # 数据域波特率（仅 CANFD 需要）
        dbit = self._adapter.get_device_data_baudrate_value(
            dev_name, self.cmb_dbaud.currentText()
        ) if can_type == "canfd" else "1000000"

        # 加速帧开关
        use_brs = self.chk_brs.isChecked() if can_type == "canfd" else False

        custom = None
        if self.chk_custom_baud.isChecked():
            custom = "1000kbps(80%),5000kbps(75%),(60,03800F04,01800803)" if not self.edit_custom_baud.text().strip() else self.edit_custom_baud.text().strip()
            if not custom:
                self._set_status(chn="自定义波特率代码为空")
                return
            
        if self._adapter.init_channel(
            chn_idx=chn_idx,
            can_type=can_type,
            frame_type=frame_type,
            abit_baud=abit,
            dbit_baud=dbit,
            use_brs=use_brs,
            custom_baudrate=custom,
        ):
            brs_text = "，加速帧开" if use_brs else "，加速帧关"
            self._set_status(
                chn=f"通道已初始化 ({can_type}, {frame_type}{brs_text if can_type == 'canfd' else ''})"
            )
        else:
            self._set_status(chn="初始化通道失败")

    def _on_start(self):
        if self._adapter.start_channel():
            self._set_status(run="通信已启动")
        else:
            self._set_status(run="启动失败")

    def _on_stop(self):
        self._adapter.stop_channel()
        self._set_status(run="通信已停止")

    def _on_close(self):
        self._adapter.close_device()
        self._set_status(dev="设备已关闭", chn="通道：未初始化", run="通信：未启动")

    # ==================== 状态与错误 ====================

    def _set_status(self, dev: str = None, chn: str = None, run: str = None):
        if dev is not None:
            self.lbl_dev.setText(f"设备：{dev}")
        if chn is not None:
            self.lbl_chn.setText(f"通道：{chn}")
        if run is not None:
            self.lbl_run.setText(f"通信：{run}")

    def _on_error(self, msg: str):
        self._set_status(run=f"错误：{msg}")