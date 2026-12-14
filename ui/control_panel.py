# ui/control_panel.py
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QComboBox, QLineEdit, QPushButton, QTabWidget, QLabel,
    QGroupBox, QCheckBox, QSpinBox
)
from PySide6.QtCore import QTimer, QElapsedTimer, Qt


from dataclasses import dataclass, field
from PySide6.QtCore import QElapsedTimer


@dataclass
class SwingJob:
    node: int
    origin: float
    amp: float
    vel: float
    cur: int
    T: float
    hold: float
    cycle: float
    timer: QElapsedTimer = field(default_factory=QElapsedTimer)

    def target_at(self, t: float) -> tuple[float, str]:
        """返回 (目标角度, 相位描述)"""
        import math
        t = t % self.cycle
        O, A = self.origin, self.amp
        T, h = self.T, self.hold

        if t < T:                       # 原点 → +A
            return O + A - 180, "摆向 +A"
        elif t < T + h:                 # 停 @ +A
            return O + A - 180, "停 @ +A"
        elif t < 3 * T + 2 * h:             # +A → -A
            return O - A - 180, "摆向 -A"
        else:                           # 停 @ -A
            return O + A - 180, "停 @ -A"


class ControlPanel(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self._ctrl = controller
        self._await_pos_node = None
        self._swing_jobs: dict[int, SwingJob] = {}
        self._ctrl.query_result.connect(self._on_query_result)
        self._build_ui()

    # ==================== UI ====================

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # --- 周期发送工具栏 ---
        periodic_group = QGroupBox("周期发送")
        periodic_layout = QHBoxLayout(periodic_group)

        self.btn_start = QPushButton("启动")
        self.btn_stop = QPushButton("停止")
        self.btn_stop.setEnabled(False)

        self.cmb_freq = QComboBox()
        self.cmb_freq.addItems([
            "1 Hz", "10 Hz", "50 Hz", "100 Hz",
            "200 Hz", "500 Hz", "1000 Hz"
        ])
        self.cmb_freq.setCurrentText("100 Hz")

        self.spin_period = QSpinBox()
        self.spin_period.setRange(1, 10000)
        self.spin_period.setValue(10)
        self.spin_period.setSuffix(" ms")

        self.chk_use_period = QCheckBox("手动周期")
        self.chk_use_period.setChecked(False)

        periodic_layout.addWidget(self.btn_start)
        periodic_layout.addWidget(self.btn_stop)
        periodic_layout.addWidget(QLabel("频率:"))
        periodic_layout.addWidget(self.cmb_freq)
        periodic_layout.addWidget(self.chk_use_period)
        periodic_layout.addWidget(self.spin_period)
        periodic_layout.addStretch()
        layout.addWidget(periodic_group)

        # --- 节点选择 ---
        top = QHBoxLayout()
        top.addWidget(QLabel("节点 ID:"))
        self.cmb_node = QComboBox()
        self.cmb_node.addItems([str(i) for i in range(1, 128)])
        top.addWidget(self.cmb_node)
        self.chk_active = QCheckBox("参与周期发送")
        self.chk_active.setChecked(True)
        top.addWidget(self.chk_active)
        layout.addLayout(top)

        # --- 模式 Tab ---
        tabs = QTabWidget()
        tabs.addTab(self._build_force_pos_tab(), "力位混控")
        tabs.addTab(self._build_servo_pos_tab(), "伺服位置")
        tabs.addTab(self._build_servo_vel_tab(), "伺服速度")
        tabs.addTab(self._build_current_tab(), "电流/力矩")
        tabs.addTab(self._build_disable_tab(), "失能")
        tabs.addTab(self._build_config_tab(), "参数配置")
        tabs.addTab(self._build_query_tab(), "参数查询")
        tabs.addTab(self._build_test_swing_tab(), "摆臂测试")
        layout.addWidget(tabs)

        self._connect_signals()

    def _connect_signals(self):
        self.btn_start.clicked.connect(self._on_start)
        self.btn_stop.clicked.connect(self._on_stop)
        self.cmb_freq.currentTextChanged.connect(self._on_freq_changed)
        self.spin_period.valueChanged.connect(self._on_period_changed)
        self.chk_use_period.toggled.connect(self._on_use_period_toggled)
        self.chk_active.toggled.connect(self._on_active_toggled)
        self.cmb_node.currentTextChanged.connect(self._on_node_changed)
        self.cmb_node.currentTextChanged.connect(lambda _: self._refresh_swing_buttons())

        self._ctrl.periodic_state_changed.connect(self._on_periodic_state)

    # ==================== 周期控制 ====================

    def _node_id(self) -> int:
        return int(self.cmb_node.currentText())

    def _on_start(self):
        self._ctrl.start_periodic()

    def _on_stop(self):
        self._ctrl.stop_periodic()

    def _on_periodic_state(self, running: bool):
        self.btn_start.setEnabled(not running)
        self.btn_stop.setEnabled(running)

    def _on_freq_changed(self, text: str):
        if self.chk_use_period.isChecked():
            return
        hz = float(text.split()[0])
        self._ctrl.set_period_hz(hz)
        self.spin_period.blockSignals(True)
        self.spin_period.setValue(int(1000 / hz))
        self.spin_period.blockSignals(False)

    def _on_period_changed(self, ms: int):
        if not self.chk_use_period.isChecked():
            return
        self._ctrl.set_period_ms(ms)

    def _on_use_period_toggled(self, checked: bool):
        self.cmb_freq.setEnabled(not checked)
        self.spin_period.setEnabled(checked)
        if checked:
            self._ctrl.set_period_ms(self.spin_period.value())
        else:
            hz = float(self.cmb_freq.currentText().split()[0])
            self._ctrl.set_period_hz(hz)

    def _on_active_toggled(self, checked: bool):
        node = self._node_id()
        if checked:
            self._ctrl.add_active_node(node)
        else:
            self._ctrl.remove_active_node(node)

    def _on_node_changed(self, _):
        node = self._node_id()
        self.chk_active.setChecked(node in self._ctrl._active_nodes)

    # ==================== 力位混控 ====================

    def _build_force_pos_tab(self):
        w = QWidget()
        form = QFormLayout(w)

        self.fp_kp = QLineEdit("0")
        self.fp_kd = QLineEdit("0")
        self.fp_pos = QLineEdit("0")
        self.fp_vel = QLineEdit("0")
        self.fp_torque = QLineEdit("0")

        form.addRow("KP", self.fp_kp)
        form.addRow("KD", self.fp_kd)
        form.addRow("位置(rad)", self.fp_pos)
        form.addRow("速度(rad/s)", self.fp_vel)
        form.addRow("扭矩(Nm)", self.fp_torque)

        row = QHBoxLayout()
        btn_update = QPushButton("更新参数")
        btn_send = QPushButton("单次发送")
        btn_update.clicked.connect(self._on_force_pos)
        btn_send.clicked.connect(self._on_force_pos_send_once)
        row.addWidget(btn_update)
        row.addWidget(btn_send)
        form.addRow(row)

        return w

    def _on_force_pos(self):
        """只更新缓存，周期发送自动带上"""
        self._ctrl.set_control_force_pos(
            self._node_id(),
            float(self.fp_kp.text()), float(self.fp_kd.text()),
            float(self.fp_pos.text()), float(self.fp_vel.text()),
            float(self.fp_torque.text()),
        )

    def _on_force_pos_send_once(self):
        """单次发送（同时更新缓存）"""
        self._ctrl.send_force_pos(
            self._node_id(),
            float(self.fp_kp.text()), float(self.fp_kd.text()),
            float(self.fp_pos.text()), float(self.fp_vel.text()),
            float(self.fp_torque.text()),
        )

    # ==================== 伺服位置 ====================

    def _build_servo_pos_tab(self):
        w = QWidget()
        form = QFormLayout(w)
        self.sp_pos = QLineEdit("0")
        self.sp_vel = QLineEdit("500")
        self.sp_cur = QLineEdit("200")
        self.sp_ret = QComboBox(); self.sp_ret.addItems(["0", "1", "2", "3"])
        form.addRow("位置(°)", self.sp_pos)
        form.addRow("速度(0.1rpm)", self.sp_vel)
        form.addRow("电流阈值(0.1A)", self.sp_cur)
        form.addRow("返回类型", self.sp_ret)

        row = QHBoxLayout()
        btn_update = QPushButton("更新参数")
        btn_send = QPushButton("单次发送")
        btn_update.clicked.connect(self._on_servo_pos)
        btn_send.clicked.connect(self._on_servo_pos_send_once)
        row.addWidget(btn_update)
        row.addWidget(btn_send)
        form.addRow(row)
        return w

    def _on_servo_pos(self):
        """只更新缓存"""
        self._ctrl.set_control_servo_pos(
            self._node_id(),
            float(self.sp_pos.text()),
            int(self.sp_vel.text()),
            int(self.sp_cur.text()),
            int(self.sp_ret.currentText()),
        )

    def _on_servo_pos_send_once(self):
        self._ctrl.send_servo_pos(
            self._node_id(),
            float(self.sp_pos.text()),
            int(self.sp_vel.text()),
            int(self.sp_cur.text()),
            int(self.sp_ret.currentText()),
        )

    # ==================== 伺服速度 ====================

    def _build_servo_vel_tab(self):
        w = QWidget()
        form = QFormLayout(w)
        self.sv_vel = QLineEdit("0")
        self.sv_cur = QLineEdit("0")
        self.sv_ret = QComboBox(); self.sv_ret.addItems(["0", "1", "2", "3"])
        form.addRow("速度(rpm)", self.sv_vel)
        form.addRow("电流阈值(0.1A)", self.sv_cur)
        form.addRow("返回类型", self.sv_ret)

        row = QHBoxLayout()
        btn_update = QPushButton("更新参数")
        btn_send = QPushButton("单次发送")
        btn_update.clicked.connect(self._on_servo_vel)
        btn_send.clicked.connect(self._on_servo_vel_send_once)
        row.addWidget(btn_update)
        row.addWidget(btn_send)
        form.addRow(row)
        return w

    def _on_servo_vel(self):
        """只更新缓存"""
        self._ctrl.set_control_servo_vel(
            self._node_id(),
            float(self.sv_vel.text()),
            int(self.sv_cur.text()),
            int(self.sv_ret.currentText()),
        )

    def _on_servo_vel_send_once(self):
        self._ctrl.send_servo_vel(
            self._node_id(),
            float(self.sv_vel.text()),
            int(self.sv_cur.text()),
            int(self.sv_ret.currentText()),
        )

    # ==================== 电流/力矩 ====================

    def _build_current_tab(self):
        w = QWidget()
        form = QFormLayout(w)
        self.ct_val = QLineEdit("0")
        self.ct_state = QComboBox(); self.ct_state.addItems(["0 电流", "1 力矩"])
        self.ct_ret = QComboBox(); self.ct_ret.addItems(["0", "1", "2", "3"])
        form.addRow("电流/力矩(0.01)", self.ct_val)
        form.addRow("控制状态", self.ct_state)
        form.addRow("返回类型", self.ct_ret)

        row = QHBoxLayout()
        btn_update = QPushButton("更新参数")
        btn_send = QPushButton("单次发送")
        btn_update.clicked.connect(self._on_current)
        btn_send.clicked.connect(self._on_current_send_once)
        row.addWidget(btn_update)
        row.addWidget(btn_send)
        form.addRow(row)
        return w

    def _on_current(self):
        """只更新缓存"""
        self._ctrl.set_control_current_torque(
            self._node_id(),
            int(self.ct_val.text()),
            self.ct_state.currentIndex(),
            int(self.ct_ret.currentText()),
        )

    def _on_current_send_once(self):
        self._ctrl.send_current_torque(
            self._node_id(),
            int(self.ct_val.text()),
            self.ct_state.currentIndex(),
            int(self.ct_ret.currentText()),
        )

    # ==================== 失能 ====================

    def _build_disable_tab(self):
        w = QWidget()
        form = QFormLayout(w)
        self.dis_ret = QComboBox(); self.dis_ret.addItems(["0", "1", "2", "3"])
        form.addRow("返回类型", self.dis_ret)
        btn = QPushButton("失能")
        btn.clicked.connect(lambda: self._ctrl.send_disable(
            self._node_id(), 0, int(self.dis_ret.currentText())
        ))
        form.addRow(btn)
        return w

    # ==================== 参数配置 ====================

    def _build_config_tab(self):
        w = QWidget()
        form = QFormLayout(w)
        self.cfg_accel = QLineEdit("0")
        form.addRow("加速度(0.01rad/s)", self.cfg_accel)
        btn = QPushButton("配置加速度")
        btn.clicked.connect(lambda: self._ctrl.send_config_accel(
            self._node_id(), int(self.cfg_accel.text())
        ))
        form.addRow(btn)
        return w

    # ==================== 参数查询 ====================

    def _build_query_tab(self):
        w = QWidget()
        form = QFormLayout(w)
        self.q_code = QComboBox()
        self.q_code.addItems(["1 位置", "2 速度", "3 电流", "4 加速度"])
        form.addRow("查询代码", self.q_code)
        btn = QPushButton("查询")
        btn.clicked.connect(lambda: self._ctrl.send_query(
            self._node_id(), self.q_code.currentIndex() + 1
        ))
        form.addRow(btn)
        return w

    # ==================== 摆臂测试 ====================

    def _build_test_swing_tab(self):

        w = QWidget()
        form = QFormLayout(w)

        self.swing_origin = QLineEdit("0")
        self.swing_amp = QLineEdit("90")            # ±deg
        self.swing_period = QSpinBox()               # 单程耗时
        self.swing_period.setRange(50, 60000)
        self.swing_period.setValue(500)
        self.swing_period.setSuffix(" ms")

        self.swing_hold = QSpinBox()                 # 端点停顿
        self.swing_hold.setRange(0, 60000)
        self.swing_hold.setValue(1000)
        self.swing_hold.setSuffix(" ms")

        form.addRow("原点位置(°)", self.swing_origin)
        form.addRow("摆幅(±°)", self.swing_amp)
        form.addRow("单程时间", self.swing_period)
        form.addRow("端点停顿", self.swing_hold)

        row = QHBoxLayout()
        self.btn_swing_start = QPushButton("开始摆动")
        self.btn_swing_stop = QPushButton("停止摆动")
        self.btn_swing_stop.setEnabled(False)
        self.btn_swing_pick = QPushButton("取当前位置")
        row.addWidget(self.btn_swing_start)
        row.addWidget(self.btn_swing_stop)
        row.addWidget(self.btn_swing_pick)
        form.addRow(row)

        self.lbl_swing = QLabel("目标: --")
        form.addRow(self.lbl_swing)

        self._swing_timer = QTimer(self)
        self._swing_timer.setTimerType(Qt.PreciseTimer)
        self._swing_timer.timeout.connect(self._on_swing_tick)
        self._swing_elapsed = QElapsedTimer()

        self.btn_swing_start.clicked.connect(self._on_swing_start)
        self.btn_swing_stop.clicked.connect(self._on_swing_stop)
        self.btn_swing_pick.clicked.connect(self._on_swing_pick_origin)

        return w

    # ===== 摆臂测试逻辑 =====

    def _on_swing_pick_origin(self):
            node = self._node_id()
            self._await_pos_node = node
            self.lbl_swing.setText("查询位置中...")
            self._ctrl.send_query(node, 1)
            QTimer.singleShot(1000, lambda: self._clear_await_pos(node))

    def _clear_await_pos(self, node):
            if self._await_pos_node == node:
                self._await_pos_node = None
                self.lbl_swing.setText("查询超时")

    def _on_query_result(self, node_id: int, query_code: int, value):
        """接收 controller 的查询结果"""
        if query_code != 1 or value is None:
            return
        if self._await_pos_node is not None and node_id != self._await_pos_node:
            return

        self._await_pos_node = None
        self.swing_origin.setText(f"{float(value * 360 / 6.283):.2f}")
        self.lbl_swing.setText(f"原点已取: {float(value * 360 / 6.283):.2f}°")


    def _on_swing_start(self):
        node = self._node_id()
        try:
            origin = float(self.swing_origin.text())
            amp = float(self.swing_amp.text())
            vel = float(10000 * amp / self.swing_period.value() / 6 or self.sp_vel.text())
            cur = int(self.sp_cur.text() or 0)
        except ValueError:
            self.lbl_swing.setText("参数非法")
            return

        T = self.swing_period.value() / 1000.0
        hold = self.swing_hold.value() / 1000.0
        job = SwingJob(node, origin, amp, vel, cur, T, hold, 4 * T + 2 * hold)
        job.timer.start()
        self._swing_jobs[node] = job

        if not self._swing_timer.isActive():
            self._swing_timer.start(20)
        self._refresh_swing_buttons()
        self.lbl_swing.setText(f"节点 {node} 开始摆动")

    def _on_swing_stop(self):
        node = self._node_id()
        if self._swing_jobs.pop(node, None) is not None:
            self.lbl_swing.setText(f"节点 {node} 已停止")
        if not self._swing_jobs:
            self._swing_timer.stop()
        self._refresh_swing_buttons()

    def _on_swing_tick(self):
        for node, job in list(self._swing_jobs.items()):
            target, phase = job.target_at(job.timer.elapsed() / 1000.0)
            self._ctrl.set_control_servo_pos(node, target, job.vel, job.cur, 0)
            if node == self._node_id():        # 只在当前选中节点显示
                self.lbl_swing.setText(f"目标: {target:.2f}°  [{phase}]")

    def _refresh_swing_buttons(self):
        node = self._node_id()
        running = node in self._swing_jobs
        self.btn_swing_start.setEnabled(not running)
        self.btn_swing_stop.setEnabled(running)

    