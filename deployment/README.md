# 部署说明

制丝线物流智能监控与多模态预警平台的 Linux 部署配置与操作步骤。

---

## 一、部署形态

```
                  公网
                   │
              TCP 18083（已在云安全组放行）
                   │
            Nginx（静态资源 + /api/ 反代）
                   │
        127.0.0.1:18084（仅回环，不对外暴露）
                   │
      systemd: smoking-monitoring-system-api
```

| 项 | 值 |
|---|---|
| 对外端口 | **18083** |
| 后端端口 | **18084**（仅回环） |
| Nginx 配置 | `/etc/nginx/conf.d/smoking-monitoring-system.conf` |
| systemd 服务 | `smoking-monitoring-system-api` |
| 应用目录 | `~/apps/smoking-monitoring-system` |
| 前端产物 | `/var/www/smoking-monitoring-system/dist` |
| 数据库 | `~/apps/smoking-monitoring-system/backend/data/smoking.db` |

### 与服务器上其他项目的关系

本平台使用**独立的端口、目录、服务名与 Nginx 配置文件**，
与服务器上已有的任何站点（包括另一个独立的监控站点）完全隔离：

- 新增一个 Nginx 配置文件，不修改任何已有配置
- 新增一个 systemd 服务，不影响任何已有服务
- 使用独立的目录与数据库，不共享任何文件

**部署前必须确认 18083 与 18084 未被占用**（见第三节）。
若已被占用，需要先与用户确认更换端口，**不得直接终止占用进程**。

---

## 二、文件清单

| 文件 | 用途 |
|---|---|
| `nginx/smoking-monitoring-system.conf` | Nginx 站点配置（监听 18083） |
| `systemd/smoking-monitoring-system-api.service` | 后端 systemd 服务单元 |
| `deploy.sh` | 一键部署脚本 |

---

## 三、部署前检查

```bash
# 1. 确认端口未被占用
ss -lntp | grep -E ':(18083|18084)\b' || echo "18083 / 18084 均空闲"

# 2. 确认 Nginx 配置名未冲突
ls /etc/nginx/conf.d/ | grep smoking-monitoring-system || echo "无同名配置"

# 3. 确认服务名未冲突
systemctl list-unit-files | grep smoking-monitoring-system || echo "无同名服务"
```

**任一检查不通过时不要继续**，先确认占用情况再决定处理方式。

---

## 四、部署步骤

### 4.1 准备服务器目录

```bash
mkdir -p ~/apps/smoking-monitoring-system
mkdir -p /var/www/smoking-monitoring-system
```

### 4.2 部署后端

```bash
# 上传源码
rsync -av --exclude '__pycache__' --exclude 'data' \
      backend/ ubuntu@<服务器>:/tmp/smoking-be/

# 在服务器上放置并建立虚拟环境
ssh ubuntu@<服务器>
cp -r /tmp/smoking-be/. ~/apps/smoking-monitoring-system/backend/
cd ~/apps/smoking-monitoring-system
python3 -m venv venv
./venv/bin/pip install -r backend/requirements.txt
```

### 4.3 部署前端

前端在**本地构建**后上传产物（服务器通常没有 Node 环境）：

```bash
# 本地
cd frontend && npm run build

# 上传产物
rsync -av frontend/dist/ ubuntu@<服务器>:/var/www/smoking-monitoring-system/dist/
sudo chmod -R a+rX /var/www/smoking-monitoring-system
```

### 4.4 安装 systemd 服务

```bash
sudo cp ~/apps/smoking-monitoring-system/deployment/systemd/smoking-monitoring-system-api.service \
        /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now smoking-monitoring-system-api
systemctl status smoking-monitoring-system-api
```

服务单元里已设置 `SMOKING_RUN_MODE=submission_static`，
正式提交版使用固定快照数据源。

### 4.5 安装 Nginx 配置

```bash
sudo cp ~/apps/smoking-monitoring-system/deployment/nginx/smoking-monitoring-system.conf \
        /etc/nginx/conf.d/

# 必须先校验语法，通过后才重载
sudo nginx -t
sudo systemctl reload nginx
```

> **重要**：只新增这一个文件，不修改任何已有配置。
> `nginx -t` 不通过时不要 reload，直接删除刚新增的文件即可完整回滚。

---

## 五、部署后验证

```bash
# 1. 后端只监听回环
ss -lntp | grep 18084        # 应显示 127.0.0.1:18084

# 2. 本机接口
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18084/api/health

# 3. 经 Nginx 访问
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18083/
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18083/api/health
curl -s -o /dev/null -w '%{http_code}\n' \
     http://127.0.0.1:18083/images/main-monitor-static.png

# 4. 数据固定性（间隔 2 秒请求两次，核心字段应一致）
curl -s http://127.0.0.1:18083/api/realtime | head -c 400
sleep 2
curl -s http://127.0.0.1:18083/api/realtime | head -c 400

# 5. 公网访问（在本地执行）
curl -s -o /dev/null -w '%{http_code}\n' http://<服务器>:18083/
```

### 回归检查

部署完成后确认**原有服务未受影响**：

```bash
# 服务器上已有站点的 Nginx 配置未被修改
ls -l /etc/nginx/conf.d/
# 已有服务仍在运行
systemctl list-units --type=service --state=running | grep -i smoking
```

---

## 六、运维命令

```bash
# 查看服务状态
systemctl status smoking-monitoring-system-api

# 查看日志
journalctl -u smoking-monitoring-system-api -n 100 --no-pager
journalctl -u smoking-monitoring-system-api -f

# 重启（例如更新后端代码后）
sudo systemctl restart smoking-monitoring-system-api

# 更新前端产物后无需重启服务，Nginx 直接读文件
```

---

## 七、回滚

本平台的所有改动都是**新增**文件，回滚只需删除它们：

```bash
# 停止并禁用服务
sudo systemctl disable --now smoking-monitoring-system-api
sudo rm /etc/systemd/system/smoking-monitoring-system-api.service
sudo systemctl daemon-reload

# 删除 Nginx 配置并重载
sudo rm /etc/nginx/conf.d/smoking-monitoring-system.conf
sudo nginx -t && sudo systemctl reload nginx

# 目录可按需保留或删除
rm -rf ~/apps/smoking-monitoring-system
sudo rm -rf /var/www/smoking-monitoring-system
```

因为不涉及任何已有文件的修改，回滚不会影响服务器上的其它项目。

---

## 八、后续接入现场设备

当前部署使用固定快照数据源（`SMOKING_RUN_MODE=submission_static`）。
接入现场设备后：

1. 实现数据源适配器（见项目根 README 第 8.3 节）；
2. 修改 systemd 服务单元中的 `SMOKING_RUN_MODE`；
3. 更新前端监控画面来源；
4. `sudo systemctl daemon-reload && sudo systemctl restart smoking-monitoring-system-api`。
