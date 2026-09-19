"""pytest 共享夹具。

关键点：每个测试开始前把仿真引擎与知识库都重置到确定状态，
因此测试之间互不影响，也不会因为后台 tick 或残留状态而不稳定。

  * 引擎使用固定 seed（``TEST_SEED``），随机数可复现；
  * 知识库使用 SQLite 内存库（``:memory:``），测试不写磁盘、不留垃圾文件；
  * 测试里使用 ``TestClient(app)`` 而不进入上下文管理器，
    这样 lifespan 不会启动后台 tick 线程 —— 仿真推进完全由测试显式控制。

运行模式
--------
应用默认运行模式是 ``submission_static``（正式提交版：固定快照）。
但原有测试验证的是 **SimulationEngine 的演化行为**（工况切换、报警生成、
预测随风险上升等），这些行为只在非固定模式下存在。

因此本文件**默认把测试环境切到 ``automatic``**，
让原有测试继续验证引擎逻辑；``test_submission_static.py``
自己用 fixture 覆盖回 ``submission_static``。
这样两套测试都能独立、稳定地跑。
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.services.knowledge import reset_knowledge_base
from app.services.simulation import reset_engine

TEST_SEED = 20250519

#: 原有测试使用的运行模式（验证引擎演化，非固定快照）
TEST_RUN_MODE = "automatic"


@pytest.fixture(scope="session", autouse=True)
def _automatic_run_mode() -> Iterator[None]:
    """把全局 settings.run_mode 切到 automatic。

    注意：``Settings`` 的字段默认值在**类定义时**就读取了环境变量，
    所以改 ``os.environ`` 之后再构造 ``Settings()`` 也拿不到新值。
    它又是 frozen dataclass，普通赋值会被拦住 ——
    这里用 ``object.__setattr__`` 直接改字段，测试结束再还原。
    """
    previous = settings.run_mode
    assert previous != TEST_RUN_MODE or True  # 记录原值，不假设默认是什么
    object.__setattr__(settings, "run_mode", TEST_RUN_MODE)
    assert settings.run_mode == TEST_RUN_MODE

    yield

    object.__setattr__(settings, "run_mode", previous)


@pytest.fixture(scope="session")
def client() -> TestClient:
    return TestClient(app)


#: 测试用临时目录放在仓库内。
#:
#: 不用 pytest 的 tmp_path —— 受限环境里可能拿不到系统临时目录的权限。
#: 该目录已被 .gitignore 的 ``.tmp-*/`` 规则覆盖。
_TMP_ROOT = Path(__file__).resolve().parent / ".tmp-ai"


@pytest.fixture
def workdir() -> Path:
    """项目内的临时工作目录（存放测试用 SQLite 等）。"""
    _TMP_ROOT.mkdir(parents=True, exist_ok=True)
    return _TMP_ROOT


@pytest.fixture(autouse=True)
def fresh_state() -> Iterator[None]:
    """每个测试都用全新的引擎与内存知识库。"""
    reset_engine(seed=TEST_SEED)
    reset_knowledge_base(":memory:")
    yield
    reset_engine(seed=TEST_SEED)
