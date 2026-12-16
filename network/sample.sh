#!/bin/sh
set -eu
printf 'CPU '; head -n 1 /proc/stat
printf 'MEM '; awk '/^MemTotal:/{t=$2} /^MemAvailable:/{a=$2} END{print t,a}' /proc/meminfo
printf 'LOAD '; cut -d' ' -f1-3 /proc/loadavg
printf 'NET '; awk -v nic="${PULSE_NIC:-}" 'NR>2 {gsub(":"," " ); if ($1!="lo" && (nic=="" || $1==nic)) {r+=$2;t+=$10}} END{printf "%.0f %.0f\n",r,t}' /proc/net/dev
if command -v nvidia-smi >/dev/null 2>&1; then
  nvidia-smi --query-gpu=index,name,utilization.gpu,memory.used,memory.total,temperature.gpu --format=csv,noheader,nounits 2>/dev/null | sed 's/^/GPU /' || true
fi

awk '/^Tcp:/ {if (!seen++) {for(i=2;i<=NF;i++) idx[$i]=i}
else if(idx["CurrEstab"] && idx["OutSegs"] && idx["RetransSegs"])
print "TCP",$(idx["CurrEstab"]),$(idx["OutSegs"]),$(idx["RetransSegs"])}' /proc/net/snmp
