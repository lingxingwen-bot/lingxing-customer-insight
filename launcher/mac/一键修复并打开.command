#!/bin/bash
# 客户洞察分析系统 · macOS 一键修复并打开
# 用途：清除 macOS 下载隔离属性，校验（必要时本机重新 ad-hoc 签名）并打开 App。
# 说明：这是本机 ad-hoc 签名，不等同于 Apple Developer ID 开发者签名与公证；
#       未配置 Developer ID 时，分发 ad-hoc App 可用本脚本绕过「已损坏，移到废纸篓」。

set -u
export PATH="/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

APP="${CI_APP_PATH:-}"
DIR="$(cd "$(dirname "$0")" && pwd)"

if [ -z "$APP" ]; then
  for c in \
    "/Applications/客户洞察分析系统.app" \
    "$HOME/Applications/客户洞察分析系统.app" \
    "$DIR/客户洞察分析系统.app" \
    "/Volumes/客户洞察分析系统/客户洞察分析系统.app"
  do
    if [ -d "$c" ]; then APP="$c"; break; fi
  done
fi

if [ -z "$APP" ] || [ ! -d "$APP" ]; then
  APP="$(osascript -e 'POSIX path of (choose application with prompt "请选择「客户洞察分析系统.app」")' 2>/dev/null || true)"
fi

if [ -z "$APP" ] || [ ! -d "$APP" ]; then
  echo "未找到「客户洞察分析系统.app」。"
  echo "请先把 DMG 里的「客户洞察分析系统.app」拖到「应用程序」文件夹，再重新双击本文件。"
  echo ""
  read -n 1 -s -r -p "按任意键关闭窗口..."
  exit 1
fi
APP="${APP%/}"

# 如果 App 还在只读的 DMG 挂载卷里，先复制到 /Applications
case "$APP" in
  /Volumes/*)
    echo "检测到 App 还在 DMG 中，先复制到 /Applications ..."
    DEST="/Applications/客户洞察分析系统.app"
    if ! ditto "$APP" "$DEST" 2>/dev/null; then
      osascript -e "do shell script \"ditto '${APP}' '${DEST}'\" with administrator privileges" >/dev/null 2>&1 || true
    fi
    if [ -d "$DEST" ]; then APP="$DEST"; fi
    ;;
esac

echo "目标 App：$APP"

echo "1/4 退出正在运行的旧版本..."
osascript -e 'tell application "客户洞察分析系统" to quit' >/dev/null 2>&1 || true
pkill -x CustomerInsight 2>/dev/null || true
sleep 1

echo "2/4 清除 macOS 下载隔离属性（com.apple.quarantine）..."
if ! xattr -dr com.apple.quarantine "$APP" 2>/dev/null; then
  osascript -e "do shell script \"xattr -dr com.apple.quarantine '${APP}'\" with administrator privileges" >/dev/null 2>&1 || true
fi

echo "3/4 校验 App 签名..."
if ! /usr/bin/codesign --verify --deep --strict "$APP" >/dev/null 2>&1; then
  echo "签名校验未通过，正在本机重新进行 ad-hoc 签名..."
  /usr/bin/xattr -cr "$APP" 2>/dev/null || true
  if ! /usr/bin/codesign --force --deep --sign - "$APP" >/dev/null 2>&1; then
    echo "本机重新签名失败。请确认 App 位于 /Applications，或当前用户对 App 有写入权限。"
    echo ""
    read -n 1 -s -r -p "按任意键关闭窗口..."
    exit 1
  fi
  xattr -dr com.apple.quarantine "$APP" 2>/dev/null || true
fi

if ! /usr/bin/codesign --verify --deep --strict "$APP" >/dev/null 2>&1; then
  echo "签名校验仍失败，请重新从 GitHub 下载 DMG 后再试。"
  echo ""
  read -n 1 -s -r -p "按任意键关闭窗口..."
  exit 1
fi
echo "签名校验通过（本机 ad-hoc 签名；未做 Apple 公证）。"

echo "4/4 打开 App..."
if [ "${CI_NO_OPEN:-0}" = "1" ]; then
  echo "CI_NO_OPEN=1，跳过打开。"
else
  open "$APP"
fi

if [ "${CI_NO_OPEN:-0}" != "1" ]; then
  echo ""
  echo "如果仍弹窗提示「已损坏」："
  echo "  到 系统设置 → 隐私与安全性 → 底部点「仍要打开」，或右键 App 选择「打开」。"
  echo ""
  read -n 1 -s -r -p "处理完成，按任意键关闭窗口..."
fi
exit 0
