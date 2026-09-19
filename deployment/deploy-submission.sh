#!/usr/bin/env bash
# 部署正式提交版（smoking-monitoring-system）
#
# 严格约束：
#   * 只新增文件，不修改服务器上任何已有配置或服务
#   * 使用独立端口 18083（对外）/ 18084（后端回环）
#   * 不 kill 任何进程、不停止任何已有服务
set -euo pipefail

APP_DIR="$HOME/apps/smoking-monitoring-system"
WWW_DIR="/var/www/smoking-monitoring-system"
SERVICE="smoking-monitoring-system-api"
NGINX_CONF="smoking-monitoring-system.conf"
API_PORT=18084
WEB_PORT=18083

echo "=== 0. 前置检查 ==="
for port in "$API_PORT" "$WEB_PORT"; do
  if ss -lnt 2>/dev/null | grep -q ":${port} "; then
    echo "  !! 端口 ${port} 已被占用，停止部署" >&2
    ss -lntp 2>/dev/null | grep ":${port} " >&2
    exit 1
  fi
  echo "  端口 ${port} 空闲 ✓"
done
if [ -e "/etc/nginx/conf.d/${NGINX_CONF}" ]; then
  echo "  !! /etc/nginx/conf.d/${NGINX_CONF} 已存在，停止部署" >&2
  exit 1
fi
echo "  Nginx 配置名可用 ✓"

echo
echo "=== 1. 创建独立目录 ==="
mkdir -p "$APP_DIR/backend" "$APP_DIR/data"
sudo -n mkdir -p "$WWW_DIR/dist"
echo "  $APP_DIR"
echo "  $WWW_DIR"

echo
echo "=== 2. 放置后端源码 ==="
rm -rf "$APP_DIR/backend/app" "$APP_DIR/backend/tests"
cp -r /tmp/sub-be/app "$APP_DIR/backend/"
cp -r /tmp/sub-be/tests "$APP_DIR/backend/"
cp /tmp/sub-be/requirements.txt /tmp/sub-be/pytest.ini /tmp/sub-be/.env.example "$APP_DIR/backend/"
find "$APP_DIR/backend" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
printf '  Python 文件数: %s\n' "$(find "$APP_DIR/backend/app" -name '*.py' | wc -l)"

echo
echo "=== 3. 放置前端产物 ==="
sudo -n rm -rf "$WWW_DIR/dist"
sudo -n mkdir -p "$WWW_DIR/dist"
sudo -n cp -r /tmp/sub-dist/. "$WWW_DIR/dist/"

echo
echo "=== 4. 创建虚拟环境并安装依赖 ==="
cd "$APP_DIR"
[ -x venv/bin/python ] || python3 -m venv venv
./venv/bin/pip install --upgrade pip -q
./venv/bin/pip install -r backend/requirements.txt -q
./venv/bin/python -c 'import fastapi, uvicorn; print("  fastapi", fastapi.__version__, "| uvicorn", uvicorn.__version__)'

echo
echo "=== 5. 安装 systemd 服务（新服务，不影响已有服务）==="
sed -i 's/\r$//' /tmp/sub-deploy/systemd/${SERVICE}.service
sudo -n cp /tmp/sub-deploy/systemd/${SERVICE}.service /etc/systemd/system/
sudo -n systemctl daemon-reload
sudo -n systemctl enable --now ${SERVICE}
sudo -n systemctl restart ${SERVICE}
sleep 3
if systemctl is-active --quiet ${SERVICE}; then
  echo "  服务运行中 ✓"
  sudo -n journalctl -u ${SERVICE} -n 5 --no-pager | grep -E '已就绪|知识库' | sed 's/^/  /' || true
else
  echo "  !! 服务启动失败" >&2
  sudo -n journalctl -u ${SERVICE} -n 30 --no-pager >&2
  exit 1
fi

echo
echo "=== 6. 安装 Nginx 配置（新增独立文件）==="
sed -i 's/\r$//' /tmp/sub-deploy/nginx/${NGINX_CONF}
sudo -n cp /tmp/sub-deploy/nginx/${NGINX_CONF} /etc/nginx/conf.d/
if sudo -n nginx -t; then
  sudo -n systemctl reload nginx
  echo "  nginx reloaded ✓"
else
  echo "  !! Nginx 配置校验失败，回滚新增文件" >&2
  sudo -n rm -f "/etc/nginx/conf.d/${NGINX_CONF}"
  echo "  已删除新增配置，未 reload，旧站点不受影响" >&2
  exit 1
fi

echo
echo "=== 7. 权限修正 ==="
sudo -n chmod -R a+rX "$WWW_DIR"
sudo -n find "$WWW_DIR" -type d -exec chmod 755 {} +
sudo -n find "$WWW_DIR" -type f -exec chmod 644 {} +

echo
echo "=== 8. 验证（新入口）==="
for u in / /api/health /images/main-monitor-static.png; do
  printf '  %-34s %s\n' "$u" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "http://127.0.0.1:${WEB_PORT}${u}")"
done
printf '  %-34s %s\n' "静态图 content-type" "$(curl -s -o /dev/null -w '%{content_type}' --max-time 15 "http://127.0.0.1:${WEB_PORT}/images/main-monitor-static.png")"

echo
echo "  关键接口:"
for ep in /api/system/status /api/realtime /api/realtime/history /api/devices /api/alarms /api/prediction /api/knowledge; do
  printf '    %-28s %s\n' "$ep" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "http://127.0.0.1:${WEB_PORT}${ep}")"
done

echo
echo "=== 9. 固定性验证（间隔 2 秒两次请求应完全一致）==="
A=$(curl -s --max-time 10 "http://127.0.0.1:${WEB_PORT}/api/realtime")
sleep 2
B=$(curl -s --max-time 10 "http://127.0.0.1:${WEB_PORT}/api/realtime")
if [ "$A" = "$B" ]; then echo "  两次响应完全一致 ✓"; else echo "  !! 两次响应不同，数据可能在变化"; fi

echo
echo "=== 10. 后端仅监听回环 ==="
if ss -lnt 2>/dev/null | grep ":${API_PORT} " | grep -q '127.0.0.1'; then
  echo "  后端只监听 127.0.0.1:${API_PORT} ✓"
else
  echo "  !! 后端监听地址异常" >&2
  ss -lntp 2>/dev/null | grep ":${API_PORT} " >&2 || true
fi

echo
echo "=== 11. 已有项目回归（必须全部正常）==="
printf '  %-38s %s\n' "展示版 18082（本机）" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 http://127.0.0.1:18082/)"
printf '  %-38s %s\n' "展示版 /smoking/（本机带 Host）" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 -H 'Host: 110.42.236.65' http://127.0.0.1/smoking/)"
printf '  %-38s %s\n' "展示版后端 18081（回环）" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 http://127.0.0.1:18081/api/health)"
printf '  %-38s %s\n' "fitness(80)" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 -H 'Host: 110.42.236.65' http://127.0.0.1/)"
printf '  %-38s %s\n' "ccqspace.site(443)" "$(curl -s -o /dev/null -w '%{http_code}' -k --max-time 10 -H 'Host: ccqspace.site' https://127.0.0.1/)"
echo
printf '  %-38s %s\n' "已有 smoking-monitor-api 服务" "$(systemctl is-active smoking-monitor-api)"
printf '  %-38s %s\n' "新 smoking-monitoring-system-api" "$(systemctl is-active ${SERVICE})"

echo
echo "部署完成。对外地址: http://<服务器IP>:${WEB_PORT}/"
