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
PAGE_SIZE = 100           # 单次拉取条数（Windows 的 wecom-agent 会覆盖成更大的值）


class WecomError(RuntimeError):
    pass


def available():
    return os.path.exists(WECOM_BIN) and os.access(WECOM_BIN, os.X_OK)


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
        time.sleep(0.5)
    raise WecomError(last_err or "wecom-local 调用失败")


def doctor():
    if not available():
        return {"ok": False, "text": "未找到 wecom-local"}
    try:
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


def test_connection():
    """设置页「检测数据源」：macOS 走 wecom-local doctor。"""
    d = doctor()
    return {"ok": bool(d.get("ok")), "text": d.get("text", "")}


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
    members = _win.members
    binary_label = _win.binary_label
    resolved = _win.resolved
    test_connection = _win.test_connection
    PAGE_SIZE = _win.PAGE_SIZE
