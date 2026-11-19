#!/bin/bash
# 一键执行：用 caffeinate 阻止显示器/系统睡眠，避免熄屏导致页面加载超时
cd "$(dirname "$0")" || exit 1
exec /usr/bin/caffeinate -dimsu python3 scripts/run_flow.py "$@"
