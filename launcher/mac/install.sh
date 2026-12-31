#!/usr/bin/env bash
# 安装「客户洞察分析系统.app」到 /Applications，并迁移当前仓库的数据（仅首次）。
# 用法：bash launcher/mac/install.sh [--no-build]
set -euo pipefail
cd "$(dirname "$0")"

ROOT="$(cd ../.. && pwd)"
APP_SRC="$ROOT/客户洞察分析系统.app"
APP_DEST="/Applications/客户洞察分析系统.app"
SUPPORT="$HOME/Library/Application Support/LingxingCustomerInsight/data"
REBUILD=1
if [ "${1:-}" = "--no-build" ]; then REBUILD=0; fi

if [ "$REBUILD" = "1" ] || [ ! -x "$APP_SRC/Contents/MacOS/CustomerInsight" ]; then
  bash "$ROOT/launcher/mac/build.sh"
fi

echo "关闭正在运行的旧版本…"
/usr/bin/osascript -e 'tell application "客户洞察分析系统" to quit' >/dev/null 2>&1 || true
pkill -f "$APP_DEST/Contents/MacOS/CustomerInsight" 2>/dev/null || true
pkill -f "$APP_DEST/Contents/Resources/backend/app/server.py" 2>/dev/null || true
sleep 0.6

echo "安装应用到 $APP_DEST …"
rm -rf "$APP_DEST"
/usr/bin/ditto "$APP_SRC" "$APP_DEST"
/usr/bin/codesign --verify --deep --strict "$APP_DEST"

mkdir -p "$SUPPORT"
if [ ! -f "$SUPPORT/app.db" ] && [ -f "$ROOT/app/data/app.db" ]; then
  echo "首次安装：迁移现有数据到 $SUPPORT …"
  # 用 SQLite 在线备份，避免直接复制 WAL 中的未落盘数据
  /usr/bin/sqlite3 "$ROOT/app/data/app.db" ".backup '$SUPPORT/app.db'"
  if [ -f "$ROOT/app/data/settings.json" ]; then
    cp "$ROOT/app/data/settings.json" "$SUPPORT/settings.json"
    chmod 600 "$SUPPORT/settings.json"
  fi
else
  echo "保留已有应用数据：$SUPPORT"
fi

echo "启动应用…"
/usr/bin/open -na "$APP_DEST"
echo "已安装并启动：$APP_DEST"
