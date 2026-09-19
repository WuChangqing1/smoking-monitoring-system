#!/usr/bin/env bash
# 最终状态核对：新提交版与旧展示版并行运行、互不影响
set -uo pipefail

echo "=== systemd 服务 ==="
for s in smoking-monitor-api smoking-monitoring-system-api nginx; do
  printf '  %-38s %s\n' "$s" "$(systemctl is-active "$s" 2>/dev/null || echo '未知')"
done

echo
echo "=== 监听端口 ==="
sudo -n ss -lntp 2>/dev/null | grep -E ':(18081|18082|18083|18084)\b' | awk '{print "  " $4 "  " $6}' | sort

echo
echo "=== Nginx 配置文件（新增 vs 已有）==="
ls -1 /etc/nginx/conf.d/*.conf 2>/dev/null | sed 's/^/  /'

echo
echo "=== 独立目录 ==="
printf '  新应用目录 : %s\n' "$(du -sh "$HOME/apps/smoking-monitoring-system" 2>/dev/null | cut -f1)"
printf '  新前端目录 : %s\n' "$(sudo -n du -sh /var/www/smoking-monitoring-system 2>/dev/null | cut -f1)"
printf '  旧应用目录 : %s\n' "$(du -sh "$HOME/apps/smoking-monitor" 2>/dev/null | cut -f1)"
printf '  旧前端目录 : %s\n' "$(sudo -n du -sh /var/www/smoking-monitor 2>/dev/null | cut -f1)"

echo
echo "=== 数据库隔离（各自独立）==="
printf '  新提交版 DB: %s\n' "$(ls -l "$HOME/apps/smoking-monitoring-system/backend/data/"*.db 2>/dev/null | awk '{print $5" bytes  "$9}' || echo '未生成（使用默认路径）')"
printf '  旧展示版 DB: %s\n' "$(ls -l "$HOME/apps/smoking-monitor/backend/data/"*.db 2>/dev/null | awk '{print $5" bytes  "$9}' || echo '未生成')"

echo
echo "=== 端口归属确认 ==="
printf '  %-24s %s\n' "18081（旧后端，回环）" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 6 http://127.0.0.1:18081/api/health)"
printf '  %-24s %s\n' "18082（旧展示版）" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 6 http://127.0.0.1:18082/)"
printf '  %-24s %s\n' "18083（新提交版）" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 6 http://127.0.0.1:18083/)"
printf '  %-24s %s\n' "18084（新后端，回环）" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 6 http://127.0.0.1:18084/api/health)"
