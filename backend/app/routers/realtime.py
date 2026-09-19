"""实时数据、历史序列与设备台账。

在 `submission_static` 模式下，本模块的所有实时类接口返回
:mod:`app.services.submission_static` 提供的**固定正常工况快照** ——
当前提交环境未接入现场设备，数据不应表现为正在实时变化。
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from app.config import settings
from app.schemas import (
    DeviceOut,
    EnvironmentReadingOut,
    FusionReadingOut,
    MonitorPointOut,
    RadarReadingOut,
    RealtimeSnapshotOut,
    RiskReadingOut,
    SimSampleOut,
    VisionReadingOut,
)
from app.services import devices as device_service
from app.services import submission_static as fixed
from app.services.simulation import HISTORY_DEFAULT_POINTS, HISTORY_MAX_POINTS, get_engine

router = APIRouter(prefix="/api", tags=["realtime"])


def _sample_out(sample) -> SimSampleOut:
    return SimSampleOut(
        ts=sample.ts,
        label=sample.label,
        sim_state=sample.sim_state,
        severity=sample.severity,
        radar_distance=sample.radar_distance,
        radar_filtered=sample.radar_filtered,
        risk_index=sample.risk_index,
        vision_coverage=sample.vision_coverage,
        vision_confidence=sample.vision_confidence,
        conveyor_speed=sample.conveyor_speed,
        temperature=sample.temperature,
        humidity=sample.humidity,
    )


def _fixed_snapshot_out(points: int) -> RealtimeSnapshotOut:
    """由固定快照构造响应。每次调用结果完全相同。"""
    data = fixed.fixed_snapshot()
    samples = fixed.fixed_samples(points)
    return RealtimeSnapshotOut(
        ts=0.0,
        monitor_point=MonitorPointOut(**data["monitor_point"]),
        sim_state=data["sim_state"],
        sim_state_text=data["sim_state_text"],
        detection_running=data["detection_running"],
        stage=data["stage"],
        scenario_forced=False,
        radar=RadarReadingOut(**data["radar"]),
        vision=VisionReadingOut(**data["vision"]),
        environment=EnvironmentReadingOut(**data["environment"]),
        risk=RiskReadingOut(**data["risk"]),
        fusion=FusionReadingOut(**data["fusion"]),
        samples=[SimSampleOut(**s) for s in samples],
        sample_interval_seconds=fixed.SAMPLE_INTERVAL_SECONDS,
    )


@router.get("/realtime", response_model=RealtimeSnapshotOut, summary="实时快照")
def realtime(
    points: int = Query(
        HISTORY_DEFAULT_POINTS,
        ge=10,
        le=HISTORY_MAX_POINTS,
        description="随快照一并返回的历史点数（降采样后）",
    ),
) -> RealtimeSnapshotOut:
    """当前完整状态 + 滚动窗口历史。

    前端按约 1 s 轮询本接口即可：既能拿到当前读数，也能直接画趋势图，
    不需要额外再请求一次历史接口。

    `submission_static` 模式下返回固定快照，连续多次请求结果一致。
    """
    if settings.is_submission_static:
        return _fixed_snapshot_out(points)

    engine = get_engine()
    snapshot = engine.snapshot()
    samples = engine.history(points)
    point = device_service.primary_point()

    # 降采样间隔：让前端能如实标注趋势图的时间跨度，而不是靠猜
    interval = (
        round((samples[-1].ts - samples[0].ts) / (len(samples) - 1), 3)
        if len(samples) > 1
        else 0.0
    )

    return RealtimeSnapshotOut(
        ts=snapshot.ts,
        monitor_point=MonitorPointOut(**point),
        sim_state=snapshot.sim_state,
        sim_state_text=snapshot.sim_state_text,
        detection_running=snapshot.detection_running,
        stage=snapshot.stage,
        scenario_forced=snapshot.scenario_forced,
        radar=RadarReadingOut(
            distance=snapshot.radar.distance,
            baseline_distance=snapshot.radar.baseline_distance,
            delta=snapshot.radar.delta,
            measured=snapshot.radar.measured,
            filtered=snapshot.radar.filtered,
            sample_rate_hz=snapshot.radar.sample_rate_hz,
            max_refresh_hz=snapshot.radar.max_refresh_hz,
            refresh_text=snapshot.radar.refresh_text,
            data_fresh=snapshot.radar.data_fresh,
            online=snapshot.radar.online,
        ),
        vision=VisionReadingOut(
            status=snapshot.vision.status,
            label=snapshot.vision.label,
            label_text=snapshot.vision.label_text,
            confidence=snapshot.vision.confidence,
            coverage=snapshot.vision.coverage,
            latency_ms=snapshot.vision.latency_ms,
            online=snapshot.vision.online,
        ),
        environment=EnvironmentReadingOut(
            temperature=snapshot.environment.temperature,
            humidity=snapshot.environment.humidity,
            conveyor_speed=snapshot.environment.conveyor_speed,
            conveyor_speed_baseline=snapshot.environment.conveyor_speed_baseline,
            equipment_load=snapshot.environment.equipment_load,
            material_coverage=snapshot.environment.material_coverage,
        ),
        risk=RiskReadingOut(
            index=snapshot.risk.index,
            level=snapshot.risk.level,
            level_text=snapshot.risk.level_text,
            trend=snapshot.risk.trend,
            trend_text=snapshot.risk.trend_text,
        ),
        fusion=FusionReadingOut(
            verdict=snapshot.fusion.verdict,
            verdict_text=snapshot.fusion.verdict_text,
            mode=snapshot.fusion.mode,
            reason=snapshot.fusion.reason,
            confidence=snapshot.fusion.confidence,
        ),
        samples=[_sample_out(s) for s in samples],
        sample_interval_seconds=interval,
    )


@router.get(
    "/realtime/history",
    response_model=list[SimSampleOut],
    summary="实时历史序列（降采样）",
)
def realtime_history(
    limit: int = Query(
        HISTORY_DEFAULT_POINTS,
        ge=10,
        le=HISTORY_MAX_POINTS,
        description="返回的数据点数",
    ),
) -> list[SimSampleOut]:
    """趋势图专用接口。

    内部以 10 Hz 采样，但对外只返回降采样后的 60~180 个点，
    避免把数千个原始采样点丢给浏览器。

    `submission_static` 模式下返回**固定的历史序列** ——
    点数、数值、顺序、时间标签都不随时间变化，页面不会向左滚动。
    """
    if settings.is_submission_static:
        return [SimSampleOut(**s) for s in fixed.fixed_samples(limit)]

    return [_sample_out(s) for s in get_engine().history(limit)]


@router.get("/devices", response_model=list[DeviceOut], summary="设备台账")
def devices() -> list[DeviceOut]:
    """18 台设备（3 雷达 + 15 摄像机），规格取自项目验收报告。

    每次调用重新构建，使 ``online`` 反映当前的现场接入状态
    （模块级常量只在导入时求值一次，会把在线状态定死）。
    """
    return [DeviceOut(**d) for d in device_service.build_devices()]


@router.get("/monitor-points", response_model=list[MonitorPointOut], summary="监控点位")
def monitor_points() -> list[MonitorPointOut]:
    """7 个监控点位。

    当前接入情况：主监控点使用固定监控图；
    其余点位尚未接入画面（stream 为 null，前端显示待接入占位）。
    """
    if settings.is_submission_static:
        points = device_service.monitor_points()
        # 正式提交版：只有主监控点提供静态监控图，其余点位未接入
        for item in points:
            item["stream"] = (
                fixed.PRIMARY_POINT["stream"] if item["position"] == 2 else None
            )
        return [MonitorPointOut(**p) for p in points]

    return [MonitorPointOut(**p) for p in device_service.monitor_points()]
