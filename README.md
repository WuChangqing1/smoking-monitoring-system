# 烟厂制丝线物流智能监控与多模态预警平台

基于 **视觉识别 + 激光雷达** 多模态融合的制丝线物流监控平台。

本项目依托已验收的科技项目《视觉识别及雷达技术在制丝线物流监视的研究与应用》，
在其既有设备能力与验收参数基础上，建设可视化监控、多模态融合预警、
报警溯源与知识积累的完整平台。

---

## 1. 项目简介

制丝线是连接原料与成品的核心环节。传统物料输送监控依赖人工巡检或单一传感器，
存在实时性差、滞后性明显的问题 —— **异常往往在已经堵料之后才被发现**。

本平台把摄像头视觉信息、激光雷达测距信息、环境辅助数据与历史异常记录
汇聚到统一的分析链路中：

```
摄像头视觉 + 雷达测距 + 环境数据 + 历史异常记录
                    ↓
             多模态融合分析
                    ↓
     实时状态监视  +  趋势分析  +  风险预警
                    ↓
     异常报警 → 现场处理 → 数据溯源 → 经验沉淀
```

视觉与雷达是**互补**关系，不是替代关系：

- **视觉识别**：信息丰富，可识别形态与语义；但属于概率模型，受光照与遮挡影响。
- **雷达传感器**：测量稳定、精度高（±5 cm）、响应快、可高频持续采样；但语义能力弱。
- **融合判断**：雷达先感知几何变化，视觉再确认形态语义，两者一致时结论更可靠，
  分歧时降级为「关注」并说明原因。

### 当前数据源状态

**本提交环境未连接现场设备**：未接入现场视频流，也未接入传感器实时数据。

运行时使用**固定监控快照**进行界面与业务功能验证：

- 主监控画面为固定监控图（`frontend/public/images/main-monitor-static.png`）
- 接口返回固定正常工况快照，数据不随时间变化
- 趋势图为固定历史序列，页面运行期间不滚动

接口结构已**预留设备接入能力**，现场接入时替换数据源实现即可，
业务逻辑与前端界面无需重写（接入位置见第 8 节）。

**运行状态如实反映接入情况**：现场设备是否接入由 `SMOKING_FIELD_CONNECTED`
统一控制（默认 `0` = 未接入）。未接入时：

| 位置 | 显示 |
|---|---|
| 顶栏 · 系统运行 | 正常（平台服务确实在运行） |
| 顶栏 · 视觉识别 / 激光雷达 / 视频监控 | **未接入** |
| 首页 · 在线设备 | **0 / 18** |
| 首页 · 检测运行状态、设备状态表 | **未运行 / 未接入** |
| 页面标题栏 | **检测未启用** |

未接入的链路一律显示「未接入」并使用异常态配色，
**不会把没接上的设备标成「在线」或「检测中」** ——
检测的前提是有实时数据源，没有数据源就不存在"检测中"。

现场接入后把 `SMOKING_FIELD_CONNECTED` 置为 `1`，各状态即按真实链路反映。

---

## 2. 技术架构

| 层 | 选型 |
|---|---|
| 前端 | React 18 + Vite 6 + TypeScript 5（手写工业风组件与设计令牌，不引组件库） |
| 图表 | ECharts 5 |
| 后端 | FastAPI + Uvicorn |
| 存储 | SQLite（Python 标准库 `sqlite3`，不引 ORM） |
| 部署 | Nginx（静态资源 + 反向代理）+ systemd |

```
浏览器
  │  HTTP
  ▼
Nginx ── 静态资源
  │    └─ /api/ 反向代理
  ▼
FastAPI（127.0.0.1:18084，仅回环）
  ├─ routers/   接口层
  ├─ services/  设备模型 · 数据源 · 报警判定 · 风险预测 · 知识库
  └─ schemas.py 接口数据契约
        │
      SQLite（知识库）
```

详细的系统结构、设备模型与现场接入方式见下文第 4~8 节；
接口字段定义见 `backend/app/schemas.py`，在线接口文档为 `/api/docs`。

---

## 3. 功能模块

| 模块 | 内容 |
|---|---|
| **综合监控** | 核心监控画面 + 关键指标（测距 / 风险 / 覆盖率 / 负载）+ 趋势曲线 + 设备状态 |
| **视频监控** | 监控点位画面与点位概览 |
| **雷视联动** | 雷达几何量测与视觉识别并排比对，输出联合判定结论 |
| **异常报警** | 当前报警、历史报警多维筛选、报警详情 |
| **数据溯源** | 按时间段 / 设备 / 类型 / 等级 / 状态检索历史事件，含异常证据图 |
| **智能预警** | 未来 30 分钟风险预测、预测依据、相似历史事件比对、预警阶段的 AI 辅助分析 |
| **知识库** | 历史异常事件与处理记录检索 |
| **系统设置** | 运行模式、检测任务控制、AI 模型服务、平台信息、设备清单 |

### 报警等级

| 风险指数 | 等级 | 说明 |
|---|---|---|
| < 30 | 低风险 | 正常 |
| 30 ~ 55 | 中风险 | 关注 |
| 55 ~ 80 | 高风险 | 预警 |
| ≥ 80 | 严重风险 | 异常 |

> 预测结果为**概率性判断，存在不确定性**。

### AI 辅助分析

平台支持接入大语言模型，用于**预警与报警之后的辅助分析**。

| 项 | 说明 |
|---|---|
| 支持的服务 | 本地 **llama.cpp** server，以及任何提供 OpenAI 兼容 `/v1/chat/completions` 的服务 |
| 触发时机 | 仅 **预警 / 报警** 阶段，以及查看历史报警时按需分析 |
| 输入 | 当前监测数据 + 从历史知识库检索出的 Top-3 相似案例 |
| 输出 | 情况摘要、可能原因、建议检查、建议处置、参考历史事件 |

**模型不参与底层报警规则判定。** 风险等级始终由雷达、视觉与联合判定规则决定；
模型只回答「报警发生以后如何理解和处理」。即使模型服务完全不可用，
平台的监测、预警、报警、数据溯源、知识库功能全部照常工作。

模型配置在「系统设置 → AI 模型服务」中填写，**默认不启用**。
所有模型请求都由后端发出，API Key 不下发浏览器。

---

## 4. 本地启动

### 4.1 环境要求

| 项 | 版本 |
|---|---|
| Python | 3.10 及以上 |
| Node.js | 18 及以上 |

### 4.2 后端启动

```bash
cd backend

# 安装依赖
pip install -r requirements.txt

# 启动服务（默认 127.0.0.1:18084）
python -m uvicorn app.main:app --host 127.0.0.1 --port 18084
```

启动后接口文档：<http://127.0.0.1:18084/api/docs>

可用环境变量（均有默认值，本地启动无需设置）：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `SMOKING_HOST` | `127.0.0.1` | 监听地址 |
| `SMOKING_PORT` | `18084` | 监听端口 |
| `SMOKING_RUN_MODE` | `submission_static` | 运行模式 |
| `SMOKING_DB_PATH` | `backend/data/smoking.db` | SQLite 路径 |
| `SMOKING_CORS_ORIGINS` | 本机前端端口 | 允许的跨域来源 |
| `AI_ADMIN_TOKEN` | 空 | AI 配置写接口的管理员令牌（见下） |

#### AI 配置写接口的保护

「系统设置 → AI 模型服务」里修改配置、测试连接、强制重新分析都属于写操作。
两个站点都有公网入口，这些接口不能匿名开放，否则任何人都能改模型地址、
换 API Key、消耗模型 Token。

| `AI_ADMIN_TOKEN` | 行为 |
|---|---|
| 已配置 | 写接口必须带 `X-AI-Admin-Token` 且匹配，否则 401 |
| 未配置 | **仅本机（回环）来源**可写；公网来源一律 403 |

生产部署请在 systemd 环境变量中配置该令牌（生成方式见 `backend/.env.example`）。
前端在设置页临时输入，只保留在页面内存中，不做任何持久化。

### 4.3 前端启动

```bash
cd frontend

# 安装依赖
npm install

# 开发模式（默认 127.0.0.1:15173，/api 自动代理到后端）
npm run dev

# 生产构建
npm run build
```

开发模式下前端会把 `/api` 代理到 `127.0.0.1:18084`，
因此需要先启动后端。

---

## 5. 部署

### 5.1 构建与产物

```bash
cd frontend
npm run build          # 产物输出到 frontend/dist
```

### 5.2 服务器布局

| 项 | 路径 / 值 |
|---|---|
| 应用目录 | `~/apps/smoking-monitoring-system` |
| 前端产物 | `/var/www/smoking-monitoring-system/dist` |
| 后端服务 | systemd：`smoking-monitoring-system-api` |
| 后端监听 | `127.0.0.1:18084`（仅回环，不对外暴露） |
| Nginx 配置 | `/etc/nginx/conf.d/smoking-monitoring-system.conf` |
| 对外入口 | `http://<服务器地址>:18083/` |

### 5.3 后端服务

```ini
[Unit]
Description=Smoking Monitoring System API
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=%h/apps/smoking-monitoring-system/backend
Environment=SMOKING_HOST=127.0.0.1
Environment=SMOKING_PORT=18084
Environment=SMOKING_RUN_MODE=submission_static
ExecStart=%h/apps/smoking-monitoring-system/venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 18084
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

### 5.4 Nginx

```nginx
server {
    listen 18083;
    server_name _;

    root /var/www/smoking-monitoring-system/dist;
    index index.html;

    charset utf-8;

    location /api/ {
        proxy_pass http://127.0.0.1:18084;
        proxy_http_version 1.1;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location / {
        try_files $uri $uri/ /index.html;
    }
}
```

写入配置后先校验再重载：

```bash
sudo nginx -t && sudo systemctl reload nginx
```

---

## 6. 测试

```bash
cd backend
python -m pytest
```

覆盖范围：接口契约、设备与点位模型、报警判定、风险预测、知识库检索、
固定快照运行模式行为。

前端类型检查与构建校验：

```bash
cd frontend
npm run build          # 内含 tsc 类型检查
```

---

## 7. 目录结构

```
smoking-monitoring-system/
├── backend/
│   ├── app/
│   │   ├── main.py           应用入口
│   │   ├── config.py         配置（环境变量）
│   │   ├── schemas.py        接口数据契约
│   │   ├── routers/          接口层
│   │   └── services/         业务层
│   │       ├── devices.py            设备与点位模型
│   │       ├── submission_static.py  固定快照数据源
│   │       ├── simulation.py         工况演化引擎
│   │       ├── video_sync.py         画面同步遥测
│   │       ├── video_detection.py    异常区域框与证据图
│   │       └── knowledge.py          知识库
│   └── tests/                自动化测试
├── frontend/
│   ├── src/
│   │   ├── app/              应用外壳与导航
│   │   ├── pages/            七个功能页面
│   │   ├── components/       自写组件
│   │   ├── video/            画面与遥测上下文
│   │   ├── api/              接口客户端
│   │   └── types/            类型定义
│   └── public/
│       └── images/           监控画面与证据图
├── deployment/               部署配置（Nginx / systemd）
└── README.md
```

---

## 8. 设备模型与现场接入

### 8.1 设备清单

| 类别 | 型号 | 数量 | 关键参数 |
|---|---|---|---|
| 激光雷达 | XX 大学自研 | 3 台 | 测距 0.1–40 m · 精度 ±5 cm · 最高刷新率 1000 Hz · IP65 |
| 网络摄像机 | 海康威视 DS-2CD2242CX8-L | 15 台 | 400 万像素 · H.265 · IP67 · 25 fps |
| 硬盘录像机 | 海康威视 DS-8616NI-K8-V2 | 1 台 | 7×8 TB · 16 路接入 |

**设备总数 18 台 = 雷达 3 + 摄像机 15。**

### 8.2 监控点位

| 点位 | 位置 | 是否有雷达 | 判断方式 |
|---|---|---|---|
| 点位 1 | 制丝线 1 号输送段 | 是 | 雷达 + 视觉联合判断 |
| **点位 2** | **制丝线 2 号输送段（主监控点）** | 是 | 雷达 + 视觉联合判断 |
| 点位 3 | 制丝线 3 号输送段 | 是 | 雷达 + 视觉联合判断 |
| 点位 4~7 | 叶线输送段等 | 否 | 视觉单独判断 |

**机位编号与点位号是两套编号**：主监控画面是 Camera 01，对应点位 2；
Camera 02 对应点位 1。映射定义在 `backend/app/services/devices.py` 的
`CAMERA_NUMBER` 常量中。

### 8.3 接入现场设备

现场接入时按以下顺序进行：

1. **视频流**：把主监控画面来源改为现场视频流地址。
   画面常量在 `frontend/src/components/MonitorVideo.tsx`
   （`MONITOR_STATIC_SRC`）；
2. **传感器数据**：在 `backend/app/services/` 下实现数据源适配器，
   提供与 `submission_static.fixed_snapshot()` 相同结构的数据
   （字段定义见 `backend/app/schemas.py`），并在 `config.py` 增加对应运行模式；
3. **打开接入开关**：设置 `SMOKING_FIELD_CONNECTED=1`，
   设备、点位、雷达、视觉链路即按真实状态上报；
4. **报警推送**（可选）：在报警生成处增加通知适配器。

前端无需改动 —— 它只消费既有接口。

**接入时的参数口径**（来自设备规格，必须保持一致）：

| 参数 | 值 |
|---|---|
| 采集频率 | 10 Hz |
| 雷达测距范围 | 0.1 ~ 40 m |
| 雷达精度 | ±5 cm |
| 主监控点基准距离 | 0.72 m |
| 报警阈值 | 0.58 m |

> **语义限定**：系统设置中的启停控制**只控制检测任务**，不控制真实生产设备。

---

## 9. 说明

- 平台当前未接入现场设备，运行时使用固定监控快照，不表现为实时数据变化。
- 界面上的异常区域框表示视觉识别到物料堆积异常区域；
  当前固定快照为正常工况，因此不显示该框；历史报警中仍可查看当时的带框证据图。
- 风险预测为概率性判断，输出保持概率化措辞，不给出确定性结论。
