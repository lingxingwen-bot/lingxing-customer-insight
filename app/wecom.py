# -*- coding: utf-8 -*-
"""wecom-local CLI 封装。

说明：wecom-local 通过 LLDB attach 读取企业微信本地数据，同一时刻只能跑一个会话
（并发调用会报 "failed to read WeCom runtime"）。这里用全局锁串行化，并做一次重试。
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time

WECOM_BIN = os.environ.get("WECOM_BIN") or shutil.which("wecom-local") or os.path.expanduser("~/.local/bin/wecom-local")
_LOCK = threading.Lock()
PAGE_SIZE = 500           # 单次拉取条数（减少短时段同步的翻页次数；Windows 分支会用 wecom_win.PAGE_SIZE 覆盖）
FULL_HISTORY_ONCE = True  # macOS wecom-local 支持 `-n 0` 一次返回整群全部消息（长时段单次拉取；Windows 分支关闭）


class WecomError(RuntimeError):
    pass


def available():
    return os.path.exists(WECOM_BIN) and os.access(WECOM_BIN, os.X_OK)


def _container_readable():
    """macOS TCC：未授予「完全磁盘访问权限」时，读取企业微信容器会得到 Operation not permitted。"""
    tmp = os.path.expanduser("~/Library/Containers/com.tencent.WeWorkMac/Data/tmp")
    if not os.path.isdir(tmp):
        return True
    try:
        os.listdir(tmp)
        return True
    except PermissionError:
        return False
    except OSError:
        return True


PERMISSION_HINT = "请在 系统设置 → 隐私与安全性 → 完全磁盘访问权限 中开启「客户洞察分析系统」并重新打开应用"

# 这些错误与具体群无关，继续循环只会浪费几十秒到几分钟（且/或会被误报为成功）
_FATAL_MARKERS = (
    "Operation not permitted",
    "未找到 wecom-local",
    "failed to read WeCom runtime",
    "not running",
    "未检测到正在运行的企业微信",
    "企业微信未登录",
    "wecom-local 调用超时",
)


def is_fatal_error(message):
    s = str(message or "")
    return any(k in s for k in _FATAL_MARKERS)


def _run(args, timeout=240):
    if not available():
        raise WecomError("未找到 wecom-local（可用环境变量 WECOM_BIN 指定路径）")
    last_err = ""
    for attempt in range(2):
        with _LOCK:
            try:
                p = subprocess.run([WECOM_BIN] + args, capture_output=True, text=True, timeout=timeout)
            except subprocess.TimeoutExpired:
                last_err = "wecom-local 调用超时"
                continue
        if p.returncode == 0:
            try:
                return json.loads(p.stdout)
            except Exception as e:
                last_err = "输出不是合法 JSON: %s" % e
        else:
            last_err = (p.stderr or p.stdout or "").strip()[:300] or ("exit %s" % p.returncode)
            # 权限类错误重试没有意义，直接带上可操作的提示返回
            if "Operation not permitted" in last_err:
                last_err = last_err + "（" + PERMISSION_HINT + "）"
                break
        time.sleep(0.5)
    raise WecomError(last_err or "wecom-local 调用失败")


def doctor():
    if not available():
        return {"ok": False, "text": "未找到 wecom-local"}
    if not _container_readable():
        return {"ok": False, "text": "缺少完全磁盘访问权限：" + PERMISSION_HINT}
    try:
        # wecom-local 同一时刻只能跑一个会话；status 轮询可能和同步/分析并发，必须与 _run 共用锁
        with _LOCK:
            p = subprocess.run([WECOM_BIN, "doctor"], capture_output=True, text=True, timeout=60)
        text = (p.stdout or p.stderr or "").strip()
        return {"ok": p.returncode == 0, "text": text}
    except Exception as e:
        return {"ok": False, "text": str(e)}


def conversations():
    return _run(["conversations"]).get("conversations", [])


def history(conversation_id, limit=100, offset=0):
    return _run(["history", conversation_id, "-n", str(limit), "--offset", str(offset)])


def members(conversation_id):
    return _run(["members", conversation_id])


def binary_label():
    """数据源可执行入口（给界面展示）。"""
    return WECOM_BIN


def resolved():
    """数据源路径解析结果（仅 Windows 数据源使用，macOS 返回空）。"""
    return {}


def auto_configure(force=False):
    """自动识别并写回数据源配置（仅 Windows 实现，macOS 空操作）。"""
    return {}


def test_connection():
    """设置页「检测数据源」：macOS 真读一次会话列表，确保完全磁盘访问权限可用。"""
    try:
        # 没有完全磁盘访问权限时直接给出可操作错误，不再空跑 25 秒 attach
        if not _container_readable():
            return {"ok": False, "text": "读取失败：Operation not permitted（" + PERMISSION_HINT + "）"}
        data = _run(["conversations"], timeout=60)
        n = len(data.get("conversations", []) or [])
        return {"ok": True, "text": "读取正常：找到 %d 个会话" % n}
    except WecomError as e:
        return {"ok": False, "text": str(e)}
    except Exception as e:
        return {"ok": False, "text": str(e)}


# ---------------------------------------------------------------- Windows 分支
# Windows 上用 wecom-agent 的 Windows 本地读取（app/wecom_win.py）；
# macOS 不走这里，上面 wecom-local 的封装保持原样。
if sys.platform == "win32":
    import wecom_win as _win

    WecomError = _win.WecomError
    available = _win.available
    doctor = _win.doctor
    conversations = _win.conversations
    history = _win.history
    fetch_histories = _win.fetch_histories
    members = _win.members
    binary_label = _win.binary_label
    resolved = _win.resolved
    auto_configure = _win.auto_configure
    test_connection = _win.test_connection
    PAGE_SIZE = _win.PAGE_SIZE
    BATCH_MAX_CONVS = _win.BATCH_MAX_CONVS
    FULL_HISTORY_ONCE = False
