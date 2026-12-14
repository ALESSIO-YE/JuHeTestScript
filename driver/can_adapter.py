# driver/can_adapter.py
import os
import json
import threading
import time
from ctypes import c_int

from PySide6.QtCore import QObject, Signal

from resources.zlgcan import (
    ZCAN,
    ZCAN_TYPE_CAN,
    ZCAN_TYPE_CANFD,
    ZCAN_STATUS_OK,
    ZCAN_STATUS_ERR,
    INVALID_DEVICE_HANDLE,
    INVALID_CHANNEL_HANDLE,
    ZCAN_CHANNEL_INIT_CONFIG,
    ZCAN_Transmit_Data,
    ZCAN_TransmitFD_Data,
    ZCAN_Receive_Data,
    ZCAN_ReceiveFD_Data,
)

MAX_RCV_NUM = 10


class CanAdapter(QObject):
    """ZLG CAN 驱动适配层，封装设备生命周期、收发线程、Qt 信号"""

    # --- 信号 ---
    frame_received = Signal(object)
    frame_sent = Signal(object)    # 发送帧通知
    error_occurred = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._zcan = ZCAN()
        self._dev_handle = INVALID_DEVICE_HANDLE
        self._chn_handle = INVALID_CHANNEL_HANDLE
        self._is_open = False
        self._is_started = False

        self._dev_info = {}
        self._cur_dev_info = {}
        self._is_canfd = False
        self._use_brs = False

        # 接收线程
        self._thread = None
        self._terminated = False
        self._lock = threading.RLock()
    
    # ==================== 设备信息 ====================

    def load_device_info(self, json_path: str) -> bool:
        """加载 dev_info.json，成功返回 True"""    
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                self._dev_info = json.load(f)
            return True
        except Exception as e:
            self.error_occurred.emit(f"加载设备信息失败: {e}")
            return False

    def get_device_list(self) -> list:
        """返回可用设备名称列表"""
        return list(self._dev_info.keys())

    def get_device_channels(self, dev_name: str) -> int:
        """返回指定设备的通道数"""
        if dev_name in self._dev_info:
            return self._dev_info[dev_name].get("chn_num", 1)
        return 0

    def get_device_baudrates(self, dev_name: str) -> list:
        """返回指定设备的仲裁域波特率选项列表"""
        if dev_name in self._dev_info:
            chn_info = self._dev_info[dev_name].get("chn_info", {})
            return list(chn_info.get("baudrate", {}).keys())
        return []

    def get_device_data_baudrates(self, dev_name: str) -> list:
        """返回指定设备的数据域波特率选项列表（仅 CAN FD 设备有效）"""
        if dev_name in self._dev_info:
            chn_info = self._dev_info[dev_name].get("chn_info", {})
            return list(chn_info.get("data_baudrate", {}).keys())
        return []

    def get_device_baudrate_value(self, dev_name: str, display_name: str) -> str:
        """根据显示名（如"250K"）获取实际波特率值（如"250000"）"""
        if dev_name in self._dev_info:
            chn_info = self._dev_info[dev_name].get("chn_info", {})
            return str(chn_info.get("baudrate", {}).get(display_name, "250000"))
        return "250000"

    def get_device_data_baudrate_value(self, dev_name: str, display_name: str) -> str:
        """根据显示名获取数据域波特率实际值"""
        if dev_name in self._dev_info:
            chn_info = self._dev_info[dev_name].get("chn_info", {})
            return str(chn_info.get("data_baudrate", {}).get(display_name, "1000000"))
        return "1000000"
    
    def is_device_canfd(self, dev_name: str) -> bool:
        """判断设备是否支持 CAN FD"""
        if dev_name in self._dev_info:
            chn_info = self._dev_info[dev_name].get("chn_info", {})
            return chn_info.get("is_canfd", False)
        return False

    def is_device_res_support(self, dev_name: str) -> bool:
        """判断设备是否支持终端电阻配置"""
        if dev_name in self._dev_info:
            chn_info = self._dev_info[dev_name].get("chn_info", {})
            return chn_info.get("sf_res", False)
        return False

    # ==================== 设备生命周期 ====================

    def open_device(self, dev_name: str, dev_idx: int) -> bool:
        """打开设备，成功返回 True"""
        if dev_name not in self._dev_info:
            self.error_occurred.emit(f"未知设备类型: {dev_name}")
            return False

        self._cur_dev_info = self._dev_info[dev_name]
        dev_type = self._cur_dev_info["dev_type"]
        self._is_canfd = self._cur_dev_info.get("chn_info", {}).get("is_canfd", False)

        self._dev_handle = self._zcan.OpenDevice(dev_type, dev_idx, 0)
        if self._dev_handle == INVALID_DEVICE_HANDLE:
            self.error_occurred.emit("打开设备失败！")
            return False

        self._is_open = True
        return True

    def close_device(self) -> bool:
        """关闭设备，成功返回 True"""
        if not self._is_open:
            return True

        if self._is_started:
            self.stop_channel()

        ret = self._zcan.CloseDevice(self._dev_handle)
        self._dev_handle = INVALID_DEVICE_HANDLE
        self._is_open = False
        return ret == ZCAN_STATUS_OK

    def is_open(self) -> bool:
        return self._is_open

    # ==================== 通道生命周期 ====================

    def init_channel(
        self,
        chn_idx: int = 0,
        can_type: str = "canfd",
        frame_type: str = "standard",
        abit_baud: str = "250000",
        dbit_baud: str = "1000000",
        use_brs: bool = True,
        custom_baudrate: str = None,
    ) -> bool:
        """
        初始化 CAN 通道。
        can_type: "can" 或 "canfd"
        frame_type: "standard" 或 "extended"（扩展帧）
        abit_baud: 仲裁域波特率字符串值，如 "250000"
        dbit_baud: 数据域波特率字符串值（仅 CAN FD 使用）
        """
        self._is_canfd = (can_type == "canfd")
        self._is_ext = (frame_type == "extended")
        self._use_brs = use_brs if self._is_canfd else False

        if not self._is_open:
            self.error_occurred.emit("设备未打开，无法初始化通道！")
            return False

        # --- ZCAN_SetValue 配置波特率 ---
        if can_type == "canfd":
            self._zcan.ZCAN_SetValue(
                self._dev_handle,
                f"{chn_idx}/canfd_standard",
                "0",  # 0 = CAN FD
            )
            if custom_baudrate:
                self._zcan.ZCAN_SetValue(
                    self._dev_handle,
                    f"{chn_idx}/baud_rate_custom",
                    custom_baudrate,
                )
            else:
                self._zcan.ZCAN_SetValue(
                    self._dev_handle,
                    f"{chn_idx}/canfd_abit_baud_rate",
                    str(abit_baud),
                )
                self._zcan.ZCAN_SetValue(
                    self._dev_handle,
                    f"{chn_idx}/canfd_dbit_baud_rate",
                    str(dbit_baud),
                )  
        else:
            self._zcan.ZCAN_SetValue(
                self._dev_handle,
                f"{chn_idx}/canfd_standard",
                "1",  # 1 = 标准 CAN
            )
            self._zcan.ZCAN_SetValue(
                self._dev_handle,
                f"{chn_idx}/canfd_abit_baud_rate",
                str(abit_baud),
            )

        # 清除滤波
        self._zcan.ZCAN_SetValue(
            self._dev_handle,
            f"{chn_idx}/filter_clear",
            "0",
        )

        # --- InitCAN ---
        chn_cfg = ZCAN_CHANNEL_INIT_CONFIG()
        if can_type == "canfd":
            chn_cfg.can_type = ZCAN_TYPE_CANFD
            chn_cfg.config.canfd.filter = 0
            chn_cfg.config.canfd.acc_code = 0
            chn_cfg.config.canfd.acc_mask = 0xFFFFFFFF
            chn_cfg.config.canfd.mode = 0
        else:
            chn_cfg.can_type = ZCAN_TYPE_CAN
            chn_cfg.config.can.filter = 0
            chn_cfg.config.can.acc_code = 0
            chn_cfg.config.can.acc_mask = 0xFFFFFFFF
            chn_cfg.config.can.mode = 0

        self._chn_handle = self._zcan.InitCAN(self._dev_handle, chn_idx, chn_cfg)
        if self._chn_handle == INVALID_CHANNEL_HANDLE:
            self.error_occurred.emit("初始化通道失败！")
            return False

        return True

    def is_canfd_channel(self) -> bool:
        """当前通道是否为 CANFD"""
        return self._is_canfd

    def is_brs_enabled(self) -> bool:
        """当前通道是否启用加速帧"""
        return self._use_brs
    
    def start_channel(self) -> bool:
        """启动 CAN 通信（开始接收线程）"""
        if self._chn_handle == INVALID_CHANNEL_HANDLE:
            self.error_occurred.emit("通道未初始化，无法启动！")
            return False

        ret = self._zcan.StartCAN(self._chn_handle)
        if ret != ZCAN_STATUS_OK:
            self.error_occurred.emit("启动通道失败！")
            return False

        # 启动接收线程
        self._terminated = False
        self._thread = threading.Thread(target=self._recv_thread, daemon=True)
        self._thread.start()

        self._is_started = True
        return True

    def stop_channel(self) -> bool:
        """停止 CAN 通信（停止接收线程，复位通道）"""
        if not self._is_started:
            return True

        # 停止接收线程
        self._terminated = True
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

        self._zcan.ResetCAN(self._chn_handle)
        self._chn_handle = INVALID_CHANNEL_HANDLE
        self._is_started = False
        return True

    def is_started(self) -> bool:
        return self._is_started

    # ==================== 发送 ====================

    def send_frame(
        self,
        can_id: int,
        data: bytes,
        is_ext: bool = False,
        is_fd: bool = False,
        brs: bool = False,
    ) -> bool:
        """发送单帧 CAN/CAN FD 数据，成功返回 True"""
        if not self._is_started:
            self.error_occurred.emit("通道未启动，无法发送！")
            return False

        is_fd = self._is_canfd
        is_ext = self._is_ext
        brs = self._use_brs if is_fd else False
        try:
            data_len = len(data)
            if is_fd:
                msg = ZCAN_TransmitFD_Data()
                msg.transmit_type = 0
                msg.frame.eff = 1 if is_ext else 0
                msg.frame.rtr = 0
                msg.frame.brs = 1 if brs else 0
                msg.frame.can_id = can_id
                msg.frame.len = data_len
                for i, b in enumerate(data):
                    if i < 64:
                        msg.frame.data[i] = b
                ret = self._zcan.TransmitFD(self._chn_handle, msg, 1)
            else:
                msg = ZCAN_Transmit_Data()
                msg.transmit_type = 0
                msg.frame.eff = 1 if is_ext else 0
                msg.frame.rtr = 0
                msg.frame.can_id = can_id
                msg.frame.can_dlc = data_len
                for i, b in enumerate(data):
                    if i < 8:
                        msg.frame.data[i] = b
                ret = self._zcan.Transmit(self._chn_handle, msg, 1)

            if ret != 1:
                self.error_occurred.emit(f"发送失败: CAN ID=0x{can_id:X}, ret={ret}")
                return False
            
            # 通知监视窗口
            self.frame_sent.emit(msg)
            return True
        except Exception as e:
            self.error_occurred.emit(f"发送异常: CAN ID=0x{can_id:X}, {e}")
            return False

    # ==================== 接收线程 ====================

    def _recv_thread(self):
        """内部接收线程，轮询 CAN/CAN FD 帧并通过信号发出"""
        while not self._terminated:
            try:
                can_num = self._zcan.GetReceiveNum(self._chn_handle, ZCAN_TYPE_CAN)
                canfd_num = self._zcan.GetReceiveNum(self._chn_handle, ZCAN_TYPE_CANFD)

                if not can_num and not canfd_num:
                    time.sleep(0.005)
                    continue

                # 接收 CAN 帧
                if can_num:
                    while can_num > 0 and not self._terminated:
                        read_cnt = min(can_num, MAX_RCV_NUM)
                        msgs, act_num = self._zcan.Receive(
                            self._chn_handle, read_cnt, MAX_RCV_NUM
                        )
                        if act_num:
                            with self._lock:
                                for i in range(act_num):
                                    self.frame_received.emit(msgs[i])
                        else:
                            break
                        can_num -= act_num

                # 接收 CAN FD 帧
                if canfd_num:
                    while canfd_num > 0 and not self._terminated:
                        read_cnt = min(canfd_num, MAX_RCV_NUM)
                        msgs, act_num = self._zcan.ReceiveFD(
                            self._chn_handle, read_cnt, MAX_RCV_NUM
                        )
                        if act_num:
                            with self._lock:
                                for i in range(act_num):
                                    self.frame_received.emit(msgs[i])
                        else:
                            break
                        canfd_num -= act_num

            except Exception as e:
                self.error_occurred.emit(f"接收线程异常: {e}")
                break