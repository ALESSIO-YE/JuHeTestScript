# core/motor_controller.py
import time
from PySide6.QtCore import QObject, Signal, QTimer

from protocol.mit_v12 import MitV12Protocol
from driver.can_adapter import CanAdapter


class MotorState:
    """单个电机的状态缓存"""
    def __init__(self, node_id: int):
        self.node_id = node_id
        self.pos = 0.0
        self.vel = 0.0
        self.current = 0.0
        self.motor_temp = 0.0
        self.mos_temp = 0.0
        self.error_code = 0
        self.error_name = "无错误"
        self.last_update = 0.0
        self.online = False


class MotorController(QObject):
    """业务层：节点管理 + 指令下发 + 反馈分发"""

    # --- 信号 ---
    state_updated = Signal(int, object)      # (node_id, MotorState)
    config_result = Signal(int, str, bool)   # (node_id, action, success)
    query_result = Signal(int, int, object)  # (node_id, query_code, value)
    log_message = Signal(str)
    periodic_state_changed = Signal(bool)   # 周期发送启停

    def __init__(self, adapter: CanAdapter, parent=None):
        super().__init__(parent)
        self._adapter = adapter
        self._proto = MitV12Protocol()
        self._states: dict[int, MotorState] = {}

        # --- 周期发送 ---
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_periodic_tick)
        self._periodic_enabled = False
        self._period_ms = 100                # 默认 100Hz
        self._active_nodes: set[int] = set()

        # 当前控制指令缓存：node_id -> (mode, params)
        self._control_cache: dict[int, dict] = {}

        # 接驱动层信号
        self._adapter.frame_received.connect(self._on_frame_received)
        self._adapter.error_occurred.connect(self._on_error)

    # ==================== 节点管理 ====================

    def register_node(self, node_id: int):
        """注册一个要监控的节点"""
        if node_id not in self._states:
            self._states[node_id] = MotorState(node_id)
            self.log_message.emit(f"注册节点 {node_id}")

    def unregister_node(self, node_id: int):
        self._states.pop(node_id, None)

    def get_state(self, node_id: int) -> MotorState | None:
        return self._states.get(node_id)

    # ==================== 配置指令 ====================

    def set_zero(self, node_id: int) -> bool:
        """零点设置"""
        can_id, data = self._proto.pack_zero_set(node_id)
        return self._adapter.send_frame(can_id, data, is_ext=False)

    def set_node_id(self, node_id: int, new_node_id: int) -> bool:
        """ID 设置"""
        can_id, data = self._proto.pack_id_set(node_id, new_node_id)
        return self._adapter.send_frame(can_id, data, is_ext=False)

    def reset_node_id(self) -> bool:
        """ID 重置"""
        can_id, data = self._proto.pack_id_reset()
        return self._adapter.send_frame(can_id, data, is_ext=False)

    def query_can_id(self) -> bool:
        """查询 CAN 通信 ID"""
        can_id, data = self._proto.pack_query_can_id()
        return self._adapter.send_frame(can_id, data, is_ext=False)

    # ==================== 周期发送控制 ====================

    def set_period_ms(self, ms: int):
        """设置发送周期，单位毫秒"""
        self._period_ms = max(1, int(ms))
        if self._periodic_enabled:
            self._timer.setInterval(self._period_ms)

    def set_period_hz(self, hz: float):
        """设置发送频率，单位 Hz"""
        if hz <= 0:
            return
        self.set_period_ms(int(1000.0 / hz))

    def start_periodic(self):
        """启动周期发送"""
        if self._periodic_enabled:
            return
        self._periodic_enabled = True
        self._timer.setInterval(self._period_ms)
        self._timer.start()
        self.periodic_state_changed.emit(True)
        self.log_message.emit(f"周期发送已启动，周期 {self._period_ms}ms")

    def stop_periodic(self):
        """停止周期发送"""
        if not self._periodic_enabled:
            return
        self._periodic_enabled = False
        self._timer.stop()
        self.periodic_state_changed.emit(False)
        self.log_message.emit("周期发送已停止")

    def is_periodic_running(self) -> bool:
        return self._periodic_enabled

    def add_active_node(self, node_id: int):
        """加入周期发送的节点列表"""
        self._active_nodes.add(node_id)

    def remove_active_node(self, node_id: int):
        self._active_nodes.discard(node_id)

    # ==================== 控制指令缓存 ====================

    def set_control_force_pos(self, node_id, kp, kd, pos, vel, torque):
        """缓存力位混控参数"""
        self._control_cache[node_id] = {
            "mode": "force_pos",
            "kp": kp, "kd": kd,
            "pos": pos, "vel": vel, "torque": torque,
        }

    def set_control_servo_pos(self, node_id, pos, vel, current_limit, ret_type=0):
        self._control_cache[node_id] = {
            "mode": "servo_pos",
            "pos": pos, "vel": vel,
            "current_limit": current_limit,
            "ret_type": ret_type,
        }

    def set_control_servo_vel(self, node_id, vel, current_limit, ret_type=0):
        self._control_cache[node_id] = {
            "mode": "servo_vel",
            "vel": vel,
            "current_limit": current_limit,
            "ret_type": ret_type,
        }

    def set_control_current_torque(self, node_id, value, ctrl_state=0, ret_type=0):
        self._control_cache[node_id] = {
            "mode": "current_torque",
            "value": value,
            "ctrl_state": ctrl_state,
            "ret_type": ret_type,
        }

    def clear_control(self, node_id):
        self._control_cache.pop(node_id, None)

    # ==================== 周期发送回调 ====================

    def _on_periodic_tick(self):
        """定时器到点：按缓存发送所有启用节点的控制指令"""
        if not self._control_cache:
            return

        for node_id in list(self._active_nodes):
            cache = self._control_cache.get(node_id)
            if not cache:
                continue
            self._send_cached_control(node_id, cache)

    def _send_cached_control(self, node_id: int, cache: dict):
        """按缓存内容发送一帧控制指令"""
        mode = cache["mode"]
        try:
            if mode == "force_pos":
                can_id, data = self._proto.pack_force_pos_control(
                    node_id, cache["kp"], cache["kd"],
                    cache["pos"], cache["vel"], cache["torque"],
                )
            elif mode == "servo_pos":
                can_id, data = self._proto.pack_servo_pos_control(
                    node_id, cache["pos"], cache["vel"],
                    cache["current_limit"], cache["ret_type"],
                )
            elif mode == "servo_vel":
                can_id, data = self._proto.pack_servo_vel_control(
                    node_id, cache["vel"],
                    cache["current_limit"], cache["ret_type"],
                )
            elif mode == "current_torque":
                can_id, data = self._proto.pack_current_torque_control(
                    node_id, cache["value"],
                    cache["ctrl_state"], cache["ret_type"],
                )
            else:
                return
            self._adapter.send_frame(can_id, data, is_ext=False)
        except Exception as e:
            self.error_occurred.emit(f"周期发送异常: {e}")

    # ==================== 控制指令 ====================

    def send_force_pos(self, node_id: int, kp, kd, pos, vel, torque) -> bool:
        """力位混控"""
        self.set_control_force_pos(node_id, kp, kd, pos, vel, torque)
        can_id, data = self._proto.pack_force_pos_control(
            node_id, kp, kd, pos, vel, torque
        )
        return self._adapter.send_frame(can_id, data, is_ext=False)

    def send_servo_pos(self, node_id, pos, vel, current_limit, ret_type=0) -> bool:
        """伺服位置控制"""
        can_id, data = self._proto.pack_servo_pos_control(
            node_id, pos, vel, current_limit, ret_type
        )
        return self._adapter.send_frame(can_id, data, is_ext=False)

    def send_servo_vel(self, node_id, vel, current_limit, ret_type=0) -> bool:
        """伺服速度控制"""
        can_id, data = self._proto.pack_servo_vel_control(
            node_id, vel, current_limit, ret_type
        )
        return self._adapter.send_frame(can_id, data, is_ext=False)

    def send_current_torque(self, node_id, value, ctrl_state=0, ret_type=0) -> bool:
        """电流/力矩控制"""
        can_id, data = self._proto.pack_current_torque_control(
            node_id, value, ctrl_state, ret_type
        )
        return self._adapter.send_frame(can_id, data, is_ext=False)

    def send_disable(self, node_id, ctrl_state=0, ret_type=0) -> bool:
        """失能"""
        can_id, data = self._proto.pack_disable(node_id, ctrl_state, ret_type)
        return self._adapter.send_frame(can_id, data, is_ext=False)

    def send_config_accel(self, node_id, accel, ret_type=1) -> bool:
        """配置加速度"""
        can_id, data = self._proto.pack_config_accel(node_id, accel, ret_type)
        return self._adapter.send_frame(can_id, data, is_ext=False)

    def send_query(self, node_id, query_code) -> bool:
        """参数查询"""
        can_id, data = self._proto.pack_query(node_id, query_code)
        return self._adapter.send_frame(can_id, data, is_ext=False)

    # ==================== 接收与分发 ====================

    def _on_frame_received(self, msg):
        """驱动层收到帧后回调，解析并分发"""
        can_id = self._extract_can_id(msg)
        data = self._extract_data(msg)
        if can_id is None or data is None:
            return

        parsed = self._proto.parse_frame(can_id, data)

        # 配置/查询帧
        if parsed.get("type") == "config_query":
            self._handle_config_query(parsed)
            return

        # 控制反馈帧
        node_id = parsed.get("node_id")
        if node_id is None:
            return

        fb_type = parsed.get("fb_type")
        if fb_type in (1, 2, 3, 4):
            self._update_state_from_feedback(node_id, parsed)
        elif fb_type == 4:
            self.config_result.emit(node_id, "config", parsed.get("success", False))
        elif fb_type == 5:
            self._handle_query_result(node_id, parsed)

    def _update_state_from_feedback(self, node_id: int, parsed: dict):
        """用反馈报文更新状态缓存并发出信号"""
        state = self._states.get(node_id)
        if state is None:
            state = MotorState(node_id)
            self._states[node_id] = state

        if "pos" in parsed:
            state.pos = parsed["pos"]
        if "vel" in parsed:
            state.vel = parsed["vel"]
        if "current" in parsed:
            state.current = parsed["current"]
        if "motor_temperature" in parsed:
            state.motor_temp = parsed["motor_temperature"]
        if "mos_temperature" in parsed:
            state.mos_temp = parsed["mos_temperature"]
        if "error_code" in parsed:
            state.error_code = parsed["error_code"]
            state.error_name = parsed.get("error_name", "")

        state.online = True
        import time
        state.last_update = time.time()
        self.state_updated.emit(node_id, state)

    def _handle_config_query(self, parsed: dict):
        """处理配置/查询返回帧"""
        direction = parsed.get("direction")
        sub_cmd = parsed.get("sub_cmd")
        node_id = parsed.get("node_id")

        if direction == 0x01:  # 电机返回
            if sub_cmd == 0x03:
                self.config_result.emit(node_id, "零点设置", parsed.get("success", False))
            elif sub_cmd == 0x04:
                self.config_result.emit(node_id, "ID 设置", parsed.get("success", False))
            elif sub_cmd == 0x05:
                self.config_result.emit(node_id, "ID 重置", parsed.get("success", False))
            elif sub_cmd == 0x82:
                queried = parsed.get("queried_node_id")
                self.query_result.emit(node_id, 0x82, queried)

    def _handle_query_result(self, node_id: int, parsed: dict):
        """处理查询指令返回报文 5"""
        query_code = parsed.get("query_code")
        if query_code == 1:
            self.query_result.emit(node_id, query_code, parsed.get("pos"))
        elif query_code == 2:
            self.query_result.emit(node_id, query_code, parsed.get("vel"))
        elif query_code == 3:
            self.query_result.emit(node_id, query_code, parsed.get("current"))
        elif query_code == 4:
            self.query_result.emit(node_id, query_code, parsed.get("accel"))

    # ==================== 工具 ====================

    @staticmethod
    def _extract_can_id(msg) -> int | None:
        """从 ZLG 帧对象中提取 CAN ID"""
        try:
            return int(msg.frame.can_id)
        except Exception:
            return None

    @staticmethod
    def _extract_data(msg) -> bytes | None:
        """从 ZLG 帧对象中提取数据字节"""
        try:
            frame = msg.frame
            length = getattr(frame, "can_dlc", None) or getattr(frame, "len", 0)
            return bytes(frame.data[:length])
        except Exception:
            return None

    def _on_error(self, msg: str):
        self.log_message.emit(f"[驱动错误] {msg}")