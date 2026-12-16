# 工业制丝线监控与网络通信分析系统

《计算机网络》自主实验二，选题三。

正式部署地址为 https://ccqspace.site:18083/#/network ，备用地址为 http://110.42.236.65:18083/ 。域名支持 HTTPS，原 HTTP 入口仍可用，请勿输入密钥或敏感信息。

## 运行

解压后在代码目录执行以下命令。建议使用 Python 3.12 或 3.13 的独立环境。

```text
python -m pip install -r backend/requirements.txt
python start.py
```

在浏览器打开 http://127.0.0.1:18084/ 。程序只监听本机，按 Ctrl+C 停止。Windows 也可双击 start.bat，首次运行需联网安装依赖。前端已构建，无需 Node.js。开发时可在 frontend 下运行 npm ci 和 npm run build 重建，推荐 Node.js 22。开发代理由 npm run dev 启动，连接本机 18084。

## 观察与复现

1. 打开网络通信页面，等待十秒，比较实时工况、系统状态和报警列表的请求次数。业务接口由统一请求函数计时，网络快照请求和视频请求独立于业务统计。
2. 选择 1、5 或 15 分钟窗口。暂停刷新只冻结本页展示，后台请求仍在执行。成功率统计所有已完成请求，平均值和 P95 只统计成功请求。下载两份 CSV 可复核计算。
3. 点击开始测试。样片取自展示版公开播放的 10 秒录像，计时到首次 playing 事件。综合监控和雷视联动保留正式版的固定快照，没有连接工厂设备。
4. 线上主机样本来自服务器的 Linux 采集器，覆盖整台主机。离线运行时 network.json 含 archive 标记，页面显示实验回放。离线主机样本独立于报告中的线上验收时段。业务请求始终来自本标签页。
5. 完整提交包解压后，在代码目录执行 python network/verify.py ../实验数据 。脚本读取同级目录的 http.csv 和 tcp.csv，复算报告结果。单独代码包也附带两份 CSV。

## 代码说明

| 文件 | 功能 |
| --- | --- |
| frontend/src/api/client.ts | 对业务请求计时，在 finally 中记录完成状态，保留原错误处理 |
| frontend/src/api/measure.ts | 请求缓冲区、P95、重传统计、连续告警及 CSV 输出 |
| frontend/src/pages/NetworkPage.tsx 和同名 CSS | 通信路径、指标卡、曲线、接口列表、异常和视频实验 |
| frontend/src/app | 页面路由和工作区，默认进入网络通信，可切回综合监控 |
| backend/app/routers | FastAPI 状态、遥测、报警、溯源、预警等业务接口 |
| backend/app/services/submission_static.py | 保持正式版的固定工况与历史演示序列 |
| network/sample.sh、server.py、publish.py | Linux 系统计数采集、差分、SQLite 以及原子快照发布 |
| network/check_browser.py、test_network.py、verify.py | 浏览器验收、采集边界测试、实验数据复算 |
| start.py | 用单个回环服务运行已构建网页和本地业务接口 |

## 测试

在 backend 下运行 python -m pytest，在代码根目录运行 python network/test_network.py。浏览器测试需 Google Chrome 和 Python 的 playwright 包。先启动本地程序，再运行 python network/check_browser.py 。默认输出到 results，模拟 503 只在本地执行。线上测试可执行 python network/check_browser.py https://ccqspace.site:18083/ results-online 。

http.csv 的 time 为毫秒时间戳，ms 为请求耗时，code 为 HTTP 状态，result 为处理结果。tcp.csv 的 ts 为秒时间戳，rx 与 tx 为 KiB/s，connections 为当前 TCP 连接计数，sent 和 resent 为区间段增量，ratio 为百分比。缺失值为留空，主机 latency 表示采集脚本耗时。

## 部署方式

正式版 Nginx 对外监听 18083，反向代理 /api/ 到 127.0.0.1:18084。展示版的 18082 和 18081 独立。复制本站需单独配置目标目录、运行账户和默认网卡。deployment 下提供原站的 Nginx 与后端用户配置样例，不能照搬生产路径。

在 Linux 上将 network 下的采集程序放在私有目录，设置 PULSE_NIC 为实际默认接口，PULSE_DIR 为只读快照发布目录。运行 python3 publish.py 后每五秒原子更新 latest.json，数据库留在私有工作目录。正式版通过静态目录内的 network.json 符号链接读取这份快照。构建包中的同名文件为存档，发布时需保留线上链接。仅公开前端产物和脱敏汇总数据。

## 来源和 AI 辅助

以 https://github.com/WuChangqing1/smoking-monitoring-system 的 10986f5 为基础，展示版 https://github.com/WuChangqing1/smoking-ai-monitor 对应 df2344e。沿用既有生产监控模块和展示录像，复用此前 Server Pulse 采集代码。本次新增通信测量、可视化、告警、回放标识、视频加载测试、导出及验收工具。

使用 Codex 辅助核对工程和端口、设计页面、编写代码与测试、部署和整理报告。统计由真实请求和计数器导出，未使用模型生成的数字代替实测值。
