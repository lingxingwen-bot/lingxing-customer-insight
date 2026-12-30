# -*- coding: utf-8 -*-
"""Windows 数据源适配：包装 wecom-agent 的 Windows 本地读取（decrypt/windows/run.ps1）。

- 只在 Windows 生效；macOS 仍走 wecom.py 里原有的 wecom-local 封装（本文件不会被导入）。
- wecom-agent 仓库：https://github.com/freanocank/wecom-agent
  入口 decrypt/windows/run.ps1 每次调用都会从 WXWork 进程内存里取数据库密钥再走
  decrypt/windows/wecom_win.py；所以单次调用约 3~10 秒，这里用较大的 PAGE_SIZE 减少翻页次数。
- 配置（环境变量优先，其次「数据接入与设置」里保存的 settings.json）：
    WECOM_AGENT_DIR  wecom-agent 仓库根目录
    WECOM_DATA_DIR   企业微信账号数据目录（含 message.db，一般在 文档\\WXWork\\<账号>\\Data）
"""
import glob
import json
import os
import shutil
import subprocess
import threading
import time

import db

PAGE_SIZE = 500           # 单次 chat 拉取条数（wecom-agent 上限 2000）
_LOCK = threading.Lock()
_HERE = os.path.dirname(os.path.abspath(__file__))
_BOOTSTRAP = os.path.join(_HERE, "win", "run_wecom.ps1")


class WecomError(RuntimeError):
    pass


# ---------------------------------------------------------------- 路径解析

def _clean_dir(p):
    p = (p or "").strip().strip('"').strip("'")
    if p:
        p = os.path.expandvars(os.path.expanduser(p))
    return p


def _is_agent_dir(p):
    return bool(p) and os.path.isfile(os.path.join(p, "decrypt", "windows", "run.ps1")) \
        and os.path.isfile(os.path.join(p, "decrypt", "windows", "wecom_win.py"))


def agent_dir():
    """wecom-agent 仓库根目录：环境变量 → 设置 → 项目 vendor/ → 常见位置。"""
    s = db.load_settings()
    cands = [
        _clean_dir(os.environ.get("WECOM_AGENT_DIR")),
        _clean_dir(s.get("wecom_agent_dir")),
        os.path.join(os.path.dirname(_HERE), "vendor", "wecom-agent"),
        os.path.expanduser("~/wecom-agent"),
        os.path.expanduser("~/Documents/wecom-agent"),
    ]
    for c in cands:
        if _is_agent_dir(c):
            return os.path.abspath(c)
    return None


def _data_dir_candidates():
    s = db.load_settings()
    for c in (_clean_dir(os.environ.get("WECOM_DATA_DIR")), _clean_dir(s.get("wecom_data_dir"))):
        if c:
            return [c], True
    base = os.path.join(os.path.expanduser("~"), "Documents", "WXWork")
    found = []
    for pat in (os.path.join(base, "*", "Data"), os.path.join(base, "*", "*", "Data")):
        for d in glob.glob(pat):
            if os.path.isfile(os.path.join(d, "message.db")) and d not in found:
                found.append(d)
    return found, False


def data_dir():
    cands, _explicit = _data_dir_candidates()
    if len(cands) == 1:
        return cands[0]
    if len(cands) > 1:
        raise WecomError("检测到多个企业微信账号目录，请在「数据接入与设置」里填写企业微信数据目录：\n" + "\n".join(cands))
    return None


def resolved():
    """给设置页展示用：当前识别到的目录（不抛异常）。"""
    try:
        ad = agent_dir()
    except Exception:
        ad = None
    try:
        dd = data_dir()
    except Exception:
        dd = None
    return {"agent_dir": ad or "", "data_dir": dd or ""}


def binary_label():
    ad = agent_dir()
    if not ad:
        return "未找到 wecom-agent"
    return os.path.join(ad, "decrypt", "windows", "run.ps1")


def available():
    return agent_dir() is not None


# ---------------------------------------------------------------- 调用

def _ps_exe():
    for name in ("powershell.exe", "powershell", "pwsh.exe", "pwsh"):
        p = shutil.which(name)
        if p:
            return p
    return None


def _decode(b):
    if not b:
        return ""
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return b.decode(enc)
        except Exception:
            continue
    return b.decode("utf-8", "replace")


def _wxwork_running():
    try:
        p = subprocess.run(["tasklist", "/FI", "IMAGENAME eq WXWork.exe", "/NH"], capture_output=True, timeout=15)
        return b"wxwork.exe" in (p.stdout or b"").lower()
    except Exception:
        return False


def _run(args, timeout=600):
    """调 wecom-agent 的 run.ps1，返回解析后的 JSON。"""
    ad = agent_dir()
    if not ad:
        raise WecomError("未找到 wecom-agent（请把仓库放到项目 vendor\\wecom-agent，或在设置里填写 wecom-agent 目录）")
    dd = data_dir()
    if not dd:
        raise WecomError("未找到企业微信数据目录（文档\\WXWork\\<账号>\\Data），请在设置里填写企业微信数据目录")
    ps = _ps_exe()
    if not ps:
        raise WecomError("未找到 PowerShell")
    env = dict(os.environ)
    env["WECOM_DATA_DIR"] = dd
    env["CI_WECOM_AGENT_DIR"] = ad
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    last_err = ""
    for attempt in range(2):
        with _LOCK:
            try:
                p = subprocess.run(
                    [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", _BOOTSTRAP] + list(args),
                    capture_output=True, timeout=timeout, env=env,
                )
            except subprocess.TimeoutExpired:
                last_err = "wecom-agent 调用超时（%ds）" % timeout
                continue
            except OSError as e:
                last_err = "无法启动 PowerShell：%s" % e
                break
        out = _decode(p.stdout)
        if p.returncode == 0:
            try:
                return json.loads(out)
            except Exception as e:
                last_err = "wecom-agent 输出不是合法 JSON：%s" % (out.strip()[:200] or e)
        else:
            err = (_decode(p.stderr) or out or "").strip()
            last_err = err[:500] or ("exit %s" % p.returncode)
        time.sleep(0.5)
    raise WecomError(last_err or "wecom-agent 调用失败")


# ---------------------------------------------------------------- 对外接口（与 wecom.py 对齐）

def doctor():
    ad = agent_dir()
    if not ad:
        return {"ok": False, "text": "未找到 wecom-agent：请把 wecom-agent 仓库放到项目 vendor\\wecom-agent，或在设置里填写 wecom-agent 目录"}
    if not _ps_exe():
        return {"ok": False, "text": "未找到 PowerShell"}
    if not shutil.which("python"):
        return {"ok": False, "text": "未找到 python：请安装 Python 3.10+ 并勾选 Add Python to PATH"}
    try:
        dd = data_dir()
    except WecomError as e:
        return {"ok": False, "text": str(e)}
    if not dd:
        return {"ok": False, "text": "未找到企业微信数据目录：请先登录企业微信桌面端，或在设置里填写企业微信数据目录"}
    if not _wxwork_running():
        return {"ok": False, "text": "未检测到 WXWork 进程：请先打开并登录企业微信桌面端"}
    return {"ok": True, "text": "wecom-agent ready · %s" % dd}


def conversations():
    items = []
    offset = 0
    while True:
        out = _run(["conversations", "--limit", "2000", "--offset", str(offset), "--json"])
        page = out.get("conversations") or []
        items.extend(page)
        nxt = out.get("next_offset")
        if nxt is None or not page:
            break
        offset = int(nxt)
    res = []
    for c in items:
        cid = str(c.get("id") or "")
        # wecom-agent 的 Windows 会话 ID：单聊是 S:<uid>_<uid>，其余按群聊处理
        last_ts = _ts(c.get("last_timestamp"))
        res.append({
            "conversation_id": cid,
            "conversation_name": c.get("name") or "",
            "conversation_type": 1 if cid.startswith("S:") else 2,
            # wecom-agent 的会话列表不给消息 ID，用「最后一条消息时间戳」当增量标记：
            # 时间戳没变 = 群里没有新消息，sync._uptodate 可跳过（与 macOS 侧的 last_message_id 等价）。
            "last_message_id": last_ts or None,
            "modify_time": last_ts,
            "create_time": None,
        })
    return res


def history(conversation_id, limit=100, offset=0):
    limit = max(1, min(int(limit or 100), 2000))
    offset = max(0, int(offset or 0))
    out = _run(["chat", str(conversation_id), "--limit", str(limit), "--offset", str(offset), "--json"])
    msgs = [_map_message(m) for m in (out.get("messages") or [])]
    return {"messages": msgs, "total": out.get("total"), "count": out.get("count"), "next_offset": out.get("next_offset")}


def members(conversation_id):
    out = _run(["members", str(conversation_id), "--json"], timeout=300)
    res = []
    for m in (out.get("members") or []):
        nm = (m.get("name") or "").strip()
        if not nm:
            continue
        res.append({"name": nm, "display_name": nm, "real_name": nm})
    return {"members": res, "member_count": len(res)}


def test_connection():
    """设置页「检测数据源」：真读一次（会触发取密钥），只取 5 个会话。"""
    try:
        out = _run(["conversations", "--limit", "5", "--json"])
        return {"ok": True, "text": "读取成功：共 %s 个会话（仅取前 %s 个）" % (out.get("total"), out.get("count"))}
    except Exception as e:
        return {"ok": False, "text": str(e)[:400]}


# ---------------------------------------------------------------- 字段映射

def _ts(v):
    """统一成秒级时间戳（Windows 的 send_time 可能是毫秒）。"""
    try:
        t = int(v or 0)
    except Exception:
        return 0
    if t > 20000000000:
        t //= 1000
    return t


def _map_message(m):
    return {
        "message_id": m.get("local_id"),
        "send_time": _ts(m.get("send_time")),
        "display_text": m.get("content") or "",
        "text": m.get("content") or "",
        "sender_display": m.get("sender") or "",
        "sender_id": m.get("sender_id"),
        "content_type": m.get("type_code") or 0,
        "is_revoke": 0,
    }
