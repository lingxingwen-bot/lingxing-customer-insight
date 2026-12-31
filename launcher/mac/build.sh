#!/usr/bin/env bash
# 构建独立、可安装的 macOS 应用「客户洞察分析系统.app」
# - 原生 Swift 主程序 + 内置 WKWebView 窗口（不依赖终端 / 外部浏览器）
# - 内置 Python 运行时（python-build-standalone，纯标准库，不需要用户装 Python）
# - 内置后端源码、静态页面和 wecom-local 可执行文件
# - 数据目录由 App 自动使用 ~/Library/Application Support/LingxingCustomerInsight/data
# - 产出：仓库根目录 客户洞察分析系统.app + dist/客户洞察分析系统-0.29.6-macOS-arm64.dmg
set -euo pipefail
cd "$(dirname "$0")"

ROOT="$(cd ../.. && pwd)"
APP="${APP_OUT:-$ROOT/客户洞察分析系统.app}"
VERSION="0.29.6"
PY_VERSION="3.12.16"
PY_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-${PY_VERSION}%2B20261215-aarch64-apple-darwin-install_only_stripped.tar.gz"
CACHE="${HOME}/Library/Caches/LingxingCustomerInsightBuild"
PY_TAR="${CACHE}/cpython-${PY_VERSION}-aarch64-apple-darwin-install_only.tar.gz"
PY_DIR="${CACHE}/python-preview/python"
WECOM_SRC="${WECOM_BIN:-$HOME/.local/bin/wecom-local}"

if [ "$(uname -m)" != "arm64" ]; then
  echo "当前构建脚本面向 Apple Silicon（arm64）。" >&2
  exit 1
fi
if [ ! -x "$WECOM_SRC" ]; then
  echo "找不到 wecom-local：$WECOM_SRC（可用环境变量 WECOM_BIN 指定路径）" >&2
  exit 1
fi

echo "[1/6] 准备内置 Python 运行时…"
mkdir -p "$CACHE"
if [ ! -x "$PY_DIR/bin/python3" ]; then
  if [ ! -f "$PY_TAR" ]; then
    echo "下载 Python ${PY_VERSION}（python-build-standalone）…"
    curl -L --fail --max-time 300 "$PY_URL" -o "$PY_TAR"
  fi
  rm -rf "${CACHE}/python-preview"
  mkdir -p "${CACHE}/python-preview"
  tar -xzf "$PY_TAR" -C "${CACHE}/python-preview"
fi

echo "[2/6] 编译原生 Swift 启动器…"
# 回归守卫：WKWebView 必须实现 runOpenPanelWith，否则 App 内 <input type="file">（客户列表导入）点击无反应
if ! /usr/bin/grep -q 'runOpenPanelWith parameters: WKOpenPanelParameters' "$PWD/AppMain.swift"; then
  echo "构建中止：AppMain.swift 缺少 WKUIDelegate runOpenPanelWith 文件选择面板回调" >&2
  exit 1
fi
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources/bin" "$APP/Contents/Resources/backend"
/usr/bin/swiftc -O -swift-version 5 -parse-as-library -target arm64-apple-macos12.0 \
  -framework Cocoa -framework WebKit \
  "$PWD/AppMain.swift" -o "$APP/Contents/MacOS/CustomerInsight"
chmod +x "$APP/Contents/MacOS/CustomerInsight"
cp "$PWD/Info.plist" "$APP/Contents/Info.plist"
cp "$PWD/../icon/AppIcon.icns" "$APP/Contents/Resources/AppIcon.icns"
/usr/bin/plutil -lint "$APP/Contents/Info.plist" >/dev/null

echo "[3/6] 打包后端代码、静态资源与 wecom-local…"
BACKEND="$APP/Contents/Resources/backend/app"
mkdir -p "$BACKEND"
cp "$ROOT"/app/*.py "$BACKEND/"
cp -R "$ROOT/app/static" "$BACKEND/static"
if [ -d "$ROOT/app/templates" ]; then cp -R "$ROOT/app/templates" "$BACKEND/templates"; fi
if [ -d "$ROOT/app/win" ]; then cp -R "$ROOT/app/win" "$BACKEND/win"; fi
find "$BACKEND" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
cp "$WECOM_SRC" "$APP/Contents/Resources/bin/wecom-local"
chmod +x "$APP/Contents/Resources/bin/wecom-local"

echo "[4/6] 内置精简 Python 运行时…"
cp -R "$PY_DIR" "$APP/Contents/Resources/python"
PYROOT="$APP/Contents/Resources/python"
# 只保留本系统需要的标准库能力（HTTP/JSON/SQLite/SSL/邮件/日期/编码等），去掉 GUI 与测试文件
rm -rf \
  "$PYROOT/include" "$PYROOT/share" "$PYROOT/lib/pkgconfig" \
  "$PYROOT/lib/tcl9"* "$PYROOT/lib/tk9"* "$PYROOT/lib/itcl"* "$PYROOT/lib/thread"* \
  "$PYROOT/lib/python3.12/test" "$PYROOT/lib/python3.12/idlelib" \
  "$PYROOT/lib/python3.12/tkinter" "$PYROOT/lib/python3.12/turtledemo" \
  "$PYROOT/lib/python3.12/ensurepip" "$PYROOT/lib/python3.12/site-packages" \
  "$PYROOT/lib/python3.12/config-"* 2>/dev/null || true
find "$PYROOT" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true

echo "[5/6] ad-hoc 签名应用包…"
xattr -cr "$APP" 2>/dev/null || true
/usr/bin/codesign --force --deep --sign - "$APP" >/dev/null
/usr/bin/codesign --verify --deep --strict --verbose=2 "$APP" 2>&1 | tail -3

echo "[6/6] 生成 DMG 安装包…"
mkdir -p "$ROOT/dist"
STAGE="$ROOT/dist/.dmg_stage"
rm -rf "$STAGE"
mkdir -p "$STAGE"
/usr/bin/ditto "$APP" "$STAGE/客户洞察分析系统.app"
ln -s /Applications "$STAGE/Applications"
DMG="$ROOT/dist/客户洞察分析系统-${VERSION}-macOS-arm64.dmg"
rm -f "$DMG"
/usr/bin/hdiutil create -volname "客户洞察分析系统" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null
rm -rf "$STAGE"

echo "已生成应用：$APP"
echo "已生成安装包：$DMG"
du -sh "$APP" "$DMG"
