#!/usr/bin/env bash
# 把 launcher/mac 下的 App Bundle 同步到仓库根目录「客户洞察分析系统.app」
set -e
cd "$(dirname "$0")"
DEST="../../客户洞察分析系统.app"
rm -rf "$DEST"
cp -R "客户洞察分析系统.app" "$DEST"
chmod +x "$DEST/Contents/MacOS/launcher"
mkdir -p "$DEST/Contents/Resources"
cp ../icon/AppIcon.icns "$DEST/Contents/Resources/AppIcon.icns"
/usr/bin/plutil -lint "$DEST/Contents/Info.plist" >/dev/null
echo "已生成：$(cd ../.. && pwd)/客户洞察分析系统.app"
