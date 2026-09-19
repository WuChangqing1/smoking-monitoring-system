"""后端配置。

约束：服务器地址、SSH 信息、密码、Token 一律不得写死在仓库里，
只能通过环境变量注入（部署时用 systemd EnvironmentFile 或 .env，已被 .gitignore 忽略）。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_list(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    app_name: str = "smoking-monitoring-system-api"
    version: str = "1.0.0"

    host: str = os.getenv("SMOKING_HOST", "127.0.0.1")
    port: int = int(os.getenv("SMOKING_PORT", "18084"))

    # 仅本机前端开发端口，不开放通配来源
    cors_origins: list[str] = field(
        default_factory=lambda: _env_list(
            "SMOKING_CORS_ORIGINS",
            ["http://127.0.0.1:15173", "http://localhost:15173"],
        )
    )

    # 原始资料口径：雷达与摄像头采集频率 10 Hz
    data_rate_hz: int = int(os.getenv("SMOKING_DATA_RATE_HZ", "10"))

    # 数据推进间隔（秒）。资料口径采集频率为 10 Hz，引擎内部按 100 ms 推进；
    # 该值仅控制后台 tick 线程的批量步进节奏。
    tick_seconds: float = float(os.getenv("SMOKING_TICK_SECONDS", "0.1"))

    # 数据随机种子。固定 seed 保证数据可复现，pytest 不会因随机数偶发失败。
    simulation_seed: int = int(os.getenv("SMOKING_SIMULATION_SEED", "20250519"))

    db_path: Path = Path(os.getenv("SMOKING_DB_PATH", str(BASE_DIR / "data" / "smoking.db")))

    # 运行模式：
    #   submission_static —— **正式提交版默认**。当前未接入现场设备，
    #                        接口返回固定正常工况快照，不随时间变化。
    #   video_sync        —— 监控数据与监控视频同步（展示版使用）
    #   automatic         —— 平台自动工况循环（开发、测试与逻辑验证）
    run_mode: str = os.getenv("SMOKING_RUN_MODE", "submission_static")

    # 现场设备是否已接入（雷达 / 摄像机 / 视频流）。
    #
    # 这是"设备在线 / 检测中"口径的**唯一事实来源**：
    #   false（默认）—— 未接入现场设备。设备、点位、雷达、视觉链路
    #                   一律显示为「未接入」，检测任务不运行，
    #                   在线设备数为 0。固定快照仅用于界面与业务功能验证。
    #   true         —— 已接入现场设备，各状态按真实链路反映。
    #
    # 现场接入时把它置为 1（或实现数据源适配器后由适配器汇报）。
    field_connected: bool = os.getenv("SMOKING_FIELD_CONNECTED", "0") == "1"

    # AI 配置写接口的管理员令牌。
    #
    # 两个站点都有公网入口，模型配置的写接口不能匿名开放 ——
    # 否则任何人都能改 Base URL / 换 Key / 消耗模型 Token。
    #
    # 配置了令牌：写接口必须带 X-AI-Admin-Token 且匹配。
    # 未配置令牌：仅回环来源（本地开发）可写，公网一律拒绝。
    #
    # **该值只能通过环境变量注入，不得写进仓库、不得下发前端。**
    ai_admin_token: str = os.getenv("AI_ADMIN_TOKEN", "")

    #: 各运行模式的合法取值
    RUN_MODES: tuple[str, ...] = ("submission_static", "video_sync", "automatic")

    @property
    def is_submission_static(self) -> bool:
        return self.run_mode == "submission_static"

    @property
    def is_video_sync(self) -> bool:
        return self.run_mode == "video_sync"

    @property
    def is_simulation(self) -> bool:
        """当前是否人工设定工况。接入真实设备后由环境变量切换。"""
        return os.getenv("SMOKING_SIMULATION", "1") == "1"


settings = Settings()
