"""正式提交版固定数据源（`submission_static` 模式）。

定位
----
当前提交环境**未接入烟厂现场真实硬件**，因此接口不应表现为
"数据正在实时产生和变化"。本模块提供一份**固定正常工况快照**：

  * 同一接口多次请求，核心遥测字段完全一致
  * 历史曲线是一组固定样本，页面运行再久也不向左滚动
  * 不推进工况、不生成报警、不使用随机数

数据口径
--------
**不另造一套数据**，直接复用展示版已验证的正常工况口径 ——
即以 `video_sync` 关键帧起点（t=0）为基准，也就是：

    雷达测距 0.721 m / 风险 18% / 覆盖率 0.30 / 输送速度 1.00 倍
    环境温度 23.6 ℃ / 湿度 54% / 设备负载正常 / 状态 normal
    视觉结果 正常输送 / 联合判断 正常

固定历史曲线的设计
------------------
曲线不能是一条机械直线（那不像真实监控数据），但也不能每次请求重新随机生成。
做法：用**确定性正弦叠加**生成固定序列，在模块导入时计算一次并缓存，
整个服务生命周期内保持不变。多次请求返回完全相同的一组数。

时间轴同样在导入时固定一次，不随 `datetime.now()` 平移 ——
否则图表仍会表现为实时滚动。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.config import settings

#: 固定快照的时间轴长度（样本数）。10 Hz 口径下相当于 12 秒窗口
SNAPSHOT_POINTS = 120

#: 采样间隔（秒），与资料口径 10 Hz 一致
SAMPLE_INTERVAL_SECONDS = 0.1

# ---------------------------------------------------------------------------
# 基准值（正常工况，与展示版 video_sync 起点一致）
# ---------------------------------------------------------------------------

BASELINE_DISTANCE = 0.721
BASELINE_RISK = 18.0
BASELINE_COVERAGE = 0.30
CONVEYOR_BASE_SPEED = 1.20
TEMP_BASE = 23.6
HUMIDITY_BASE = 54.0
EQUIPMENT_LOAD = 55.0
ALARM_THRESHOLD = 0.58

#: 主监控点（制丝线 2 号输送段）
#:
#: ``online`` 取自现场接入开关：未接入现场设备时点位不在线。
#: ``stream`` 指向固定监控图 —— 这是**画面素材**，不代表视频流已接入；
#: 前端据此显示监控图，但不会把它当成"已接入的实时画面"。
PRIMARY_POINT = {
    "id": "P02",
    "code": "Camera 01",
    "name": "制丝线 2 号输送段",
    "position": 2,
    "device_id": "RAD-02",
    "device_ip": "192.168.1.198",
    "has_radar": True,
    "online": settings.field_connected,
    "stream": "images/main-monitor-static.png",
}

#: 设备总数（3 雷达 + 15 摄像机），与验收资料一致
TOTAL_DEVICES = 18


@dataclass(frozen=True, slots=True)
class FixedSample:
    """固定历史曲线上的一个样本。

    ``ts`` 是**固定的相对时间戳**（相对于固定的时间轴基准，单位秒），
    不带任何"当前时间"成分，因此多次请求返回的数值与顺序完全一致。
    """

    ts: float
    label: str
    distance: float
    risk: float
    coverage: float
    conveyor_speed: float
    temperature: float
    humidity: float
    equipment_load: float

    def as_api(self) -> dict:
        """转成与 /api/realtime 样本一致的结构。"""
        return {
            "ts": self.ts,
            "label": self.label,
            "sim_state": STATE,
            "severity": 0.18,
            "radar_distance": self.distance,
            "radar_filtered": self.distance,
            "risk_index": self.risk,
            "vision_coverage": self.coverage,
            "vision_confidence": VISION_CONFIDENCE,
            "conveyor_speed": self.conveyor_speed,
            "temperature": self.temperature,
            "humidity": self.humidity,
        }


#: 固定工况状态
STATE = "normal"
STATE_TEXT = "正常"
RISK_LEVEL = "low"
RISK_LEVEL_TEXT = "低风险"
RISK_TREND = "stable"
RISK_TREND_TEXT = "稳定"
VISION_LABEL = "normal_conveying"
VISION_LABEL_TEXT = "正常输送"
VISION_CONFIDENCE = 0.97
FUSION_VERDICT = "normal"
FUSION_VERDICT_TEXT = "正常"


#: 固定的时间轴基准 —— 模块导入时确定一次，不随请求时间平移，
#: 否则趋势图仍会表现为实时滚动。
#: （必须在 _build_series 之前定义，序列标签依赖它）
FIXED_EPOCH: datetime = datetime(2026, 1, 1, 8, 0, 0)


def _wave(index: int, amplitude: float, period: float, phase: float) -> float:
    """确定性波动项：同一 index 永远得到同一个值，不使用随机数。"""
    return amplitude * math.sin(2.0 * math.pi * index / period + phase)


def _build_series() -> tuple[FixedSample, ...]:
    """生成固定历史序列。

    波动幅度刻意很小（雷达约 ±3 mm），呈现"设备在线、数据平稳"的观感，
    既不是一条直线，也看不出任何异常趋势。

    标签使用固定的时间轴（08:00:00 起），不随请求时间平移 ——
    否则趋势图仍会表现为实时滚动。
    """
    samples: list[FixedSample] = []
    for i in range(SNAPSHOT_POINTS):
        distance = BASELINE_DISTANCE + _wave(i, 0.0022, 37.0, 0.4) + _wave(i, 0.0011, 13.0, 1.9)
        risk = BASELINE_RISK + _wave(i, 1.6, 41.0, 0.9) + _wave(i, 0.7, 17.0, 2.6)
        coverage = BASELINE_COVERAGE + _wave(i, 0.012, 43.0, 1.2)
        conveyor_speed = CONVEYOR_BASE_SPEED + _wave(i, 0.008, 31.0, 0.2)
        temperature = TEMP_BASE + _wave(i, 0.12, 53.0, 0.7)
        humidity = HUMIDITY_BASE + _wave(i, 0.35, 47.0, 2.2)
        equipment_load = EQUIPMENT_LOAD + _wave(i, 1.1, 29.0, 1.4)
        samples.append(
            FixedSample(
                ts=round(i * SAMPLE_INTERVAL_SECONDS, 3),
                # 标签用带一位小数的秒数：12 秒窗口内 120 个点各不相同，
                # 横轴不会出现大量重复刻度。时间轴基准固定，不随请求平移。
                label=(FIXED_EPOCH + timedelta(seconds=i * SAMPLE_INTERVAL_SECONDS)).strftime(
                    "%H:%M:%S"
                )
                + f".{int(round((i * SAMPLE_INTERVAL_SECONDS) * 10)) % 10}",
                distance=round(distance, 4),
                risk=round(risk, 1),
                coverage=round(coverage, 4),
                conveyor_speed=round(conveyor_speed, 3),
                temperature=round(temperature, 2),
                humidity=round(humidity, 1),
                equipment_load=round(equipment_load, 1),
            )
        )
    return tuple(samples)


#: 固定历史序列 —— 模块导入时计算一次，服务生命周期内不变
FIXED_SERIES: tuple[FixedSample, ...] = _build_series()


def fixed_snapshot() -> dict:
    """返回固定正常工况快照。

    **每次调用返回内容完全相同** —— 不含时间戳、不含随机量，
    因此同一接口连续多次请求的结果一致。
    """
    return {
        "monitor_point": dict(PRIMARY_POINT),
        "sim_state": STATE,
        "sim_state_text": STATE_TEXT,
        # 现场设备未接入 → 检测任务未运行（接入后由真实链路决定）
        "detection_running": settings.field_connected,
        "stage": STATE,
        "scenario_forced": False,
        "radar": {
            "distance": BASELINE_DISTANCE,
            "baseline_distance": BASELINE_DISTANCE,
            "delta": 0.0,
            "measured": BASELINE_DISTANCE,
            "filtered": BASELINE_DISTANCE,
            "sample_rate_hz": 10,
            "max_refresh_hz": 1000,
            "refresh_text": "10 Hz 采集",
            # 现场雷达未接入：没有实时数据源，谈不上"数据新鲜 / 在线"
            "data_fresh": settings.field_connected,
            "online": settings.field_connected,
        },
        "vision": {
            "status": VISION_LABEL_TEXT,
            "label": VISION_LABEL,
            "label_text": VISION_LABEL_TEXT,
            "confidence": VISION_CONFIDENCE,
            "coverage": BASELINE_COVERAGE,
            "latency_ms": 62,
            # 现场视频流未接入：视觉识别链路未启用
            "online": settings.field_connected,
        },
        "environment": {
            "temperature": TEMP_BASE,
            "humidity": HUMIDITY_BASE,
            "conveyor_speed": CONVEYOR_BASE_SPEED,
            "conveyor_speed_baseline": CONVEYOR_BASE_SPEED,
            "equipment_load": EQUIPMENT_LOAD,
            "material_coverage": BASELINE_COVERAGE,
        },
        "risk": {
            "index": BASELINE_RISK,
            "level": RISK_LEVEL,
            "level_text": RISK_LEVEL_TEXT,
            "trend": RISK_TREND,
            "trend_text": RISK_TREND_TEXT,
        },
        "fusion": {
            "verdict": FUSION_VERDICT,
            "verdict_text": FUSION_VERDICT_TEXT,
            "mode": "fusion",
            "reason": (
                f"雷达测距 {BASELINE_DISTANCE:.3f} m 保持稳定，"
                "视觉未识别到异常形态，联合判断正常。"
            ),
            "confidence": VISION_CONFIDENCE,
        },
    }


def fixed_samples(limit: int = SNAPSHOT_POINTS) -> list[dict]:
    """返回固定历史样本（默认全部），内容与顺序均固定。"""
    count = max(1, min(limit, SNAPSHOT_POINTS))
    return [item.as_api() for item in FIXED_SERIES[-count:]]


def fixed_system_status() -> dict:
    """固定系统状态。

    如实反映当前接入情况：

    * **平台服务本身运行正常** —— 接口可用、页面可访问；
    * 现场设备**一条都没接上** —— 视觉识别、激光雷达、视频监控均为「未接入」；
    * 因此**检测任务并未在运行** —— 检测的前提是设备已接入并有实时数据，
      没有数据源就不存在"检测中"。同理在线设备数为 0。

    不把未接入的链路标成「在线 / 检测中」，是本提交版的基本口径。
    """
    return {
        "sim_state": STATE,
        "sim_state_text": STATE_TEXT,
        "today_warnings": 0,
        # 现场设备未接入 → 检测任务未运行；在线设备 0 台
        "detection_running": settings.field_connected,
        "devices_online": TOTAL_DEVICES if settings.field_connected else 0,
        "statuses": [
            {
                "key": "system",
                "label": "系统运行",
                "state": "ok",
                "text": "正常",
                "detail": "平台服务运行中；现场设备尚未接入",
            },
            {
                "key": "ai",
                "label": "视觉识别",
                "state": "error",
                "text": "未接入",
                "detail": "现场视频流尚未接入，视觉识别链路未启用",
            },
            {
                "key": "radar",
                "label": "激光雷达",
                "state": "error",
                "text": "未接入",
                "detail": "现场雷达尚未接入，实时测距数据未启用",
            },
            {
                "key": "video",
                "label": "视频监控",
                "state": "error",
                "text": "未接入",
                "detail": f"主监控点 {PRIMARY_POINT['code']} 使用固定监控画面",
            },
        ],
    }


def fixed_prediction() -> dict:
    """固定低风险预测。

    固定正常工况下预测也应保持固定 —— 不随任何时间变化。
    """
    forecast = 21.0
    return {
        "horizon_minutes": 30,
        "current": {
            "index": BASELINE_RISK,
            "level": RISK_LEVEL,
            "level_text": RISK_LEVEL_TEXT,
        },
        "forecast": {
            "risk_index": forecast,
            "change": "stable",
            "change_text": "稳定",
            "level": "low",
            "level_text": "低风险",
            "confidence": 0.88,
        },
        "evidence": [
            {
                "source": "radar",
                "text": f"雷达测距 {BASELINE_DISTANCE:.3f} m，在基准附近小幅波动",
            },
            {
                "source": "vision",
                "text": (
                    f"视觉模型测得物料覆盖率 {BASELINE_COVERAGE * 100:.1f}%，"
                    f"类别 {VISION_LABEL_TEXT}，置信度 {VISION_CONFIDENCE * 100:.1f}%"
                ),
            },
            {
                "source": "conveyor",
                "text": f"输送有效速度 {CONVEYOR_BASE_SPEED:.2f} m/s，保持基准值",
            },
            {
                "source": "environment",
                "text": f"环境温度 {TEMP_BASE:.1f} ℃、湿度 {HUMIDITY_BASE:.0f}%，处于正常区间",
            },
        ],
        "suggestions": ["当前各项指标处于正常区间，保持常规监控即可"],
        "similar_events": [
            {
                "event_code": "EVT-20250519-02",
                "similarity": 0.72,
                "location": "制丝线 2 号输送段",
                "event_type": "物料堆积",
                "result": "约 4 分钟后物料恢复正常，测距回到 0.70 m 附近，风险指数回落至低风险区间。",
            },
            {
                "event_code": "EVT-20250517-01",
                "similarity": 0.64,
                "location": "制丝线 2 号输送段",
                "event_type": "物料堆积",
                "result": "处理后 6 分钟测距恢复至 0.69 m。",
            },
            {
                "event_code": "EVT-20250312-01",
                "similarity": 0.58,
                "location": "制丝线 2 号输送段",
                "event_type": "输送速度下降",
                "result": "速度在 3 分钟内回到 1.19 m/s。",
            },
        ],
        "curve": [
            {
                "label": f"-{(SNAPSHOT_POINTS - 1 - i) * SAMPLE_INTERVAL_SECONDS:.1f}s",
                "actual": item.risk,
                "predicted": None,
            }
            for i, item in enumerate(FIXED_SERIES)
        ]
        + [
            {"label": f"+{m}min", "actual": None, "predicted": round(BASELINE_RISK + (forecast - BASELINE_RISK) * m / 30, 1)}
            for m in (5, 10, 15, 20, 25, 30)
        ],
    }
