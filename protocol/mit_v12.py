# protocol/mit_v12.py
"""MIT 通讯协议 V1.2 协议层：打包/解析 CAN 帧，纯数据转换，不依赖任何项目内模块"""

import struct

# ==================== 常量 ====================

# --- 配置/查询报文固定 ID ---
MIT_CONFIG_QUERY_ID = 0x7FF

# --- 控制报文 ID 偏移 ---
MIT_CTRL_TX_OFFSET = 0x600   # 发送: 0x600 + 节点ID
MIT_CTRL_RX_OFFSET = 0x700   # 返回: 0x700 + 节点ID

# --- 电机模式定义（Byte0 高 3 位）---
MIT_MODE_FORCE_POS   = 0x00  # 力位混控模式
MIT_MODE_SERVO_POS   = 0x01  # 伺服位置控制模式
MIT_MODE_SERVO_VEL   = 0x02  # 伺服速度控制模式
MIT_MODE_CURRENT     = 0x03  # 电流、力矩控制模式
MIT_MODE_DISABLE     = 0x04  # 失能指令
MIT_MODE_CONFIG      = 0x06  # 电机控制参数配置指令
MIT_MODE_QUERY       = 0x07  # 电机控制参数查询指令

# --- 配置/查询指令子代码 ---
MIT_CFG_ZERO_SET     = 0x03  # 零点设置
MIT_CFG_ID_SET       = 0x04  # ID 设置
MIT_CFG_ID_RESET     = 0x05  # ID 重置
MIT_CFG_QUERY_CAN_ID = 0x82  # 查询 CAN 通信 ID

# --- 查询代码 ---
MIT_QUERY_POS        = 1
MIT_QUERY_VEL        = 2
MIT_QUERY_CURRENT    = 3
MIT_QUERY_ACCEL      = 4

# --- 返回值类型 ---
MIT_RET_NONE         = 0
MIT_RET_TYPE_1       = 1
MIT_RET_TYPE_2       = 2
MIT_RET_TYPE_3       = 3

# --- 反馈报文类型（Byte0 高 3 位）---
MIT_FB_TYPE_1        = 0x01
MIT_FB_TYPE_2        = 0x02
MIT_FB_TYPE_3        = 0x03
MIT_FB_TYPE_4        = 0x04
MIT_FB_TYPE_5        = 0x05

# ==================== 物理量映射 ====================

# 力位混控模式
MIT_FORCE_POS_KP_MAX     = 2000.0
MIT_FORCE_POS_KD_MAX     = 500.0
MIT_FORCE_POS_POS_MAX    = 12.5      # rad
MIT_FORCE_POS_VEL_MAX    = 12.56     # rad/s
MIT_FORCE_POS_TORQUE_MAX = 450.0     # Nm

# 伺服位置控制模式
MIT_SERVO_POS_VEL_MAX    = 3276.7    # rpm
MIT_SERVO_POS_CUR_MAX    = 409.5     # A

# 伺服速度控制模式
MIT_SERVO_VEL_CUR_MAX    = 6553.5    # A

# 电流/力矩控制模式
MIT_CURRENT_MAX          = 327.68    # A / Nm

# 参数配置
MIT_CFG_ACCEL_MAX        = 20.0      # rad/s

# 反馈报文 1
MIT_FB1_POS_MAX          = 12.5      # rad
MIT_FB1_VEL_MAX          = 12.56     # rad/s
MIT_FB1_CUR_MAX          = 150.0     # A

# ==================== 错误码定义 ====================

MIT_ERROR_TABLE = {
    0:  "无错误",
    1:  "电机过热",
    2:  "硬件短路保护",
    3:  "欠压",
    4:  "电机编码器错误",
    6:  "过压",
    8:  "电机过载",
    9:  "驱动器过温保护",
    10: "超过最大速度",
    11: "跟随误差过大",
    12: "驱动器累计热量过载",
    13: "驱动器峰值电流过载",
    31: "其他",
}


class MitV12Protocol:
    """MIT 通讯协议 V1.2 封装：CAN ID 计算、控制指令打包、配置/查询打包、帧解析"""

    # ==================== CAN ID ====================

    @staticmethod
    def make_ctrl_tx_id(node_id: int) -> int:
        return MIT_CTRL_TX_OFFSET + (node_id & 0x7F)

    @staticmethod
    def make_ctrl_rx_id(node_id: int) -> int:
        return MIT_CTRL_RX_OFFSET + (node_id & 0x7F)

    @staticmethod
    def parse_ctrl_rx_id(can_id: int) -> int:
        return can_id - MIT_CTRL_RX_OFFSET

    # ==================== 配置/查询指令（ID 固定 0x7FF）====================

    @classmethod
    def pack_zero_set(cls, node_id: int) -> tuple:
        data = bytes([
            (node_id >> 8) & 0xFF,
            node_id & 0xFF,
            0x00,
            MIT_CFG_ZERO_SET,
        ])
        return MIT_CONFIG_QUERY_ID, data

    @classmethod
    def pack_id_set(cls, node_id: int, new_node_id: int) -> tuple:
        data = bytes([
            (node_id >> 8) & 0xFF,
            node_id & 0xFF,
            0x00,
            MIT_CFG_ID_SET,
            (new_node_id >> 8) & 0xFF,
            new_node_id & 0xFF,
        ])
        return MIT_CONFIG_QUERY_ID, data

    @classmethod
    def pack_id_reset(cls) -> tuple:
        data = bytes([0x7F, 0x7F, 0x00, MIT_CFG_ID_RESET, 0x7F, 0x7F])
        return MIT_CONFIG_QUERY_ID, data

    @classmethod
    def pack_query_can_id(cls) -> tuple:
        data = bytes([0xFF, 0xFF, 0x00, MIT_CFG_QUERY_CAN_ID])
        return MIT_CONFIG_QUERY_ID, data

    # ==================== 控制指令（ID: 0x600 + 节点ID）====================

    # --- 4.1 力位混控模式指令 ---
    @classmethod
    def pack_force_pos_control(cls, node_id: int, kp: float, kd: float,
                               pos: float, vel: float, torque: float) -> tuple:
        can_id = cls.make_ctrl_tx_id(node_id)

        kp_int = int(kp * 4095 / MIT_FORCE_POS_KP_MAX)
        kd_int = int(kd * 511 / MIT_FORCE_POS_KD_MAX)
        pos_int = int((pos + MIT_FORCE_POS_POS_MAX) * 65535 / (MIT_FORCE_POS_POS_MAX * 2))
        vel_int = int((vel + MIT_FORCE_POS_VEL_MAX) * 4095 / (MIT_FORCE_POS_VEL_MAX * 2))
        torque_int = int((torque + MIT_FORCE_POS_TORQUE_MAX) * 4095 / (MIT_FORCE_POS_TORQUE_MAX * 2))

        kp_int = max(0, min(4095, kp_int))
        kd_int = max(0, min(511, kd_int))
        pos_int = max(0, min(65535, pos_int))
        vel_int = max(0, min(4095, vel_int))
        torque_int = max(0, min(4095, torque_int))

        data = bytes([
            (MIT_MODE_FORCE_POS << 5) | ((kp_int >> 7) & 0x1F),
            ((kp_int & 0x7F) << 1) | ((kd_int >> 8) & 0x01),
            kd_int & 0xFF,
            (pos_int >> 8) & 0xFF,
            pos_int & 0xFF,
            (vel_int >> 4) & 0xFF,
            ((vel_int & 0x0F) << 4) | ((torque_int >> 8) & 0x0F),
            torque_int & 0xFF,
        ])
        return can_id, data

    # --- 4.2 伺服位置控制模式指令 ---
    @classmethod
    def pack_servo_pos_control(cls, node_id: int, pos: float, vel: int,
                            current_limit: int, ret_type: int = 0) -> tuple:
        can_id = cls.make_ctrl_tx_id(node_id)

        vel = max(0, min(32767, int(vel)))
        current_limit = max(0, min(4095, int(current_limit)))
        ret_type = max(0, min(3, int(ret_type)))

        # 目标位置 float32 大端
        pos_int = int.from_bytes(struct.pack('>f', pos), 'big')

        data = bytes([
            # Byte0: [7:5]模式, [4:0]pos 高 5 位
            (MIT_MODE_SERVO_POS << 5) | ((pos_int >> 27) & 0x1F),
            # Byte1: pos 的 [26:19]
            (pos_int >> 19) & 0xFF,
            # Byte2: pos 的 [18:11]
            (pos_int >> 11) & 0xFF,
            # Byte3: pos 的 [10:3]
            (pos_int >> 3) & 0xFF,
            # Byte4: [7:5]pos 低 3 位, [4:0]vel 高 5 位
            ((pos_int & 0x07) << 5) | ((vel >> 10) & 0x1F),
            # Byte5: vel 的 [9:2]
            (vel >> 2) & 0xFF,
            # Byte6: [7:6]vel 低 2 位, [5:0]current_limit 高 6 位
            ((vel & 0x03) << 6) | ((current_limit >> 6) & 0x3F),
            # Byte7: [7:2]current_limit 低 6 位, [1:0]ret_type
            ((current_limit & 0x3F) << 2) | (ret_type & 0x03),
        ])
        return can_id, data

    # --- 4.3 伺服速度控制模式指令 ---
    @classmethod
    def pack_servo_vel_control(cls, node_id: int, vel: float,
                               current_limit: int, ret_type: int = 0) -> tuple:
        can_id = cls.make_ctrl_tx_id(node_id)

        current_limit = max(0, min(65535, int(current_limit)))
        ret_type = max(0, min(3, int(ret_type)))

        data = bytes([
            (MIT_MODE_SERVO_VEL << 5) | ((0 & 0x07) << 2) | (ret_type & 0x03),
            *struct.pack('>f', vel),          # 大端
            (current_limit >> 8) & 0xFF,
            current_limit & 0xFF,
        ])
        return can_id, data

    # --- 4.4 电流、力矩控制模式指令 ---
    @classmethod
    def pack_current_torque_control(cls, node_id: int, value: int,
                                    ctrl_state: int = 0, ret_type: int = 0) -> tuple:
        can_id = cls.make_ctrl_tx_id(node_id)

        ctrl_state = max(0, min(7, int(ctrl_state)))
        ret_type = max(0, min(3, int(ret_type)))
        value = max(-32768, min(32767, int(value)))

        data = bytes([
            (MIT_MODE_CURRENT << 5) | (ctrl_state << 2) | ret_type,
            (value >> 8) & 0xFF,
            value & 0xFF,
        ])
        return can_id, data

    # --- 4.5 失能指令 ---
    @classmethod
    def pack_disable(cls, node_id: int, ctrl_state: int = 0,
                     ret_type: int = 0) -> tuple:
        can_id = cls.make_ctrl_tx_id(node_id)

        ctrl_state = max(0, min(7, int(ctrl_state)))
        ret_type = max(0, min(3, int(ret_type)))

        data = bytes([
            (MIT_MODE_DISABLE << 5) | (ctrl_state << 2) | ret_type,
        ])
        return can_id, data

    # --- 4.6 电机控制参数配置指令 ---
    @classmethod
    def pack_config_accel(cls, node_id: int, accel: int,
                          ret_type: int = 1) -> tuple:
        can_id = cls.make_ctrl_tx_id(node_id)

        ret_type = max(0, min(3, int(ret_type)))
        accel = max(0, min(2000, int(accel)))

        data = bytes([
            (MIT_MODE_CONFIG << 5) | ((0 & 0x07) << 2) | ret_type,
            0x01,
            (accel >> 8) & 0xFF,
            accel & 0xFF,
        ])
        return can_id, data

    # --- 4.7 电机控制参数查询指令 ---
    @classmethod
    def pack_query(cls, node_id: int, query_code: int) -> tuple:
        can_id = cls.make_ctrl_tx_id(node_id)

        query_code = max(0, min(8, int(query_code)))

        data = bytes([
            (MIT_MODE_QUERY << 5) | 0x00,
            query_code & 0xFF,
        ])
        return can_id, data

    # ==================== 帧解析 ====================

    @classmethod
    def parse_frame(cls, can_id: int, data: bytes) -> dict:
        if can_id == MIT_CONFIG_QUERY_ID:
            return cls._parse_config_query_frame(data)
        elif MIT_CTRL_RX_OFFSET <= can_id <= MIT_CTRL_RX_OFFSET + 0x7F:
            return cls._parse_ctrl_feedback_frame(can_id, data)
        else:
            return {"can_id": can_id, "raw": data}

    # --- 配置/查询帧解析 ---

    @classmethod
    def _parse_config_query_frame(cls, data: bytes) -> dict:
        if len(data) < 4:
            return {"type": "config_query", "raw": data}

        node_id = (data[0] << 8) | data[1]
        direction = data[2]
        sub_cmd = data[3]

        result = {
            "type": "config_query",
            "node_id": node_id,
            "direction": direction,
            "sub_cmd": sub_cmd,
            "raw": data,
        }

        if direction == 0x00:
            if sub_cmd == MIT_CFG_ID_SET and len(data) >= 6:
                result["new_node_id"] = (data[4] << 8) | data[5]
        elif direction == 0x01:
            if sub_cmd == MIT_CFG_ZERO_SET:
                result["success"] = (len(data) >= 4 and data[3] == 0x03)
            elif sub_cmd == MIT_CFG_ID_SET:
                result["success"] = (len(data) >= 4 and data[3] == 0x04)
            elif sub_cmd == MIT_CFG_ID_RESET:
                result["success"] = (len(data) >= 6 and data[3] == 0x05 and data[4] == 0x7F and data[5] == 0x7F)
            elif sub_cmd == MIT_CFG_QUERY_CAN_ID:
                if len(data) >= 5:
                    result["queried_node_id"] = (data[3] << 8) | data[4]
                    result["success"] = True
                else:
                    result["success"] = False
        return result

    # --- 控制反馈帧解析 ---

    @classmethod
    def _parse_ctrl_feedback_frame(cls, can_id: int, data: bytes) -> dict:
        node_id = cls.parse_ctrl_rx_id(can_id)
        if len(data) < 1:
            return {"can_id": can_id, "node_id": node_id, "raw": data}

        fb_type = (data[0] >> 5) & 0x07

        if fb_type == MIT_FB_TYPE_1:
            return cls._parse_fb_type_1(node_id, data)
        elif fb_type == MIT_FB_TYPE_2:
            return cls._parse_fb_type_2(node_id, data)
        elif fb_type == MIT_FB_TYPE_3:
            return cls._parse_fb_type_3(node_id, data)
        elif fb_type == MIT_FB_TYPE_4:
            return cls._parse_fb_type_4(node_id, data)
        elif fb_type == MIT_FB_TYPE_5:
            return cls._parse_fb_type_5(node_id, data)
        else:
            return {"can_id": can_id, "node_id": node_id, "fb_type": fb_type, "raw": data}

    @staticmethod
    def _parse_error_info(byte0: int) -> dict:
        error_code = byte0 & 0x1F
        return {
            "error_code": error_code,
            "error_name": MIT_ERROR_TABLE.get(error_code, "未知错误"),
        }

    @classmethod
    def _parse_fb_type_1(cls, node_id: int, data: bytes) -> dict:
        pos_int = (data[1] << 8) | data[2]
        vel_int = (data[3] << 4) | ((data[4] >> 4) & 0x0F)
        cur_int = ((data[4] & 0x0F) << 8) | data[5]
        motor_temp = data[6]
        mos_temp = data[7]

        pos = pos_int * (MIT_FB1_POS_MAX * 2) / 65535 - MIT_FB1_POS_MAX
        vel = vel_int * (MIT_FB1_VEL_MAX * 2) / 4095 - MIT_FB1_VEL_MAX
        cur = cur_int * (MIT_FB1_CUR_MAX * 2) / 4095 - MIT_FB1_CUR_MAX

        return {
            "can_id": cls.make_ctrl_rx_id(node_id),
            "node_id": node_id,
            "fb_type": MIT_FB_TYPE_1,
            **cls._parse_error_info(data[0]),
            "pos": pos,
            "vel": vel,
            "current": cur,
            "motor_temperature": motor_temp - 50,
            "mos_temperature": mos_temp - 50,
        }

    @classmethod
    def _parse_fb_type_2(cls, node_id: int, data: bytes) -> dict:
        # 大端 float32
        pos = struct.unpack_from('>f', data, 1)[0]
        cur = struct.unpack_from('>h', data, 5)[0]
        motor_temp = data[7]

        return {
            "can_id": cls.make_ctrl_rx_id(node_id),
            "node_id": node_id,
            "fb_type": MIT_FB_TYPE_2,
            **cls._parse_error_info(data[0]),
            "pos": pos,
            "current": cur / 100.0,
            "motor_temperature": motor_temp - 50,
        }

    @classmethod
    def _parse_fb_type_3(cls, node_id: int, data: bytes) -> dict:
        # 大端 float32
        vel = struct.unpack_from('>f', data, 1)[0]
        cur = struct.unpack_from('>h', data, 5)[0]
        motor_temp = data[7]

        return {
            "can_id": cls.make_ctrl_rx_id(node_id),
            "node_id": node_id,
            "fb_type": MIT_FB_TYPE_3,
            **cls._parse_error_info(data[0]),
            "vel": vel,
            "current": cur / 100.0,
            "motor_temperature": motor_temp - 50,
        }

    @classmethod
    def _parse_fb_type_4(cls, node_id: int, data: bytes) -> dict:
        return {
            "can_id": cls.make_ctrl_rx_id(node_id),
            "node_id": node_id,
            "fb_type": MIT_FB_TYPE_4,
            **cls._parse_error_info(data[0]),
            "config_code": data[1],
            "config_status": data[2],
            "success": data[2] == 1,
        }

    @classmethod
    def _parse_fb_type_5(cls, node_id: int, data: bytes) -> dict:
        query_code = data[1]
        result = {
            "can_id": cls.make_ctrl_rx_id(node_id),
            "node_id": node_id,
            "fb_type": MIT_FB_TYPE_5,
            **cls._parse_error_info(data[0]),
            "query_code": query_code,
        }

        if query_code in (MIT_QUERY_POS, MIT_QUERY_VEL, MIT_QUERY_CURRENT):
            if len(data) >= 6:
                # 大端 float32
                value = struct.unpack_from('>f', data, 2)[0]
                key = {MIT_QUERY_POS: "pos", MIT_QUERY_VEL: "vel", MIT_QUERY_CURRENT: "current"}[query_code]
                result[key] = value
        elif query_code == MIT_QUERY_ACCEL:
            if len(data) >= 4:
                result["accel"] = struct.unpack_from('>H', data, 2)[0]
        return result