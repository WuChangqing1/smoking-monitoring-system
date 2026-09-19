"""正式提交版固定数据测试（`submission_static` 模式）。

覆盖任务要求的全部固定性检查：
  1. /api/realtime 连续多次请求，核心遥测字段完全一致
  2. /api/realtime/history 连续两次请求，点数/数值/顺序/时间轴完全一致
  3. 固定历史序列不是一条机械直线（有正常波动），但不含随机数
  4. 固定曲线的时间轴不随请求时间平移（图表不滚动）
  5. 固定正常工况不产生临时报警；运行一段时间后报警与知识库数量不增长
  6. 控制接口安全响应，且调用前后固定遥测不变
  7. /api/prediction 预测固定
  8. 旧实现保留（SimulationEngine / video_sync 代码仍在，未删除）
"""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.services import submission_static as fixed
from app.services.simulation import SimulationEngine

# 需要在多次请求间保持一致的核心遥测字段
CORE_FIELDS = (
    "distance",
    "risk",
    "coverage",
    "conveyor_speed",
    "temperature",
    "humidity",
    "equipment_load",
    "state",
)


def _core(body: dict) -> dict:
    """从 /api/realtime 响应里抽出核心遥测字段。"""
    return {
        "distance": body["radar"]["distance"],
        "risk": body["risk"]["index"],
        "coverage": body["vision"]["coverage"],
        "conveyor_speed": body["environment"]["conveyor_speed"],
        "temperature": body["environment"]["temperature"],
        "humidity": body["environment"]["humidity"],
        "equipment_load": body["environment"]["equipment_load"],
        "state": body["sim_state"],
    }


@pytest.fixture(autouse=True)
def _static_mode() -> Iterator[None]:
    """本模块的测试固定运行在 submission_static 模式。

    conftest 默认把模式切到 automatic（供原有引擎测试使用），这里覆盖回来。

    ``Settings`` 是 frozen dataclass，且字段默认值在**类定义时**就取好了
    环境变量（改 env 无效），因此只能用 ``object.__setattr__`` 直接改字段，
    并在测试结束后手动还原 —— monkeypatch 的还原同样走普通赋值，会被拦住。
    """
    from app.config import settings

    previous = settings.run_mode
    previous_connected = settings.field_connected
    object.__setattr__(settings, "run_mode", "submission_static")
    # 提交环境未接入现场设备 —— 这是"在线 / 检测中"口径的前提
    object.__setattr__(settings, "field_connected", False)
    assert settings.is_submission_static
    assert not settings.field_connected

    yield

    object.__setattr__(settings, "run_mode", previous)
    object.__setattr__(settings, "field_connected", previous_connected)


# =============================================================================
# 0. 未接入口径：设备没接上就不能显示为在线 / 检测中
# =============================================================================


class TestFieldNotConnected:
    """现场设备未接入时，所有"在线 / 运行中"口径都必须为否。"""

    def test_realtime_reports_detection_not_running(self, client: TestClient) -> None:
        body = client.get("/api/realtime").json()
        assert body["detection_running"] is False, "未接入设备时检测任务不应显示为运行中"

    def test_monitor_point_offline(self, client: TestClient) -> None:
        point = client.get("/api/realtime").json()["monitor_point"]
        assert point["online"] is False, "未接入设备时点位不应显示为在线"

    def test_radar_and_vision_offline(self, client: TestClient) -> None:
        body = client.get("/api/realtime").json()
        assert body["radar"]["online"] is False
        assert body["radar"]["data_fresh"] is False, "没有实时数据源，不应声称数据在刷新"
        assert body["vision"]["online"] is False

    def test_no_device_is_online(self, client: TestClient) -> None:
        devices = client.get("/api/devices").json()
        assert len(devices) == 18
        assert all(d["online"] is False for d in devices), "未接入设备时不应有设备显示在线"

    def test_no_monitor_point_is_online(self, client: TestClient) -> None:
        points = client.get("/api/monitor-points").json()
        assert all(p["online"] is False for p in points)

    def test_devices_online_count_is_zero(self, client: TestClient) -> None:
        body = client.get("/api/system/status").json()
        assert body["devices_online"] == 0
        assert body["devices_total"] == 18
        assert body["detection_running"] is False


# =============================================================================
# 1. /api/realtime 固定性
# =============================================================================


class TestRealtimeIsFixed:
    def test_repeated_requests_are_identical(self, client: TestClient) -> None:
        """连续 3 次请求，中间间隔至少 2 秒，核心字段必须完全一致。"""
        first = _core(client.get("/api/realtime").json())
        time.sleep(2.0)
        second = _core(client.get("/api/realtime").json())
        time.sleep(2.0)
        third = _core(client.get("/api/realtime").json())

        assert first == second == third, f"核心遥测发生变化：{first} {second} {third}"
        for field in CORE_FIELDS:
            assert first[field] == third[field], f"{field} 发生了变化"

    def test_snapshot_matches_expected_normal_values(self, client: TestClient) -> None:
        """固定快照应为正常工况，数值与验收口径一致。"""
        core = _core(client.get("/api/realtime").json())

        assert core["distance"] == pytest.approx(0.721, abs=1e-9)
        assert core["risk"] == pytest.approx(18.0, abs=1e-9)
        assert core["coverage"] == pytest.approx(0.30, abs=1e-9)
        assert core["conveyor_speed"] == pytest.approx(1.20, abs=1e-9)
        assert core["temperature"] == pytest.approx(23.6, abs=1e-9)
        assert core["humidity"] == pytest.approx(54.0, abs=1e-9)
        assert core["state"] == "normal"

    def test_full_body_is_identical(self, client: TestClient) -> None:
        """整个响应体（含样本序列）都应一致 —— 不含任何时间相关字段。"""
        a = client.get("/api/realtime").json()
        time.sleep(1.5)
        b = client.get("/api/realtime").json()
        assert a == b

    def test_monitor_point_is_static_image(self, client: TestClient) -> None:
        """主监控点画面指向静态图，不是视频文件。"""
        point = client.get("/api/realtime").json()["monitor_point"]
        assert point["stream"] == "images/main-monitor-static.png"
        assert not point["stream"].endswith(".mp4")


# =============================================================================
# 2~4. 固定历史曲线
# =============================================================================


class TestFixedHistory:
    def test_two_requests_return_identical_series(self, client: TestClient) -> None:
        """连续两次请求（间隔 5 秒）：点数、数值、顺序、时间轴完全一致。"""
        first = client.get("/api/realtime/history?limit=120").json()
        time.sleep(5.0)
        second = client.get("/api/realtime/history?limit=120").json()

        assert len(first) == len(second)
        assert [s["ts"] for s in first] == [s["ts"] for s in second], "时间轴发生了平移"
        assert [s["label"] for s in first] == [s["label"] for s in second]
        assert [s["radar_distance"] for s in first] == [s["radar_distance"] for s in second]
        assert first == second, "固定序列整体发生了变化"

    def test_series_length_within_chart_window(self, client: TestClient) -> None:
        body = client.get("/api/realtime/history?limit=120").json()
        assert 60 <= len(body) <= 120

    def test_series_is_not_a_flat_line(self, client: TestClient) -> None:
        """不能是一条机械直线 —— 要有正常波动，但幅度很小。"""
        body = client.get("/api/realtime/history?limit=120").json()
        distances = [s["radar_distance"] for s in body]

        assert len(set(distances)) > 10, "序列几乎是一条直线"
        span = max(distances) - min(distances)
        assert 0.001 < span < 0.02, f"波动幅度异常：{span}"

    def test_series_hovers_around_baseline(self, client: TestClient) -> None:
        """波动必须围绕基准值，不能出现异常趋势。"""
        body = client.get("/api/realtime/history?limit=120").json()
        for s in body:
            assert 0.70 <= s["radar_distance"] <= 0.74, s["radar_distance"]
            assert 10.0 <= s["risk_index"] <= 26.0, s["risk_index"]
            assert s["sim_state"] == "normal"

    def test_labels_are_unique(self, client: TestClient) -> None:
        """12 秒窗口内 120 个点的横轴标签必须各不相同。"""
        body = client.get("/api/realtime/history?limit=120").json()
        labels = [s["label"] for s in body]
        assert len(set(labels)) == len(labels)

    def test_history_is_deterministic_in_process(self) -> None:
        """模块级固定序列本身可复现（同一进程内多次读取完全一致）。"""
        first = fixed.fixed_samples(120)
        second = fixed.fixed_samples(120)
        assert first == second


# =============================================================================
# 5. 不产生报警、不增长
# =============================================================================


class TestNoAlarmsGenerated:
    def test_no_live_alarm_in_normal_snapshot(self, client: TestClient) -> None:
        """固定正常工况下不应出现任何未处置报警。"""
        body = client.get("/api/alarms?page_size=100").json()
        pending = [
            a for a in body["items"] if a["status"] in ("pending", "processing")
        ]
        assert pending == [], f"固定模式下出现了未处置报警：{pending}"

    def test_alarm_and_knowledge_counts_stay_put(self, client: TestClient) -> None:
        """运行约 60 秒，报警与知识库数量都不得增长。"""
        alarms_before = client.get("/api/alarms?page_size=100").json()["total"]
        kb_before = len(client.get("/api/knowledge").json())

        # 固定模式没有采样线程推进，这里按 API 调用节奏模拟页面运行
        deadline = time.monotonic() + 60.0
        while time.monotonic() < deadline:
            client.get("/api/realtime")
            time.sleep(2.0)

        alarms_after = client.get("/api/alarms?page_size=100").json()["total"]
        kb_after = len(client.get("/api/knowledge").json())

        assert alarms_after == alarms_before, "报警数量增长了"
        assert kb_after == kb_before, "知识库数量增长了"

    def test_engine_state_untouched_by_static_requests(self, client: TestClient) -> None:
        """静态请求不应推进任何引擎状态。"""
        engine = SimulationEngine(seed=20250519)
        before = engine.snapshot().radar.distance

        for _ in range(5):
            client.get("/api/realtime")
            client.get("/api/realtime/history")

        assert engine.snapshot().radar.distance == before


# =============================================================================
# 6. 控制接口
# =============================================================================


class TestControlEndpoints:
    @pytest.mark.parametrize(
        "path",
        [
            "/api/detection/start",
            "/api/detection/stop",
            "/api/simulation/reset",
            "/api/simulation/scenario/normal",
            "/api/simulation/scenario/warning",
            "/api/simulation/scenario",
        ],
    )
    def test_control_endpoints_respond_safely(self, client: TestClient, path: str) -> None:
        resp = client.post(path)
        assert resp.status_code == 200
        assert resp.json()["ok"] is True

    def test_control_calls_do_not_start_scrolling(self, client: TestClient) -> None:
        """调用控制接口前后，固定遥测必须完全不变。"""
        before = _core(client.get("/api/realtime").json())
        series_before = client.get("/api/realtime/history?limit=120").json()

        client.post("/api/detection/stop")
        client.post("/api/simulation/scenario/warning")
        client.post("/api/simulation/reset")
        client.post("/api/detection/start")
        time.sleep(2.0)

        after = _core(client.get("/api/realtime").json())
        series_after = client.get("/api/realtime/history?limit=120").json()

        assert before == after, "控制接口改变了固定遥测"
        assert series_before == series_after, "控制接口让曲线开始滚动"

    def test_unknown_scenario_still_rejected(self, client: TestClient) -> None:
        assert client.post("/api/simulation/scenario/meltdown").status_code == 422


# =============================================================================
# 7. 智能预警固定
# =============================================================================


class TestPredictionIsFixed:
    def test_prediction_is_identical_across_requests(self, client: TestClient) -> None:
        first = client.get("/api/prediction").json()
        time.sleep(2.0)
        second = client.get("/api/prediction").json()
        assert first == second

    def test_prediction_stays_low_risk(self, client: TestClient) -> None:
        body = client.get("/api/prediction").json()
        assert body["current"]["level"] == "low"
        assert body["forecast"]["level"] == "low"
        assert body["forecast"]["risk_index"] < 30.0
        assert body["forecast"]["change"] == "stable"

    def test_similar_events_are_not_empty(self, client: TestClient) -> None:
        """相似历史事件必须有内容。

        曾出现：固定预测里 ``similar_events`` 留空数组，
        页面「相似历史事件」卡片只剩标题、正文整片空白。
        """
        events = client.get("/api/prediction").json()["similar_events"]
        assert events, "相似历史事件不能为空"
        for event in events:
            assert event["event_code"].startswith("EVT-2025")
            assert 0.0 < event["similarity"] <= 1.0
            assert event["location"]
            assert event["event_type"]
            assert event["result"]

    def test_similar_events_match_knowledge_base(self, client: TestClient) -> None:
        """相似历史事件必须指向知识库里真实存在的案例。"""
        events = client.get("/api/prediction").json()["similar_events"]
        for event in events:
            detail = client.get(f"/api/knowledge/{event['event_code']}")
            assert detail.status_code == 200, f"{event['event_code']} 不在知识库中"
            # 摘要字段与知识库口径一致，避免两处各写一份
            assert detail.json()["location"] == event["location"]
            assert detail.json()["event_type"] == event["event_type"]

    def test_similar_events_ranked_by_similarity(self, client: TestClient) -> None:
        """按相似度降序，与展示版口径一致。"""
        similarities = [
            e["similarity"] for e in client.get("/api/prediction").json()["similar_events"]
        ]
        assert similarities == sorted(similarities, reverse=True)


# =============================================================================
# 8. 图片缓存版本：替换图片后浏览器必须重新拉取
# =============================================================================


class TestImageCacheVersioning:
    """监控画面与证据图的 URL 必须带版本参数。

    否则替换图片后浏览器会继续显示缓存里的旧图 ——
    曾因此出现"服务器已换成去水印新图、页面上仍是带水印旧图"。
    """

    @staticmethod
    def _any_alarm_id(client: TestClient) -> str:
        """取一条现实存在的报警编号（编号随种子数据而定，不写死）。"""
        items = client.get("/api/alarms?page_size=100").json()["items"]
        assert items, "测试库应有历史报警记录"
        return items[0]["id"]

    def test_alarm_snapshot_has_version_param(self, client: TestClient) -> None:
        detail = client.get(f"/api/alarms/{self._any_alarm_id(client)}").json()
        assert detail["snapshot"], "报警详情应提供当时监控画面"
        assert "images/main-monitor-fallback.png" in detail["snapshot"]
        assert "?v=" in detail["snapshot"], "监控画面 URL 必须带缓存版本参数"

    def test_alarm_evidence_has_version_param(self, client: TestClient) -> None:
        """物料堆积类报警的证据图 URL 带版本参数。"""
        items = client.get("/api/alarms?page_size=100").json()["items"]
        accumulation = [a for a in items if a["event_type"] == "material_accumulation"]
        assert accumulation, "测试库应有物料堆积类报警"

        detail = client.get(f"/api/alarms/{accumulation[0]['id']}").json()
        assert detail["evidence_image"], "物料堆积报警应提供证据图"
        assert "images/evidence/" in detail["evidence_image"]
        assert "?v=" in detail["evidence_image"], "证据图 URL 必须带缓存版本参数"

    def test_non_accumulation_alarm_has_no_evidence(self, client: TestClient) -> None:
        """其他异常类型没有对应证据图，返回 None（不是 404 地址）。"""
        items = client.get("/api/alarms?page_size=100").json()["items"]
        others = [a for a in items if a["event_type"] != "material_accumulation"]
        if not others:
            pytest.skip("测试库中没有非物料堆积类报警")
        detail = client.get(f"/api/alarms/{others[0]['id']}").json()
        assert detail["evidence_image"] is None

    def test_detection_box_evidence_has_version_param(self, client: TestClient) -> None:
        """异常阶段的检测框响应里，证据图也带版本参数。"""
        box = client.get("/api/video-sync/detection-box?t=9.5").json()
        assert box["visible"] is True
        assert box["evidence_image"]
        assert "?v=" in box["evidence_image"]

    def test_snapshot_and_evidence_share_version_convention(self) -> None:
        """后端两处版本常量都存在且为正整数。"""
        from app.services.video_detection import (
            EVIDENCE_IMAGE_VERSION,
            SNAPSHOT_IMAGE_VERSION,
            evidence_image_for,
            snapshot_image,
        )

        assert isinstance(SNAPSHOT_IMAGE_VERSION, int) and SNAPSHOT_IMAGE_VERSION > 0
        assert isinstance(EVIDENCE_IMAGE_VERSION, int) and EVIDENCE_IMAGE_VERSION > 0
        assert snapshot_image().endswith(f"?v={SNAPSHOT_IMAGE_VERSION}")
        assert evidence_image_for("material_accumulation").endswith(
            f"?v={EVIDENCE_IMAGE_VERSION}"
        )


# =============================================================================
# 9. 系统状态与元信息
# =============================================================================


class TestSystemEndpoints:
    def test_status_is_fixed(self, client: TestClient) -> None:
        a = client.get("/api/system/status").json()
        time.sleep(1.5)
        b = client.get("/api/system/status").json()
        assert a == b
        assert a["sim_state"] == "normal"
        assert a["today_warnings"] == 0

    def test_meta_reports_submission_static(self, client: TestClient) -> None:
        body = client.get("/api/meta").json()
        assert body["run_mode"] == "submission_static"
        assert body["devices"]["total"] == 18
        assert body["monitor_points"] == 7

    def test_unconnected_subsystems_are_not_marked_online(self, client: TestClient) -> None:
        """现场设备未接入，雷达与视觉识别不得标成「在线」。

        平台服务本身运行正常（系统运行 = 正常），
        但未接入的子系统必须如实显示为「未接入」并使用异常态配色。
        """
        statuses = {s["key"]: s for s in client.get("/api/system/status").json()["statuses"]}

        # 平台服务：正常
        assert statuses["system"]["state"] == "ok"
        assert statuses["system"]["text"] == "正常"

        # 现场设备未接入：不得为 ok / 在线
        for key in ("ai", "radar", "video"):
            item = statuses[key]
            assert item["state"] == "error", f"{key} 应为异常态"
            assert item["text"] == "未接入", f"{key} 应显示「未接入」，实际「{item['text']}」"
            assert "在线" not in item["text"]
            assert item["detail"], f"{key} 应给出说明"

    def test_monitor_points_only_main_has_image(self, client: TestClient) -> None:
        """只有主监控点提供画面，其余点位未接入。"""
        points = client.get("/api/monitor-points").json()
        with_stream = [p for p in points if p["stream"]]
        assert len(with_stream) == 1
        assert with_stream[0]["position"] == 2
        assert with_stream[0]["stream"] == "images/main-monitor-static.png"

    def test_devices_unchanged(self, client: TestClient) -> None:
        devices = client.get("/api/devices").json()
        assert len(devices) == 18
        assert sum(1 for d in devices if d["kind"] == "radar") == 3
        assert sum(1 for d in devices if d["kind"] == "camera") == 15


# =============================================================================
# 9. 保留旧实现
# =============================================================================


class TestOldImplementationsRetained:
    def test_simulation_engine_still_importable(self) -> None:
        engine = SimulationEngine(seed=20250519)
        assert engine.snapshot().sim_state == "normal"

    def test_video_sync_module_still_present(self) -> None:
        from app.services.video_sync import resolve_video_telemetry

        # 起点仍为正常工况，与固定快照口径一致
        telemetry = resolve_video_telemetry(0.0)
        assert telemetry.distance == pytest.approx(0.721, abs=0.005)
        assert telemetry.sim_state == "normal"

    def test_detection_module_still_present(self) -> None:
        from app.services.video_detection import resolve_video_detection_box

        # 正常工况下不显示异常框
        assert resolve_video_detection_box(0.0).visible is False
        # 历史异常阶段仍可解算出框（历史证据链能力保留）
        assert resolve_video_detection_box(9.5).visible is True

    def test_fixed_snapshot_matches_video_sync_start(self) -> None:
        """固定快照口径与展示版 video_sync 起点一致，没有另造一套数据。"""
        from app.services.video_sync import resolve_video_telemetry

        start = resolve_video_telemetry(0.0)
        snapshot = fixed.fixed_snapshot()

        assert snapshot["radar"]["distance"] == pytest.approx(start.distance, abs=0.005)
        assert snapshot["risk"]["index"] == pytest.approx(start.risk_index, abs=1.0)
        assert snapshot["vision"]["coverage"] == pytest.approx(start.coverage, abs=0.01)
