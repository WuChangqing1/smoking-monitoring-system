"""设备台账与监控点位。

设备数量与规格**全部取自原始验收报告**：
  - 激光雷达 3 台（重邮自研）：测距 0.1–40 m、精度 ±5 cm、刷新率最高 1000 Hz、IP65
  - 网络摄像机 15 台（海康 DS-2CD2242CX8-L）：400 万像素、H.265、IP67、25 fps
  - 另含 NVR / 显示器 / PoE 交换机 / 汇聚交换机（在系统设置页以台账形式展示）

监控点位 7 个（点位1~点位7），与原始资料一致：
  - 点位 1~3 同时具备雷达与摄像头 → 联合判断
  - 点位 4~7 仅具备摄像头      → 单独判断
"""

from __future__ import annotations

from app.config import settings

#: 18 台在线设备 = 3 雷达 + 15 摄像机
TOTAL_DEVICES = 18

POINT_LOCATIONS: dict[int, str] = {
    1: "制丝线 1 号输送段",
    2: "制丝线 2 号输送段",
    3: "制丝线 3 号输送段",
    4: "叶线输送段",
    5: "叶线提升段",
    6: "加料出口段",
    7: "贮叶柜入口段",
}

#: 具备激光雷达的点位（点位 1~3）
RADAR_POINTS: tuple[int, ...] = (1, 2, 3)

#: 主监控点：制丝线 2 号输送段
PRIMARY_POINT = 2

#: 机位编号 → 点位。
#:
#: 监控画面上的 "Camera NN" 标识与点位号是两套编号，不是同一个数字：
#: 主监控画面是 Camera 01（对应点位 2 / 制丝线 2 号输送段），
#: 因此不能直接用点位号生成 "Camera NN"，否则主画面会被标成 Camera 02。
#: 这里显式声明映射，保证设备名、监控点 code 与前端画面标识三处一致。
CAMERA_NUMBER: dict[int, int] = {2: 1, 1: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7}

#: 主监控画面的机位标识
PRIMARY_CAMERA = f"Camera {CAMERA_NUMBER[PRIMARY_POINT]:02d}"


#: 雷达点位 IP 基址：点位 2（主监控点）对应 192.168.1.198，与原始资料报警记录一致
_RADAR_IP_BASE = 196


def radar_device_id(position: int) -> str:
    return f"RAD-{position:02d}"


def radar_device_name(position: int) -> str:
    return f"制丝线 {position} 号工位雷达"


def radar_device_ip(position: int) -> str:
    return f"192.168.1.{_RADAR_IP_BASE + position}"


def device_of_position(position: int) -> tuple[str, str, str, str]:
    """按点位返回 (device_id, device_name, device_ip, location)。

    非雷达点位（4~7，仅摄像头）回退到最近具备雷达的点位，
    以保证对外给出的 device_id 始终是真实存在的设备编号。
    """
    if position not in RADAR_POINTS:
        position = RADAR_POINTS[0]
    return (
        radar_device_id(position),
        radar_device_name(position),
        radar_device_ip(position),
        POINT_LOCATIONS[position],
    )


def _radar_device(position: int, index: int) -> dict:
    # 点位 2（主监控点）对应 192.168.1.198 —— 与原始资料中的报警 IP 一致
    ip = radar_device_ip(position)
    return {
        "id": radar_device_id(position),
        "name": radar_device_name(position),
        "kind": "radar",
        "model": "重邮自研 ToF 激光雷达",
        "vendor": "重庆邮电大学",
        "ip": ip,
        "location": POINT_LOCATIONS[position],
        "point_id": f"P{position:02d}",
        "online": settings.field_connected,
        "spec": "测距 0.1–40 m · 精度 ±5 cm · 设备最高刷新率 1000 Hz · IP65",
        "radar": {
            "range": "0.1–40 m",
            "accuracy": "±5 cm",
            "max_refresh_hz": 1000,
            "protection": "IP65",
        },
        "camera": None,
    }


def _camera_device(position: int, index: int) -> dict:
    ip = f"192.168.1.{201 + index}"
    return {
        "id": f"CAM-{position:02d}",
        "name": f"制丝线 {position} 号工位摄像机" if position <= 3 else f"{POINT_LOCATIONS[position]}摄像机",
        "kind": "camera",
        "model": "DS-2CD2242CX8-L",
        "vendor": "海康威视",
        "ip": ip,
        "location": POINT_LOCATIONS[position],
        "point_id": f"P{position:02d}",
        "online": settings.field_connected,
        "spec": "400 万像素 · H.265 · IP67 · 25 fps · 最低照度 0.01 Lux",
        "radar": None,
        "camera": {
            "resolution": "400 万像素",
            "encoding": "H.265",
            "protection": "IP67",
            "fps": 25,
        },
    }


def build_devices() -> list[dict]:
    """构造 18 台设备的台账（3 雷达 + 15 摄像机）。"""
    devices: list[dict] = []

    for position in RADAR_POINTS:
        devices.append(_radar_device(position, index=position))

    # 15 台摄像机：每个点位 2 台，其中点位 1 再补 1 台，合计 15 台
    camera_index = 0
    camera_plan = {1: 3, 2: 2, 3: 2, 4: 2, 5: 2, 6: 2, 7: 2}
    for position in range(1, 8):
        for _ in range(camera_plan[position]):
            camera_index += 1
            devices.append(_camera_device(position, index=camera_index))

    return devices


#: 设备台账。
#:
#: 注意：``online`` 依赖现场接入状态，因此**不要**用它作为长期缓存 ——
#: 接口每次都调用 :func:`build_devices` 重新构建，保证在线状态是最新的。
DEVICES: list[dict] = build_devices()


def monitor_points() -> list[dict]:
    """监控点位列表。只有主监控点具备真实画面素材，其余为待切换占位。"""
    points: list[dict] = []
    for position in range(1, 8):
        has_radar = position in RADAR_POINTS
        points.append(
            {
                "id": f"P{position:02d}",
                "code": f"Camera {CAMERA_NUMBER[position]:02d}",
                "name": POINT_LOCATIONS[position],
                "position": position,
                "device_id": f"RAD-{position:02d}" if has_radar else f"CAM-{position:02d}",
                "device_ip": f"192.168.1.{196 + position}"
                if has_radar
                else f"192.168.1.{201 + position}",
                "has_radar": has_radar,
                "online": settings.field_connected,
                # 仅主监控点有画面；其余返回 None，前端显示"待切换"占位。
                # 用相对路径：平台既可挂在根路径也可挂在子路径（如 /smoking/），
                # 与前端 MonitorVideo 的固定替换约定保持一致。
                "stream": "videos/main-monitor.mp4" if position == PRIMARY_POINT else None,
            }
        )
    return points


def primary_point() -> dict:
    return next(p for p in monitor_points() if p["position"] == PRIMARY_POINT)
