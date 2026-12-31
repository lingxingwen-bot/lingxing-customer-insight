# -*- coding: utf-8 -*-
"""Windows 数据源适配：包装 wecom-agent 的 Windows 本地读取（decrypt/windows/run.ps1）。

- 只在 Windows 生效；macOS 仍走 wecom.py 里原有的 wecom-local 封装（本文件不会被导入）。
- wecom-agent 仓库：https://github.com/freanocank/wecom-agent
  入口 decrypt/windows/run.ps1 每次调用都会从 WXWork 进程内存里取数据库密钥再走
  decrypt/windows/wecom_win.py；单次调用固定开销约 30 秒（取密钥 + 解密整库）。
  同步消息走 `fetch_histories`：多个群合并成一次调用，只取一次密钥、只解密一次，
  避免逐群调用重复支付固定开销；仍用较大的 PAGE_SIZE 减少翻页次数。
- 目录自动识别（Windows 版开箱即用，无需手动填写）：
    wecom-agent      环境变量 WECOM_AGENT_DIR → 内置 vendor\\wecom-agent → 设置 → 常见位置
    企业微信数据目录  环境变量 WECOM_DATA_DIR → 设置 → 注册表 DataLocationPath → 文档\\WXWork
                      自动展开账号目录，并在多个历史账号中选 message.db 最近更新的当前账号；
                      设置里填的是 WXWork 根目录时也会自动展开到当前账号的 Data 目录。
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import db

PAGE_SIZE = 500           # 单次 chat 拉取条数（wecom-agent 上限 2000）
BATCH_MAX_CONVS = 120     # 一次批量同步最多合并的群数（避免单次响应文件过大）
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
    """wecom-agent 仓库根目录：环境变量 → 内置 vendor/ → 设置 → 常见位置。"""
    s = db.load_settings()
    cands = [
        _clean_dir(os.environ.get("WECOM_AGENT_DIR")),
        os.path.join(os.path.dirname(_HERE), "vendor", "wecom-agent"),
        _clean_dir(s.get("wecom_agent_dir")),
        os.path.expanduser("~/wecom-agent"),
        os.path.expanduser("~/Documents/wecom-agent"),
    ]
    for c in cands:
        if _is_agent_dir(c):
            return os.path.abspath(c)
    return None


def _is_data_dir(p):
    return bool(p) and os.path.isfile(os.path.join(p, "message.db"))


def _account_data_dirs(root):
    """从 WXWork 根目录 / 账号目录展开出所有含 message.db 的 Data 目录。"""
    root = os.path.abspath(root)
    found, seen = [], set()

    def add(p):
        p = os.path.abspath(p)
        key = os.path.normcase(p)
        if key in seen:
            return
        if _is_data_dir(p):
            seen.add(key)
            found.append(p)

    add(root)
    add(os.path.join(root, "Data"))
    for pat in (os.path.join(root, "*", "Data"), os.path.join(root, "*", "*", "Data")):
        try:
            matches = glob.glob(pat)
        except Exception:
            matches = []
        for d in matches:
            parts = [x.lower() for x in os.path.normcase(d).split(os.sep)]
            # 排除 Backup / Data.177…old 等历史备份目录，避免误选旧账号
            if "backup" in parts or any(x.startswith("data.") or x.endswith(".old") for x in parts):
                continue
            add(d)
    return found


def _best_data_dir(dirs):
    """多个账号目录时选 message.db 最近更新的（即当前登录 / 最近活跃账号）。"""
    uniq = []
    seen = set()
    for d in dirs:
        key = os.path.normcase(os.path.abspath(d))
        if key not in seen and _is_data_dir(d):
            seen.add(key)
            uniq.append(os.path.abspath(d))

    def mtime(d):
        try:
            return os.path.getmtime(os.path.join(d, "message.db"))
        except OSError:
            return 0.0

    if not uniq:
        return None
    return sorted(uniq, key=lambda d: (-mtime(d), os.path.normcase(d)))[0]


def _expand_data_path(raw):
    p = _clean_dir(raw)
    if not p:
        return None
    if _is_data_dir(p):
        return os.path.abspath(p)
    if os.path.isdir(p):
        return _best_data_dir(_account_data_dirs(p))
    return None


def _wxwork_roots():
    """企业微信数据根目录：注册表 DataLocationPath（支持迁移到 D 盘等）→ 文档\\WXWork。"""
    roots = []
    try:
        import winreg  # 仅 Windows 有
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Tencent\WXWork") as k:
            v, _ = winreg.QueryValueEx(k, "DataLocationPath")
            v = _clean_dir(str(v or ""))
            if v:
                roots.append(v)
    except Exception:
        pass
    roots.append(os.path.join(os.path.expanduser("~"), "Documents", "WXWork"))
    out, seen = [], set()
    for r in roots:
        key = os.path.normcase(os.path.abspath(r))
        if key not in seen and os.path.isdir(r):
            seen.add(key)
            out.append(os.path.abspath(r))
    return out


def _data_dir_candidates(force=False):
    """返回 (候选 data 目录列表, 是否用户显式指定)。

    - 环境变量 WECOM_DATA_DIR 始终最高优先级；
    - 设置里手动保存的 wecom_data_dir 默认优先（尊重高级设置里的手动选择）；
    - 自动识别写入的目录带 wecom_data_dir_auto=True 标记，下次会自动重新扫描
      （切换企业微信账号 / 迁移数据目录后仍能选到当前活跃账号）；
    - force=True（设置页点「重新自动识别」）时忽略自动/旧保存值重新扫描。
    """
    env_c = _clean_dir(os.environ.get("WECOM_DATA_DIR"))
    if env_c:
        r = _expand_data_path(env_c)
        if r:
            return [r], True
    s = db.load_settings()
    saved = _clean_dir(s.get("wecom_data_dir"))
    auto_saved = bool(s.get("wecom_data_dir_auto"))
    if saved and not force and not auto_saved:
        r = _expand_data_path(saved)
        if r:
            return [r], True
    found = []
    seen = set()
    for root in _wxwork_roots():
        for d in _account_data_dirs(root):
            key = os.path.normcase(os.path.abspath(d))
            if key not in seen:
                seen.add(key)
                found.append(os.path.abspath(d))
    if not found and saved:
        # 自动识别后数据目录临时不可达（如移动盘未挂载）时保留原值兜底
        r = _expand_data_path(saved)
        if r:
            found = [r]
    return found, False


def data_dir(force=False):
    cands, _explicit = _data_dir_candidates(force=force)
    if not cands:
        return None
    return _best_data_dir(cands)


def resolved(force=False):
    """给设置页展示用：当前识别到的目录（不抛异常）。"""
    try:
        ad = agent_dir()
    except Exception:
        ad = None
    try:
        dd = data_dir(force=force)
    except Exception:
        dd = None
    return {"agent_dir": ad or "", "data_dir": dd or ""}


def auto_configure(force=False):
    """自动把识别到的 wecom-agent / 企业微信数据目录写回设置，实现 Windows 版零配置。"""
    info = resolved(force=force)
    s = db.load_settings()
    changed = False
    if info["agent_dir"] and (s.get("wecom_agent_dir") or "") != info["agent_dir"]:
        s["wecom_agent_dir"] = info["agent_dir"]
        changed = True
    if info["data_dir"] and (s.get("wecom_data_dir") or "") != info["data_dir"]:
        s["wecom_data_dir"] = info["data_dir"]
        changed = True
    # 记住这是自动识别的结果（而非用户手动指定），下次启动/重新识别时继续跟随当前活跃账号
    if info["data_dir"] and (changed or force) and not s.get("wecom_data_dir_auto"):
        s["wecom_data_dir_auto"] = True
        changed = True
    if changed:
        try:
            db.save_settings(s)
        except Exception:
            pass
    return info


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


def _python_dir():
    """当前进程所用的 Python 目录（内置运行时自带 pycryptodome / pywin32）。

    wecom-agent 的 run.ps1 内部用 PATH 里的 `python` 解密；优先把本进程的
    Python 目录放到 PATH 最前面，避免系统里其它 Python 缺依赖导致读取失败。
    """
    exe = sys.executable or ""
    d = os.path.dirname(os.path.abspath(exe)) if exe else ""
    if d and os.path.isfile(os.path.join(d, "python.exe")):
        return d
    return ""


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


def _friendly_error(msg):
    """把 wecom-agent / PowerShell 的英文堆栈转成可操作的中文提示。"""
    s = str(msg or "")
    low = s.lower()
    if "elevated and service sessions are not permitted" in low or "an unelevated desktop session is required" in low:
        return ("当前 Windows 会话是管理员/提权会话，而正在使用的 wecom-agent 不含管理员兼容补丁。"
                "请使用新版 Windows 免安装压缩包（已内置兼容补丁），或改用普通权限启动本系统。")
    if "data owner does not match current windows user" in low or "file owner does not match current windows user" in low:
        return ("企业微信数据目录的所有者与当前 Windows 用户不一致（常见于管理员创建的目录）。"
                "请使用新版 Windows 免安装压缩包（已内置管理员兼容补丁），或在高级设置里选择当前用户创建的 Data 目录。")
    if "local authorization check failed" in low or "no_wxwork_process" in low:
        return "未检测到可用的企业微信桌面端进程：请先打开并登录企业微信（需与本系统使用同一 Windows 用户），再点「检测数据源」。"
    if "缺少 message.db" in s:
        return "企业微信数据目录不完整（缺少 message.db）：请点「重新自动识别」，或先登录企业微信后再试。"
    return s[:500]


def _run(args, timeout=600):
    """调 wecom-agent 的 run.ps1，返回解析后的 JSON。"""
    ad = agent_dir()
    if not ad:
        raise WecomError("未找到 wecom-agent（请使用带内置 wecom-agent 的 Windows 免安装压缩包，或在高级设置里填写目录）")
    dd = data_dir()
    if not dd:
        raise WecomError("未找到企业微信数据目录：请先打开并登录企业微信桌面端，稍后会自动识别（支持文档\\WXWork 与迁移到其他盘的数据目录）")
    ps = _ps_exe()
    if not ps:
        raise WecomError("未找到 PowerShell")
    env = dict(os.environ)
    # 若调用方从 PowerShell 7 等环境启动，PSModulePath 可能指向 pwsh 7 模块目录，
    # 导致 Windows PowerShell 5.1 无法加载 Get-Acl（Microsoft.PowerShell.Security）；
    # 移除后 5.1 会自动使用系统默认模块路径。
    for _k in list(env.keys()):
        if _k.lower() == "psmodulepath":
            env.pop(_k, None)
    # 确保 wecom-agent 用的是本进程自带的 Python（内置运行时已带 pycryptodome / pywin32）
    py_dir = _python_dir()
    if py_dir:
        old_path = ""
        for _k in list(env.keys()):
            if _k.lower() == "path":
                old_path = env.pop(_k) or ""
        env["PATH"] = py_dir + (os.pathsep + old_path if old_path else "")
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
            low = err.lower()
            if any(k in low for k in (
                "elevated and service sessions", "an unelevated desktop session",
                "data owner does not match", "file owner does not match",
                "local authorization check failed", "no_wxwork_process",
            )):
                raise WecomError(_friendly_error(err))
            last_err = _friendly_error(err) or ("exit %s" % p.returncode)
        time.sleep(0.5)
    raise WecomError(last_err or "wecom-agent 调用失败")


# ---------------------------------------------------------------- 对外接口（与 wecom.py 对齐）

def doctor():
    ad = agent_dir()
    if not ad:
        return {"ok": False, "text": "未找到 wecom-agent：请使用带内置 wecom-agent 的 Windows 免安装压缩包，或在高级设置里指定目录"}
    if not _ps_exe():
        return {"ok": False, "text": "未找到 PowerShell"}
    if not _python_dir() and not shutil.which("python"):
        return {"ok": False, "text": "未找到 python：请使用 Windows 免安装压缩包（已内置 Python），或将 Python 加入 PATH"}
    try:
        dd = data_dir()
    except WecomError as e:
        return {"ok": False, "text": str(e)}
    if not dd:
        return {"ok": False, "text": "未找到企业微信数据目录：请先打开并登录企业微信桌面端（支持文档\\WXWork 或迁移到其他盘的数据目录），再点「重新自动识别」"}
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


def fetch_histories(requests):
    """一次调用批量拉取多个群的消息（Windows 专用）。

    run.ps1 每次调用都要重新取密钥 + 解密 300MB 级 message.db；逐群调用会让每个群都付一次
    固定开销。这里把多个群的请求写入临时 JSON，交给打过补丁的 run.ps1 `sync-batch` 分支
    （vendor 内 wecom_batch.py）在同一个进程里只取一次密钥、只解密一次，按群返回结果。
    返回 {conversation_id: {"messages": [...], "error": str?}}。
    """
    reqs = []
    for r in (requests or []):
        r = r or {}
        cid = str(r.get("conversation_id") or "").strip()
        if not cid:
            continue
        reqs.append({
            "conversation_id": cid,
            "since": int(r.get("since") or 0),
            "max_pages": r.get("max_pages"),
            "page_size": int(r.get("page_size") or PAGE_SIZE),
        })
    if not reqs:
        return {}
    req_file = resp_file = ""
    try:
        fd, req_file = tempfile.mkstemp(prefix="ci_wecom_batch_req_", suffix=".json")
        os.close(fd)
        fd, resp_file = tempfile.mkstemp(prefix="ci_wecom_batch_resp_", suffix=".json")
        os.close(fd)
        with open(req_file, "w", encoding="utf-8") as f:
            json.dump({"requests": reqs}, f, ensure_ascii=False)
        timeout = max(600, 120 + 15 * len(reqs))
        _run(["sync-batch", req_file, resp_file], timeout=timeout)
        with open(resp_file, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        raw_results = data.get("results") if isinstance(data, dict) else {}
        if not isinstance(raw_results, dict):
            raw_results = {}
        out = {}
        for r in reqs:
            cid = r["conversation_id"]
            item = raw_results.get(cid)
            if not isinstance(item, dict):
                out[cid] = {"messages": [], "error": "批量读取未返回该群结果"}
            elif item.get("error"):
                out[cid] = {"messages": [], "error": str(item.get("error"))[:300]}
            else:
                msgs = [_map_message(m) for m in (item.get("messages") or []) if isinstance(m, dict)]
                out[cid] = {"messages": msgs}
        return out
    finally:
        for p in (req_file, resp_file):
            if p:
                try:
                    if os.path.exists(p):
                        os.remove(p)
                except OSError:
                    pass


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
