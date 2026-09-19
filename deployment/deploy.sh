#!/usr/bin/env bash
#
# 烟厂制丝线物流智能监控与多模态预警平台 —— 部署脚本
#
# 设计原则：
#   * 不覆盖、不修改服务器上任何已有项目
#   * 不 kill 不认识的进程、不删除其他项目、不改动已有 Nginx server 块
#   * 使用独立端口 + 独立目录 + 独立 conf 文件 + 独立服务名
#   * SSH / 口令等敏感信息全部走环境变量或 ssh config 别名，绝不写死在仓库里
#
# ══════════════════════════════════════════════════════════════════════════
#  目标服务器实测结论（110.42.236.65 / VM-0-11-ubuntu / Ubuntu 22.04）
# ══════════════════════════════════════════════════════════════════════════
#
#   1) 服务器 Node 为 v12 且无 npm → **前端必须本地构建**，只上传 dist
#   2) 服务器 pip 走华为云镜像 → 后端依赖在服务器上安装
#   3) ubuntu 用户具备免密 sudo → 用系统级 systemd + 系统 Nginx
#   4) 本平台对外端口 18083（已在云安全组放行）
#      后端只监听回环 127.0.0.1:18084，不需要放行
#
# ══════════════════════════════════════════════════════════════════════════
#
# ── 用法 ───────────────────────────────────────────────────────────────
#   ./deploy.sh --check          只做部署前检查（端口/配置/服务是否冲突）
#   ./deploy.sh --build-only     只本地构建前端
#   ./deploy.sh --remote         只做服务器侧安装（假设产物已上传）
#   ./deploy.sh                  完整流程：检查 → 构建 → 上传 → 安装 → 探活
#
# ── 可覆盖的环境变量 ───────────────────────────────────────────────────
#   SSH_HOST     ssh 别名或主机          默认 fengz
#   APP_DIR      服务器后端目录          默认 $HOME/apps/smoking-monitoring-system
#   WWW_DIR      服务器前端目录          默认 /var/www/smoking-monitoring-system
#   API_PORT     后端监听端口            默认 18084（仅回环，不对公网）
#   WEB_PORT     Nginx 对外端口          默认 18083
#   SERVICE      systemd 服务名          默认 smoking-monitoring-system-api
#   NGINX_CONF   Nginx 配置文件名        默认 smoking-monitoring-system.conf

set -euo pipefail

SSH_HOST="${SSH_HOST:-fengz}"
APP_DIR="${APP_DIR:-\$HOME/apps/smoking-monitoring-system}"
WWW_DIR="${WWW_DIR:-/var/www/smoking-monitoring-system}"
API_PORT="${API_PORT:-18084}"
WEB_PORT="${WEB_PORT:-18083}"
SERVICE="${SERVICE:-smoking-monitoring-system-api}"
NGINX_CONF="${NGINX_CONF:-smoking-monitoring-system.conf}"

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

MODE="full"
case "${1:-}" in
  --check)      MODE="check" ;;
  --build-only) MODE="build" ;;
  --remote)     MODE="remote" ;;
  -h|--help)    sed -n '2,45p' "$0"; exit 0 ;;
  "")           ;;
  *) echo "未知参数: $1" >&2; exit 2 ;;
esac

log()  { printf '\033[32m[deploy]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[warn ]\033[0m %s\n' "$*"; }
die()  { printf '\033[31m[error]\033[0m %s\n' "$*" >&2; exit 1; }

ssh_run() { ssh -o BatchMode=yes -o ConnectTimeout=20 "$SSH_HOST" "$@"; }

# ---------------------------------------------------------------------------
# 1. 部署前检查：端口 / 配置 / 服务名是否与已有项目冲突
# ---------------------------------------------------------------------------
check_remote() {
  log "===== 部署前检查（$SSH_HOST）====="

  log "检查端口是否空闲"
  for port in "$API_PORT" "$WEB_PORT"; do
    if ssh_run "ss -lnt 2>/dev/null | grep -q ':${port} '"; then
      die "端口 ${port} 已被占用。请设置 API_PORT / WEB_PORT 为其它空闲端口后重试（不要终止不认识的进程）。"
    fi
    log "端口 ${port} 空闲 ✓"
  done

  log "检查 Nginx 配置名是否冲突"
  if ssh_run "test -e /etc/nginx/conf.d/${NGINX_CONF}"; then
    die "服务器上已存在 /etc/nginx/conf.d/${NGINX_CONF}。请先确认它的归属，不要直接覆盖。"
  fi
  log "配置名 ${NGINX_CONF} 可用 ✓"

  log "检查 systemd 服务名是否冲突"
  if ssh_run "systemctl list-unit-files 2>/dev/null | grep -q '^${SERVICE}\\.service'"; then
    die "服务器上已存在服务 ${SERVICE}。请先确认它的归属，不要直接覆盖。"
  fi
  log "服务名 ${SERVICE} 可用 ✓"

  log "===== 检查通过 ====="
}

# ---------------------------------------------------------------------------
# 2. 本地构建前端（服务器 Node 版本过旧，不能依赖服务器构建）
# ---------------------------------------------------------------------------
build_frontend() {
  log "本地构建前端（node $(node --version)）"
  ( cd "$REPO_DIR/frontend" && npm run build )
  [ -f "$REPO_DIR/frontend/dist/index.html" ] || die "构建失败：未生成 frontend/dist/index.html"
  log "构建完成：$(du -sh "$REPO_DIR/frontend/dist" | cut -f1)"
}

# ---------------------------------------------------------------------------
# 3. 上传产物
# ---------------------------------------------------------------------------
upload() {
  log "创建服务器目录"
  ssh_run "mkdir -p '$APP_DIR'/backend '$APP_DIR'/data '$WWW_DIR'/dist" \
    || die "目录创建失败（请确认 \$HOME 可写）"

  log "上传后端代码"
  scp -q -r -o BatchMode=yes \
    "$REPO_DIR/backend/app" \
    "$REPO_DIR/backend/tests" \
    "$REPO_DIR/backend/requirements.txt" \
    "$REPO_DIR/backend/pytest.ini" \
    "$SSH_HOST:$APP_DIR/backend/" 2>/dev/null \
    || die "后端代码上传失败"

  log "上传部署配置（供服务器侧安装使用）"
  scp -q -r -o BatchMode=yes "$REPO_DIR/deployment" "$SSH_HOST:$APP_DIR/" \
    || die "部署配置上传失败"

  log "上传前端产物"
  # 前端文件数较多，用 tar 打包传输更稳妥
  ( cd "$REPO_DIR/frontend" && tar czf - dist ) \
    | ssh_run "tar xzf - -C '$WWW_DIR' --overwrite" \
    || die "前端产物上传失败"

  log "校验关键文件"
  ssh_run "test -f '$APP_DIR/backend/app/main.py' && echo '  backend/app/main.py OK' || echo '  backend/app/main.py MISSING'"
  ssh_run "test -f '$WWW_DIR/dist/index.html' && echo '  dist/index.html OK' || echo '  dist/index.html MISSING'"
}

# ---------------------------------------------------------------------------
# 4. 服务器侧安装：Python 环境 / Nginx / systemd
# ---------------------------------------------------------------------------
install_remote() {
  log "创建 Python 虚拟环境并安装依赖（pip 走服务器已配置的镜像）"
  ssh_run "set -e
    cd '$APP_DIR'
    [ -x venv/bin/python ] || python3 -m venv venv
    ./venv/bin/pip install --upgrade pip -q
    ./venv/bin/pip install -r backend/requirements.txt -q
    ./venv/bin/python -c 'import fastapi, uvicorn; print(\"  fastapi\", fastapi.__version__, \"| uvicorn\", uvicorn.__version__)'
  " || die "后端依赖安装失败"

  log "写入 Nginx 站点配置（新增独立文件，不触碰已有配置）"
  scp -q -o BatchMode=yes "$REPO_DIR/deployment/nginx/${NGINX_CONF}" \
    "$SSH_HOST:/tmp/${NGINX_CONF}"
  ssh_run "sed -i 's/\r\$//' /tmp/${NGINX_CONF}
    sudo cp /tmp/${NGINX_CONF} /etc/nginx/conf.d/${NGINX_CONF}
    sudo nginx -t" || {
      warn "Nginx 配置校验失败，回滚刚新增的文件"
      ssh_run "sudo rm -f /etc/nginx/conf.d/${NGINX_CONF}"
      die "Nginx 配置校验失败，已删除新增配置；未 reload，旧站点不受影响"
    }

  log "写入 systemd 服务单元"
  scp -q -o BatchMode=yes \
    "$REPO_DIR/deployment/systemd/${SERVICE}.service" \
    "$SSH_HOST:/tmp/${SERVICE}.service"
  ssh_run "sed -i 's/\r\$//' /tmp/${SERVICE}.service
    sudo cp /tmp/${SERVICE}.service /etc/systemd/system/${SERVICE}.service
    sudo systemctl daemon-reload
    sudo systemctl enable --now ${SERVICE}
    sudo systemctl restart ${SERVICE}
    sleep 2
    systemctl is-active --quiet ${SERVICE} && echo '  服务运行中 ✓' || { echo '  服务启动失败'; sudo journalctl -u ${SERVICE} -n 30 --no-pager; exit 1; }" \
    || die "systemd 服务启动失败"

  log "重载 Nginx"
  ssh_run "sudo systemctl reload nginx && echo '  nginx reloaded ✓'"
}

# ---------------------------------------------------------------------------
# 5. 探活
# ---------------------------------------------------------------------------
verify() {
  log "===== 部署验证 ====="
  local ok=0
  for url in "http://127.0.0.1:${API_PORT}/api/health" \
             "http://127.0.0.1:${WEB_PORT}/api/health" \
             "http://127.0.0.1:${WEB_PORT}/" \
             "http://127.0.0.1:${WEB_PORT}/images/main-monitor-static.png"; do
    if ssh_run "curl -fsS --max-time 6 '$url' >/dev/null 2>&1"; then
      log "OK   $url"
      ok=$((ok + 1))
    else
      warn "FAIL $url"
    fi
  done

  log "关键接口抽查"
  ssh_run "for ep in /api/system/status /api/realtime /api/realtime/history /api/devices /api/alarms /api/prediction /api/knowledge; do
      code=\$(curl -s -o /dev/null -w '%{http_code}' --max-time 8 'http://127.0.0.1:${WEB_PORT}'\$ep)
      printf '  %-26s %s\n' \"\$ep\" \"\$code\"
    done"

  log "固定性抽查（间隔 2 秒取两次读数，应完全一致）"
  ssh_run "
    a=\$(curl -s --max-time 8 http://127.0.0.1:${WEB_PORT}/api/realtime | md5sum | cut -d' ' -f1)
    sleep 2
    b=\$(curl -s --max-time 8 http://127.0.0.1:${WEB_PORT}/api/realtime | md5sum | cut -d' ' -f1)
    [ \"\$a\" = \"\$b\" ] && echo '  两次响应一致 ✓' || echo '  !! 两次响应不同，数据可能在变化'"

  log "后端仅监听回环检查"
  ssh_run "ss -lnt 2>/dev/null | grep ':${API_PORT} ' | grep -q '127.0.0.1' \
      && echo '  后端只监听 127.0.0.1 ✓' \
      || echo '  !! 后端监听地址异常，请检查'"

  [ "$ok" -ge 4 ] || die "部分探活失败，请检查 Nginx 配置与后端日志"
  log "对外访问地址: http://<服务器IP>:${WEB_PORT}/"
  log "部署完成 ✓"
}

# ---------------------------------------------------------------------------
case "$MODE" in
  check)  check_remote ;;
  build)  build_frontend ;;
  remote) install_remote; verify ;;
  full)
    check_remote
    build_frontend
    upload
    install_remote
    verify
    ;;
esac
