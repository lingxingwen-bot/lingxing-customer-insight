#!/usr/bin/env bash
# 客户洞察分析系统 · 本地一键启动（默认 http://127.0.0.1:8765 ，可传端口：./start.sh 8800）
cd "$(dirname "$0")"
exec python3 app/server.py "$@"
