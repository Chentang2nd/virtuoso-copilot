#!/bin/bash
# 启动 socat 桥：WSL Unix socket → TCP 7777
pkill socat 2>/dev/null || true
tmux kill-session -t socat_bridge 2>/dev/null || true
tmux new-session -d -s socat_bridge 'socat TCP-LISTEN:7777,reuseaddr,fork UNIX-CONNECT:/tmp/skill-server-default.sock'
sleep 1
ss -tlnp | grep 7777 && echo "socat bridge OK: port 7777 ready" || echo "socat start failed"
