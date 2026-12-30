#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""客户洞察分析系统 · 本地服务（Python 标准库，无第三方依赖）。

启动：python3 app/server.py [端口，默认 8765]
打开：http://127.0.0.1:8765
"""
import csv
import datetime
import io
import json
import os
import re
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import analyze  # noqa: E402
import db  # noqa: E402
import feishu_form  # noqa: E402
import jobs  # noqa: E402
import llm  # noqa: E402
import members  # noqa: E402
import sync  # noqa: E402
import wecom  # noqa: E402

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
TZ = datetime.timezone(datetime.timedelta(hours=8))
APP_NAME = "customer-insight"
APP_VERSION = "0.13.0"

_DOCTOR_CACHE = {"at": 0, "val": None}
_DOCTOR_LOCK = threading.Lock()


def today_start():
    d = datetime.datetime.now(TZ).date()
    return int(datetime.datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp())


def wecom_status():
    with _DOCTOR_LOCK:
        if _DOCTOR_CACHE["val"] and time.time() - _DOCTOR_CACHE["at"] < 20:
            return _DOCTOR_CACHE["val"]
        d = wecom.doctor()
        text = (d.get("text") or "")
        ok = bool(d.get("ok")) and ("ready" in text.lower())
        val = {"ok": ok, "text": text[:120], "binary": wecom.binary_label(), "available": wecom.available()}
        _DOCTOR_CACHE.update({"at": time.time(), "val": val})
        return val


def cust_json(row):
    if row is None:
        return None
    d = dict(row)
    d["kp"] = db.jload(d.get("kp"), [])
    d["platforms"] = db.jload(d.get("platforms"), [])
    d["logistics"] = db.jload(d.get("logistics"), [])
    d["modules"] = db.jload(d.get("modules"), [])
    d["analyzed"] = bool(d.get("analyzed_at"))
    return d


def model_status():
    s = db.load_settings()
    pid = s.get("provider") or "doubao"
    meta = llm.provider_meta(pid)
    if pid == "mock":
        return {"provider": pid, "provider_name": meta["name"], "model": "mock", "configured": True, "is_mock": True}
    configured = bool((s.get("api_key") or "").strip() and (s.get("model") or "").strip() and (s.get("base_url") or "").strip())
    return {"provider": pid, "provider_name": meta["name"], "model": s.get("model") or "", "configured": configured, "is_mock": False}


# ---------------------------------------------------------------- 业务处理

def api_status():
    c = db.conn()
    counts = {
        "customers": db.q1("SELECT COUNT(*) n FROM customer")["n"],
        "conversations": db.q1("SELECT COUNT(*) n FROM conversation")["n"],
        "messages": db.q1("SELECT COUNT(*) n FROM message")["n"],
        "analyzed": db.q1("SELECT COUNT(*) n FROM customer WHERE analyzed_at IS NOT NULL")["n"],
        "with_messages": db.q1("SELECT COUNT(DISTINCT customer_id) n FROM message")["n"],
    }
    last = db.q1("SELECT * FROM sync_log ORDER BY id DESC LIMIT 1")
    last_sync = dict(last) if last else None
    return {"wecom": wecom_status(), "counts": counts, "model": model_status(), "last_sync": last_sync,
            "platform": sys.platform}


def api_dashboard():
    ts = today_start()
    counts = {
        "customers": db.q1("SELECT COUNT(*) n FROM customer")["n"],
        "analyzed": db.q1("SELECT COUNT(*) n FROM customer WHERE analyzed_at IS NOT NULL")["n"],
        "messages": db.q1("SELECT COUNT(*) n FROM message")["n"],
        "messages_today": db.q1("SELECT COUNT(*) n FROM message WHERE send_time>=?", (ts,))["n"],
        "impl_needs": db.q1("SELECT COUNT(*) n FROM requirement WHERE kind='implementation'")["n"],
        "opt_needs": db.q1("SELECT COUNT(*) n FROM requirement WHERE kind='optimization'")["n"],
        "p0_needs": db.q1("SELECT COUNT(*) n FROM requirement WHERE priority='P0'")["n"],
        "risk": db.q1("SELECT COUNT(*) n FROM customer WHERE status IN ('风险','流失预警')")["n"],
        "comp_high": db.q1("SELECT COUNT(DISTINCT customer_id) n FROM competitor_signal WHERE level>=3")["n"],
        "conversations": db.q1("SELECT COUNT(*) n FROM conversation")["n"],
        "verified": db.q1("SELECT COUNT(*) n FROM customer WHERE stage='已验收'")["n"],
    }
    dist_rows = db.q("SELECT COALESCE(NULLIF(status,''),'未分析') s, COUNT(*) n FROM customer GROUP BY s")
    dist = {r["s"]: r["n"] for r in dist_rows}
    order = ["健康", "需关注", "风险", "流失预警", "未分析"]
    status_dist = [{"status": k, "n": dist.get(k, 0)} for k in order]

    risk = db.q(
        """SELECT id, name, grade, health, status, needs, comp, summary FROM customer
           WHERE status IN ('风险','流失预警') ORDER BY health ASC LIMIT 8"""
    )
    recent = db.q(
        """SELECT r.*, cu.name AS customer_name, cu.grade AS grade FROM requirement r
           LEFT JOIN customer cu ON cu.id=r.customer_id ORDER BY r.created_at DESC, r.id DESC LIMIT 8"""
    )
    comps = db.q(
        """SELECT cs.*, cu.name AS customer_name FROM competitor_signal cs LEFT JOIN customer cu ON cu.id=cs.customer_id
           ORDER BY cs.level DESC, cs.occurred_at DESC LIMIT 6"""
    )
    req_cats = {
        "implementation": [dict(r) for r in db.q("SELECT category, COUNT(*) n FROM requirement WHERE kind='implementation' GROUP BY category ORDER BY n DESC")],
        "optimization": [dict(r) for r in db.q("SELECT category, COUNT(*) n FROM requirement WHERE kind='optimization' GROUP BY category ORDER BY n DESC")],
    }
    comp_dist = [dict(r) for r in db.q("SELECT competitor, COUNT(*) n, MAX(level) lv FROM competitor_signal GROUP BY competitor ORDER BY n DESC, lv DESC LIMIT 8")]
    avg_sent = db.q1("SELECT ROUND(AVG(idx)) a FROM sentiment_day")["a"]
    last = db.q1("SELECT * FROM sync_log ORDER BY id DESC LIMIT 1")
    return {
        "counts": counts,
        "status_dist": status_dist,
        "req_cats": req_cats,
        "comp_dist": comp_dist,
        "avg_sentiment": avg_sent,
        "risk_list": [dict(r) for r in risk],
        "recent_needs": [dict(r) for r in recent],
        "recent_comps": [dict(r) for r in comps],
        "last_sync": dict(last) if last else None,
        "last_analyze_job": jobs.latest("analyze"),
        "last_sync_job": jobs.latest("sync"),
        "model": model_status(),
        "wecom": wecom_status(),
    }


def _customers_where(params):
    q = (params.get("q") or [""])[0].strip()
    grade = (params.get("grade") or [""])[0].strip()
    stage = (params.get("stage") or [""])[0].strip()
    module = (params.get("module") or [""])[0].strip()
    biz = (params.get("biz") or [""])[0].strip()
    status = (params.get("status") or [""])[0].strip()

    where = " WHERE 1=1 "
    args = []
    if q:
        where += " AND (cu.name LIKE ? OR cu.id LIKE ? OR cu.alias LIKE ?)"
        args += ["%" + q + "%"] * 3
    if grade:
        if grade in ("__none__", "未赋级"):
            where += " AND (cu.grade IS NULL OR cu.grade='')"
        else:
            where += " AND cu.grade=?"
            args.append(grade)
    if stage:
        where += " AND cu.stage=?"
        args.append(stage)
    if module:
        if module == "__none__":
            where += " AND (cu.modules='[]' OR cu.modules IS NULL OR cu.modules='')"
        else:
            where += " AND cu.modules LIKE ?"
            args.append('%"' + module + '"%')
    if biz:
        if biz == "__none__":
            where += " AND (cu.platforms='[]' OR cu.platforms IS NULL OR cu.platforms='')"
        else:
            where += " AND cu.platforms LIKE ?"
            args.append('%"' + biz + '"%')
    if status:
        if status == "未分析":
            where += " AND cu.analyzed_at IS NULL"
        else:
            where += " AND cu.status=?"
            args.append(status)
    return where, args


def api_customers(params):
    where, args = _customers_where(params)
    base = " FROM customer cu " + where
    total = db.q1("SELECT COUNT(*) n " + base, tuple(args))["n"]
    try:
        page = int((params.get("page") or ["1"])[0] or 1)
    except Exception:
        page = 1
    try:
        page_size = int((params.get("page_size") or ["1000"])[0] or 1000)
    except Exception:
        page_size = 1000
    page = max(1, page)
    page_size = max(1, min(500, page_size))
    pages = max(1, (total + page_size - 1) // page_size)
    if page > pages:
        page = pages
    offset = (page - 1) * page_size
    rows = db.q(
        """SELECT cu.*,
             (SELECT COUNT(*) FROM conversation c WHERE c.customer_id=cu.id) AS conv_count,
             (SELECT MAX(c.last_message_time) FROM conversation c WHERE c.customer_id=cu.id) AS last_active,
             (SELECT COUNT(*) FROM message m WHERE m.customer_id=cu.id) AS msg_count,
             (SELECT COUNT(*) FROM requirement r WHERE r.customer_id=cu.id AND r.kind='implementation') AS impl_cnt,
             (SELECT COUNT(*) FROM requirement r WHERE r.customer_id=cu.id AND r.kind='optimization') AS opt_cnt
           """ + base + """ ORDER BY CASE WHEN cu.analyzed_at IS NOT NULL THEN 0 ELSE 1 END,
             CASE cu.status WHEN '流失预警' THEN 0 WHEN '风险' THEN 1 WHEN '需关注' THEN 2 WHEN '健康' THEN 3 ELSE 4 END,
             COALESCE((SELECT MAX(c.last_message_time) FROM conversation c WHERE c.customer_id=cu.id), 0) DESC,
             cu.name LIMIT ? OFFSET ?""",
        tuple(args + [page_size, offset]),
    )
    return {"total": total, "items": [cust_json(r) for r in rows], "page": page, "page_size": page_size, "pages": pages}


# ---------------------------------------------------------------- 客户列表：导出 / 批量导入

EXPORT_HEADERS = ["客户ID", "客户名称", "客户等级", "实施状态", "负责人", "健康状态", "健康分", "使用板块", "业务情况", "群数", "消息数", "最近活跃"]
_GRADE_CLEAR_WORDS = ("无", "-", "—", "未赋级", "未分级", "清除", "空", "NONE", "NULL")
_STAGE_CLEAR_WORDS = ("无", "-", "—", "清除")


def _fmt_ts_date(ts):
    if not ts:
        return ""
    try:
        return datetime.datetime.fromtimestamp(int(ts), TZ).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return ""


def api_customers_export(params):
    """导出客户列表为 CSV 文本（带 BOM），尊重当前筛选条件。"""
    where, args = _customers_where(params)
    rows = db.q(
        """SELECT cu.*,
             (SELECT COUNT(*) FROM conversation c WHERE c.customer_id=cu.id) AS conv_count,
             (SELECT MAX(c.last_message_time) FROM conversation c WHERE c.customer_id=cu.id) AS last_active,
             (SELECT COUNT(*) FROM message m WHERE m.customer_id=cu.id) AS msg_count
           FROM customer cu """ + where + """ ORDER BY cu.id""",
        tuple(args),
    )
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(EXPORT_HEADERS)
    for r in rows:
        d = cust_json(r)
        w.writerow([
            d.get("id") or "",
            d.get("name") or "",
            d.get("grade") or "",
            d.get("stage") or "",
            d.get("owner") or "",
            d.get("status") or "",
            "" if d.get("health") is None else d.get("health"),
            "、".join(d.get("modules") or []),
            "、".join(d.get("platforms") or []),
            d.get("conv_count") or 0,
            d.get("msg_count") or 0,
            _fmt_ts_date(d.get("last_active")),
        ])
    return "\ufeff" + buf.getvalue(), len(rows)


def _norm_grade_in(v):
    """返回 (值, 是否有效)。值 None 表示未提供/不修改；'' 表示清空。"""
    s = str(v if v is not None else "").strip()
    if s == "":
        return None, True
    if s.upper() in _GRADE_CLEAR_WORDS:
        return "", True
    up = s.upper().replace("级", "").replace("等", "").replace("客户", "").strip()
    if up in ("S", "A", "B", "C"):
        return up, True
    return None, False


def _norm_stage_in(v):
    """返回 (值, 是否有效)。实现状态只支持 实施中 / 已验收；空表示不修改。"""
    s = str(v if v is not None else "").strip()
    if s == "":
        return None, True
    if s in ("实施中", "已验收"):
        return s, True
    if any(k in s for k in ("验收", "上线", "完成", "结束")):
        return "已验收", True
    if any(k in s for k in ("实施", "进行", "推进", "中")):
        return "实施中", True
    return None, False


def api_customers_import(body):
    """按客户ID为准批量更新客户信息（客户名称 / 客户等级 / 实施状态 / 负责人）。"""
    rows = body.get("rows")
    if not isinstance(rows, list):
        return None, "请求格式不对：需要 rows 数组"
    existing = {str(r["id"]): dict(r) for r in db.q("SELECT id, name, grade, stage, owner FROM customer")}
    now = db.now()
    updated = 0
    unchanged = 0
    unmatched = []
    invalid = []
    no_id = 0
    for item in rows:
        if not isinstance(item, dict):
            continue
        cid = str(item.get("id") or "").strip()
        if not cid:
            no_id += 1
            continue
        cust = existing.get(cid)
        if not cust:
            unmatched.append(cid)
            continue
        fields, args = [], []
        name = item.get("name")
        if name is not None:
            name = str(name).strip()[:80]
            if name and name != (cust.get("name") or ""):
                fields.append("name=?")
                args.append(name)
        if "grade" in item:
            g, ok = _norm_grade_in(item.get("grade"))
            if not ok:
                invalid.append("%s：等级「%s」无法识别（只能是 S/A/B/C，填「未赋级」可清空）" % (cid, item.get("grade")))
                continue
            if g is not None and g != (cust.get("grade") or ""):
                fields.append("grade=?")
                args.append(g)
        if "stage" in item:
            st, ok = _norm_stage_in(item.get("stage"))
            if not ok:
                invalid.append("%s：实施状态「%s」无法识别（只能是 实施中 / 已验收）" % (cid, item.get("stage")))
                continue
            if st is not None and st != (cust.get("stage") or ""):
                fields.append("stage=?")
                args.append(st)
        if "owner" in item and item.get("owner") is not None:
            ow = str(item.get("owner")).strip()[:40]
            if ow in _STAGE_CLEAR_WORDS:
                ow = ""
            if ow != (cust.get("owner") or ""):
                fields.append("owner=?")
                args.append(ow)
        if not fields:
            unchanged += 1
            continue
        fields.append("updated_at=?")
        args.append(now)
        args.append(cid)
        db.ex("UPDATE customer SET " + ",".join(fields) + " WHERE id=?", tuple(args))
        # 同一 ID 在文件里出现多次时，后续行基于最新值比较
        for k in ("name", "grade", "stage", "owner"):
            if k + "=?" in fields:
                cust[k] = args[fields.index(k + "=?")]
        updated += 1
    result = {
        "ok": True,
        "total": len(rows),
        "updated": updated,
        "unchanged": unchanged,
        "unmatched": len(unmatched),
        "unmatched_sample": unmatched[:20],
        "invalid": len(invalid),
        "invalid_sample": invalid[:20],
        "no_id": no_id,
    }
    if updated:
        # 健康状态/评分来自客户信息与消息，这里不需要重算；仅清掉 dashboard 缓存占位（如有）
        pass
    return result, None


def api_customer_detail(cid):
    row = db.q1("SELECT * FROM customer WHERE id=?", (cid,))
    if not row:
        return None
    cust = cust_json(row)
    convs = [dict(r) for r in db.q("SELECT * FROM conversation WHERE customer_id=? ORDER BY last_message_time DESC", (cid,))]
    reqs = [dict(r) for r in db.q(
        "SELECT * FROM requirement WHERE customer_id=? ORDER BY CASE priority WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 ELSE 2 END, COALESCE(quote_time,0) DESC",
        (cid,))]
    comps = [dict(r) for r in db.q("SELECT * FROM competitor_signal WHERE customer_id=? ORDER BY level DESC, COALESCE(occurred_at,0) DESC", (cid,))]
    sents = [dict(r) for r in db.q("SELECT * FROM sentiment_day WHERE customer_id=? ORDER BY date DESC LIMIT 30", (cid,))]
    st = db.q1("SELECT COUNT(*) n, MIN(send_time) mn, MAX(send_time) mx FROM message WHERE customer_id=?", (cid,))
    return {
        "customer": cust,
        "conversations": convs,
        "requirements": reqs,
        "competitors": comps,
        "sentiment": sents,
        "message_stats": {"count": st["n"], "first": st["mn"], "last": st["mx"]},
        "members": members.customer_members(cid),
    }


def api_customer_messages(cid, params):
    limit = min(500, int((params.get("limit") or ["200"])[0] or 200))
    conv = (params.get("conv") or [""])[0].strip()
    where = " WHERE m.customer_id=? "
    args = [cid]
    if conv:
        where += " AND m.conversation_id=? "
        args.append(conv)
    total = db.q1("SELECT COUNT(*) n FROM message m " + where, tuple(args))["n"]
    rows = db.q("SELECT m.*, c.name AS conv_name FROM message m LEFT JOIN conversation c ON c.conversation_id=m.conversation_id "
                + where + " ORDER BY m.send_time DESC, m.message_id DESC LIMIT ?", tuple(args + [limit]))
    internal = {r["display"] for r in db.q(
        "SELECT DISTINCT m.display FROM member m JOIN conversation c ON c.conversation_id=m.conversation_id WHERE c.customer_id=? AND m.is_internal=1",
        (cid,))}
    items = []
    for r in reversed(rows):
        d = dict(r)
        d["is_ours"] = d["sender"] in internal
        items.append(d)
    return {"total": total, "items": items}


def api_requirements(params):
    kind = (params.get("kind") or [""])[0].strip()
    pri = (params.get("priority") or [""])[0].strip()
    where = " WHERE 1=1 "
    args = []
    if kind in ("implementation", "optimization"):
        where += " AND r.kind=? "
        args.append(kind)
    if pri:
        where += " AND r.priority=? "
        args.append(pri)
    rows = db.q(
        "SELECT r.*, cu.name AS customer_name, cu.grade AS grade, cu.stage AS stage FROM requirement r "
        "LEFT JOIN customer cu ON cu.id=r.customer_id " + where +
        " ORDER BY CASE r.priority WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 ELSE 2 END, COALESCE(r.quote_time,0) DESC, r.id DESC LIMIT 800",
        tuple(args),
    )
    counts = {r["kind"]: r["n"] for r in db.q("SELECT kind, COUNT(*) n FROM requirement GROUP BY kind")}
    return {"items": [dict(r) for r in rows], "counts": {"implementation": counts.get("implementation", 0), "optimization": counts.get("optimization", 0)}}


def api_settings_get():
    s = db.load_settings()
    return {
        "provider": s.get("provider"),
        "base_url": s.get("base_url"),
        "model": s.get("model"),
        "temperature": s.get("temperature"),
        "max_workers": s.get("max_workers"),
        "sync_workers": s.get("sync_workers"),
        "has_key": bool((s.get("api_key") or "").strip()),
        "api_key_masked": db.mask_key(s.get("api_key") or ""),
        "providers": llm.PROVIDERS,
        "wecom": wecom_status(),
        "wecom_agent_dir": s.get("wecom_agent_dir") or "",
        "wecom_data_dir": s.get("wecom_data_dir") or "",
        "wecom_paths": wecom.resolved(),
        "platform": sys.platform,
        "data_dir": db.DATA_DIR,
    }


def api_settings_save(body):
    s = db.load_settings()
    pid = (body.get("provider") or s.get("provider") or "doubao").strip()
    meta = llm.provider_meta(pid)
    old_pid = s.get("provider")
    s["provider"] = pid
    base = (body.get("base_url") or "").strip()
    if not base and old_pid != pid:
        base = meta.get("base_url") or ""
    s["base_url"] = base or s.get("base_url") or meta.get("base_url") or ""
    s["model"] = (body.get("model") or "").strip() or (s.get("model") if old_pid == pid else "") or ""
    new_key = body.get("api_key")
    if isinstance(new_key, str) and new_key.strip():
        s["api_key"] = new_key.strip()
    if "temperature" in body and body["temperature"] not in (None, ""):
        try:
            s["temperature"] = max(0.0, min(1.0, float(body["temperature"])))
        except Exception:
            pass
    for k in ("max_workers", "sync_workers"):
        if body.get(k) not in (None, ""):
            try:
                s[k] = max(1, min(16, int(body[k])))
            except Exception:
                pass
    for k in ("wecom_agent_dir", "wecom_data_dir"):
        if k in body:
            s[k] = str(body.get(k) or "").strip()
    db.save_settings(s)
    if "wecom_agent_dir" in body or "wecom_data_dir" in body:
        _DOCTOR_CACHE.update({"at": 0, "val": None})
    return api_settings_get()


def api_wecom_test():
    """设置页「检测数据源」：Windows 真读一次 wecom-agent，macOS 走 wecom-local doctor。"""
    r = wecom.test_connection()
    _DOCTOR_CACHE.update({"at": 0, "val": None})
    return r


def api_settings_test(body):
    s = db.load_settings()
    if body.get("provider"):
        s["provider"] = body["provider"]
    if body.get("base_url"):
        s["base_url"] = body["base_url"].strip()
    if body.get("model"):
        s["model"] = body["model"].strip()
    if body.get("api_key") and str(body.get("api_key")).strip():
        s["api_key"] = str(body["api_key"]).strip()
    if (s.get("provider") or "").lower() == "mock":
        return {"ok": True, "latency_ms": 0, "reply": "演示模型无需联网，直接可用", "model": "mock"}
    try:
        return llm.test_connection(s)
    except llm.LLMError as e:
        return {"ok": False, "error": str(e)}


# ---------------------------------------------------------------- HTTP Handler

class Handler(BaseHTTPRequestHandler):
    server_version = "CustomerInsight/1.0"

    def log_message(self, fmt, *args):  # 静默访问日志，只打印 API 错误
        pass

    # ---- helpers
    def _send_json(self, obj, code=200):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except BrokenPipeError:
            pass

    def _read_body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except Exception:
            n = 0
        if n <= 0:
            return {}
        raw = self.rfile.read(min(n, 2_000_000))
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def _serve_static(self, rel):
        rel = urllib.parse.unquote(rel).lstrip("/")
        if not rel:
            rel = "index.html"
        full = os.path.normpath(os.path.join(STATIC_DIR, rel))
        if not full.startswith(os.path.normpath(STATIC_DIR)) or not os.path.isfile(full):
            self._send_json({"error": "not found"}, 404)
            return
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".json": "application/json; charset=utf-8",
            ".ico": "image/x-icon",
        }.get(os.path.splitext(full)[1].lower(), "application/octet-stream")
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            self.wfile.write(data)
        except BrokenPipeError:
            pass

    def _route(self, method):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        params = urllib.parse.parse_qs(parsed.query or "")
        body = self._read_body() if method in ("POST", "PATCH", "PUT") else {}
        segs = [urllib.parse.unquote(x) for x in path.strip("/").split("/") if x]

        try:
            # ------- 静态文件
            if method == "GET" and not path.startswith("/api/"):
                rel = path.lstrip("/")
                if rel.startswith("static/"):
                    rel = rel[len("static/"):]
                return self._serve_static(rel)

            if method == "GET" and path == "/api/health":
                return self._send_json({"ok": True, "app": APP_NAME, "version": APP_VERSION, "pid": os.getpid()})
            if method == "GET" and path == "/api/status":
                return self._send_json(api_status())
            if method == "GET" and path == "/api/dashboard":
                return self._send_json(api_dashboard())
            if method == "GET" and path == "/api/customers":
                return self._send_json(api_customers(params))
            if method == "GET" and path == "/api/customers/export":
                csv_text, n = api_customers_export(params)
                raw = csv_text.encode("utf-8")
                fname = urllib.parse.quote("客户列表_%s.csv" % datetime.datetime.now(TZ).strftime("%Y%m%d"))
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", "attachment; filename=\"customers.csv\"; filename*=UTF-8''" + fname)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)
                return
            if method == "POST" and path == "/api/customers/import":
                res, err = api_customers_import(body)
                if err:
                    return self._send_json({"error": err}, 400)
                return self._send_json(res)
            if method == "GET" and path == "/api/requirements":
                return self._send_json(api_requirements(params))
            if method == "GET" and len(segs) == 4 and segs[:2] == ["api", "requirements"] and segs[3] == "feishu-prefill":
                rid = segs[2]
                row = db.q1("SELECT r.*, cu.name AS customer_name FROM requirement r LEFT JOIN customer cu ON cu.id=r.customer_id WHERE r.id=?", (rid,))
                if not row:
                    return self._send_json({"error": "需求不存在"}, 404)
                req = dict(row)
                crow = db.q1("SELECT * FROM customer WHERE id=?", (req.get("customer_id"),))
                cust = dict(crow) if crow else {"id": req.get("customer_id"), "name": req.get("customer_name") or ""}
                return self._send_json(feishu_form.build_prefill(req, cust))
            if method == "GET" and path == "/api/settings":
                return self._send_json(api_settings_get())
            if method == "GET" and len(segs) == 3 and segs[:2] == ["api", "jobs"]:
                j = jobs.get(segs[2])
                if not j:
                    return self._send_json({"error": "任务不存在"}, 404)
                return self._send_json(j)

            # ------- 客户相关
            if len(segs) >= 3 and segs[0] == "api" and segs[1] == "customers":
                cid = segs[2]
                if method == "GET" and len(segs) == 3:
                    d = api_customer_detail(cid)
                    if not d:
                        return self._send_json({"error": "客户不存在"}, 404)
                    return self._send_json(d)
                if method == "GET" and len(segs) == 4 and segs[3] == "messages":
                    return self._send_json(api_customer_messages(cid, params))
                if method == "GET" and len(segs) == 4 and segs[3] == "members":
                    row = db.q1("SELECT kp FROM customer WHERE id=?", (cid,))
                    return self._send_json({"kp": db.jload(row["kp"]) if row else [], **members.customer_members(cid)})
                if method == "POST" and len(segs) == 4 and segs[3] == "members":
                    r = members.refresh_members(cid, force=bool(body.get("force")))
                    return self._send_json({**r, **members.customer_members(cid)})
                if method == "POST" and len(segs) == 4 and segs[3] == "analyze":
                    settings = db.load_settings()
                    try:
                        r = analyze.analyze_one(cid, settings)
                    except llm.LLMError as e:
                        return self._send_json({"error": str(e)}, 502)
                    except Exception as e:
                        return self._send_json({"error": "分析失败：%s" % str(e)[:200]}, 500)
                    return self._send_json(r)
                if method == "POST" and len(segs) == 4 and segs[3] == "sync":
                    try:
                        r = sync.sync_customer(cid, days=int(body.get("days") or 14))
                    except wecom.WecomError as e:
                        return self._send_json({"error": "同步失败：%s" % e}, 502)
                    return self._send_json(r)
                if method == "PATCH" and len(segs) == 3:
                    row = db.q1("SELECT * FROM customer WHERE id=?", (cid,))
                    if not row:
                        return self._send_json({"error": "客户不存在"}, 404)
                    fields, args = [], []
                    if "grade" in body:
                        g = str(body["grade"] or "").strip().upper()
                        if g not in ("", "S", "A", "B", "C"):
                            return self._send_json({"error": "等级只能是 S/A/B/C 或空"}, 400)
                        fields.append("grade=?")
                        args.append(g)
                    if "stage" in body:
                        st = str(body["stage"] or "").strip()
                        if st not in ("实施中", "已验收"):
                            return self._send_json({"error": "实施状态只能是 实施中 / 已验收"}, 400)
                        fields.append("stage=?")
                        args.append(st)
                    if "owner" in body:
                        fields.append("owner=?")
                        args.append(str(body["owner"] or "")[:40])
                    if fields:
                        fields.append("updated_at=?")
                        args.append(db.now())
                        args.append(cid)
                        db.ex("UPDATE customer SET " + ",".join(fields) + " WHERE id=?", tuple(args))
                    return self._send_json(cust_json(db.q1("SELECT * FROM customer WHERE id=?", (cid,))))

            # ------- 需求状态
            if method == "PATCH" and len(segs) == 3 and segs[0] == "api" and segs[1] == "requirements":
                rid = segs[2]
                st = str(body.get("status") or "").strip()
                if st not in ("待确认", "已确认", "已提单", "已解决", "已忽略"):
                    return self._send_json({"error": "状态不合法"}, 400)
                db.ex("UPDATE requirement SET status=? WHERE id=?", (st, rid))
                return self._send_json({"ok": True})

            # ------- 同步 / 批量分析 / 设置
            if method == "POST" and path == "/api/sync":
                scope = str(body.get("scope") or "today").strip().lower()
                if scope == "custom":
                    # 也兼容 {scope:"custom", days:N} 的写法
                    try:
                        n = int(body.get("days"))
                    except Exception:
                        return self._send_json({"error": "自定义同步天数需要是 1~36500 的正整数"}, 400)
                    scope = "days:%d" % n
                if scope in ("all", "history", "full"):
                    scope = "all"
                elif scope == "scan" or scope == "today":
                    pass
                elif re.fullmatch(r"days:\d{1,5}", scope):
                    n = int(scope.split(":", 1)[1])
                    if n < 1 or n > 36500:
                        return self._send_json({"error": "自定义同步天数需要是 1~36500 的正整数"}, 400)
                    scope = "days:%d" % n
                elif re.fullmatch(r"\d{1,5}d", scope):
                    n = int(scope[:-1])
                    if n < 1 or n > 36500:
                        return self._send_json({"error": "同步天数需要是 1~36500 的正整数"}, 400)
                    scope = "%dd" % n
                else:
                    scope = "today"
                analyze_after = bool(body.get("analyze")) and scope != "scan"
                if analyze_after and not model_status().get("configured"):
                    return self._send_json({"error": "还没有配置分析模型：请先到「数据接入与设置」里填 API Key（或切换为演示模型）"}, 400)
                running = jobs.latest("sync")
                if running and running.get("status") == "running":
                    return self._send_json({"job_id": running["id"], "running": True})
                jid = jobs.create("sync", 0, "准备同步…")
                threading.Thread(target=sync.run_sync_job, args=(jid, scope, analyze_after), daemon=True).start()
                return self._send_json({"job_id": jid})

            if method == "POST" and path == "/api/analyze":
                running = jobs.latest("analyze")
                if running and running.get("status") == "running":
                    return self._send_json({"job_id": running["id"], "running": True})
                ids = body.get("ids")
                if ids:
                    ids = [str(x) for x in ids][:200]
                elif body.get("all"):
                    ids = analyze.select_targets(None)      # 所有有聊天记录的客户
                else:
                    ids = analyze.select_targets(int(body.get("limit") or 20))
                if not ids:
                    return self._send_json({"error": "没有可分析的客户：请先同步今日聊天记录"}, 400)
                jid = jobs.create("analyze", len(ids), "准备分析…")
                threading.Thread(target=analyze.run_analysis_job, args=(jid, ids), daemon=True).start()
                return self._send_json({"job_id": jid, "total": len(ids)})

            if method == "POST" and path == "/api/settings":
                return self._send_json(api_settings_save(body))
            if method == "POST" and path == "/api/settings/test":
                return self._send_json(api_settings_test(body))
            if method == "POST" and path == "/api/settings/test-wecom":
                return self._send_json(api_wecom_test())

            if method == "POST" and path == "/api/shutdown":
                threading.Thread(target=self._delayed_shutdown, daemon=True).start()
                return self._send_json({"ok": True, "message": "本地服务已关闭"})

            return self._send_json({"error": "not found", "path": path}, 404)
        except Exception as e:
            import traceback
            traceback.print_exc()
            return self._send_json({"error": "服务器内部错误：%s" % str(e)[:200]}, 500)

    def _delayed_shutdown(self):
        time.sleep(0.5)
        try:
            self.server.shutdown()
            self.server.server_close()
        except Exception:
            pass

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PATCH(self):
        self._route("PATCH")

    def do_PUT(self):
        self._route("PUT")


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("CI_PORT", "8765"))
    # 启动程序（Windows/macOS）可设置 CI_LOG_FILE：把 stdout/stderr 直接写入日志文件，无需终端窗口
    log_path = (os.environ.get("CI_LOG_FILE") or "").strip()
    if log_path:
        try:
            log_dir = os.path.dirname(os.path.abspath(log_path))
            if log_dir:
                os.makedirs(log_dir, exist_ok=True)
            lf = open(log_path, "a", buffering=1, encoding="utf-8", errors="replace")
            sys.stdout = lf
            sys.stderr = lf
        except Exception:
            pass
    db.init()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    # 记录进程号，供启动程序 / 排查使用
    try:
        with open(os.path.join(db.DATA_DIR, "server.pid"), "w") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass
    print("客户洞察分析系统已启动 → http://127.0.0.1:%d" % port, flush=True)
    print("数据目录：%s" % db.DATA_DIR, flush=True)
    try:
        httpd.serve_forever()
        print("\n本地服务已关闭", flush=True)
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
