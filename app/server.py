#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""客户洞察分析系统 · 本地服务（Python 标准库，无第三方依赖）。

启动：python3 app/server.py [端口，默认 8765]
打开：http://127.0.0.1:8765
"""
import base64
import csv
import datetime
import io
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import acceptance  # noqa: E402
import analyze  # noqa: E402
import db  # noqa: E402
import feishu_form  # noqa: E402
import geocode  # noqa: E402
import jobs  # noqa: E402
import llm  # noqa: E402
import members  # noqa: E402
import reqgroups  # noqa: E402
import sync  # noqa: E402
import tablefile  # noqa: E402
import wecom  # noqa: E402

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
TZ = datetime.timezone(datetime.timedelta(hours=8))
APP_NAME = "customer-insight"
APP_VERSION = "0.29.6"

_DOCTOR_CACHE = {"at": 0, "val": None}
_DOCTOR_LOCK = threading.Lock()
_START_LOCK = threading.Lock()

# GitHub 更新检测：以仓库最新 Release 的版本号为准
GITHUB_REPO = "lingxingwen-bot/lingxing-customer-insight"
GITHUB_RELEASES_LATEST = "https://github.com/%s/releases/latest" % GITHUB_REPO
GITHUB_API_LATEST = "https://api.github.com/repos/%s/releases/latest" % GITHUB_REPO
UPDATE_CACHE_TTL = 600
UPDATE_CACHE_TTL_ERR = 60
_UPDATE_CACHE = {"at": 0.0, "val": None}
_UPDATE_LOCK = threading.Lock()


class BadRequest(ValueError):
    """参数校验错误（返回 HTTP 400，而不是 500）。"""


def today_start():
    d = datetime.datetime.now(TZ).date()
    return int(datetime.datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp())


def wecom_status():
    with _DOCTOR_LOCK:
        val = _DOCTOR_CACHE["val"]
        # 成功状态缓存 20 秒，未就绪状态只缓存 2 秒：用户刚授予完全磁盘访问权限后刷新能立刻看到变化
        ttl = 20 if (val and val.get("ok")) else 2
        if val and time.time() - _DOCTOR_CACHE["at"] < ttl:
            return val
        d = wecom.doctor()
        text = (d.get("text") or "")
        ok = bool(d.get("ok")) and ("ready" in text.lower())
        val = {"ok": ok, "text": text[:120], "binary": wecom.binary_label(), "available": wecom.available()}
        _DOCTOR_CACHE.update({"at": time.time(), "val": val})
        return val


# 客户健康状态：群内最近一条消息距今超过 30 天，且未触发「流失预警」，即标记为「长期未咨询」
LONG_SILENT_DAYS = 30
LONG_SILENT_SECONDS = LONG_SILENT_DAYS * 86400


def _effective_status(status, analyzed_at, last_active, now=None):
    st = (status or "").strip()
    if st == "流失预警":
        return "流失预警"
    if last_active and int(last_active) <= int((now or time.time()) - LONG_SILENT_SECONDS):
        return "长期未咨询"
    if not analyzed_at or not st:
        return "未分析"
    return st


def _effective_status_sql(now=None):
    cutoff = int((now or time.time()) - LONG_SILENT_SECONDS)
    return ("(CASE WHEN COALESCE(cu.status,'')='流失预警' THEN '流失预警' "
            "WHEN COALESCE((SELECT MAX(c.last_message_time) FROM conversation c WHERE c.customer_id=cu.id),0)>0 "
            "AND COALESCE((SELECT MAX(c.last_message_time) FROM conversation c WHERE c.customer_id=cu.id),0)<=%d "
            "THEN '长期未咨询' "
            "WHEN cu.analyzed_at IS NULL OR TRIM(COALESCE(cu.status,''))='' THEN '未分析' "
            "ELSE cu.status END)" % cutoff)


def cust_json(row):
    if row is None:
        return None
    d = dict(row)
    d["kp"] = db.jload(d.get("kp"), [])
    d["platforms"] = db.jload(d.get("platforms"), [])
    d["logistics"] = db.jload(d.get("logistics"), [])
    d["modules"] = db.jload(d.get("modules"), [])
    d["analyzed"] = bool(d.get("analyzed_at"))
    if "last_active" in d:
        now = time.time()
        last_active = d.get("last_active")
        raw_status = (d.get("status") or "").strip()
        d["ai_status"] = raw_status
        d["status"] = _effective_status(raw_status, d.get("analyzed_at"), last_active, now)
        d["silent_days"] = max(0, int((now - int(last_active)) // 86400)) if last_active else None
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
            "last_sync_job": jobs.latest("sync"), "last_analyze_job": jobs.latest("analyze"),
            "platform": sys.platform, "version": APP_VERSION,
            "onboarding_seen": bool(db.load_settings().get("onboarding_seen"))}


# ---------------------------------------------------------------- GitHub 更新检测

def _parse_version(v):
    """解析 0.29.5 / v0.29.5 / 0.29.5-beta 这类版本号，返回 (major, minor, patch)。"""
    m = re.match(r"^\s*[vV]?(\d+)(?:\.(\d+))?(?:\.(\d+))?", str(v or ""))
    if not m:
        return None
    return tuple(int(x or 0) for x in m.groups())


def _pick_release_asset(assets, platform=None):
    """按当前平台从 Release assets 里选安装包下载地址；找不到时返回空串（由调用方回退到 Release 页面）。"""
    plat = platform or sys.platform
    if plat == "darwin":
        suffix = "-macos-arm64.dmg"
    elif plat in ("win32", "windows"):
        suffix = "-windows-x64.zip"
    else:
        return ""
    for a in assets or []:
        name = str(a.get("name") or "").strip().lower()
        if name.endswith(suffix):
            return str(a.get("browser_download_url") or "")
    return ""


def _update_error_text(exc):
    s = str(exc or "")
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in (403, 429):
            return "GitHub API 访问受限（可能触发频率限制），请稍后重试"
        if exc.code == 404:
            return "GitHub 上暂未找到已发布的 Release 版本"
        return "GitHub 返回错误 HTTP %s" % exc.code
    if isinstance(exc, urllib.error.URLError) or "timed out" in s.lower() or "timeout" in s.lower():
        return "无法连接 GitHub，请检查网络后重试"
    return s[:200] or "检查更新失败"


def _fetch_github_latest_release():
    req = urllib.request.Request(
        GITHUB_API_LATEST,
        headers={
            "User-Agent": "lingxing-customer-insight/%s" % APP_VERSION,
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=6) as resp:
        raw = resp.read().decode("utf-8", "replace")
    return json.loads(raw)


def api_update_check(force=False):
    """检查 GitHub 最新 Release 是否有比当前版本更新的版本；异常不抛出，返回 ok:false。"""
    now = time.time()
    with _UPDATE_LOCK:
        cached = _UPDATE_CACHE.get("val")
        cached_at = float(_UPDATE_CACHE.get("at") or 0)
    if not force and cached is not None:
        ttl = UPDATE_CACHE_TTL if cached.get("ok") else UPDATE_CACHE_TTL_ERR
        if now - cached_at < ttl:
            out = dict(cached)
            out["cached"] = True
            return out
    try:
        data = _fetch_github_latest_release()
        if not isinstance(data, dict):
            raise ValueError("GitHub 返回内容格式异常")
        tag = str(data.get("tag_name") or "").strip()
        remote = _parse_version(tag)
        cur = _parse_version(APP_VERSION)
        if not remote:
            raise ValueError("无法解析 GitHub 最新版本号：%s" % (tag or "空"))
        assets = data.get("assets") or []
        release_url = str(data.get("html_url") or "").strip() or GITHUB_RELEASES_LATEST
        out = {
            "ok": True,
            "current_version": APP_VERSION,
            "latest_version": ".".join(str(x) for x in remote),
            "tag_name": tag or ("v" + ".".join(str(x) for x in remote)),
            "has_update": bool(cur and remote > cur),
            "release_url": release_url,
            "download_url": _pick_release_asset(assets) or release_url,
            "release_name": str(data.get("name") or tag or ""),
            "published_at": str(data.get("published_at") or ""),
            "notes": str(data.get("body") or "")[:1200],
            "repo_url": "https://github.com/%s" % GITHUB_REPO,
            "checked_at": int(now),
            "cached": False,
        }
    except Exception as e:
        out = {
            "ok": False,
            "current_version": APP_VERSION,
            "has_update": False,
            "release_url": GITHUB_RELEASES_LATEST,
            "download_url": GITHUB_RELEASES_LATEST,
            "repo_url": "https://github.com/%s" % GITHUB_REPO,
            "error": _update_error_text(e),
            "checked_at": int(now),
            "cached": False,
        }
    with _UPDATE_LOCK:
        _UPDATE_CACHE.update({"at": time.time(), "val": out})
    return out


def _param_list(params, name):
    """解析多选筛选参数：支持 repeated (?grade=S&grade=A) 与逗号分隔。"""
    out = []
    for raw in (params.get(name) or []):
        for part in str(raw or "").split(","):
            part = part.strip()
            if not part or part == "全部" or part in out:
                continue
            out.append(part)
    return out


def _customers_where(params):
    q = (params.get("q") or [""])[0].strip()
    grades = _param_list(params, "grade")
    stages = _param_list(params, "stage")
    owners = _param_list(params, "owner")
    regions = _param_list(params, "region")
    modules = _param_list(params, "module")
    bizs = _param_list(params, "biz")
    statuses = _param_list(params, "status")

    where = " WHERE 1=1 "
    args = []

    def in_or_none(col, vals, none_test):
        nonlocal where, args
        real = [v for v in vals if v not in ("__none__", "未赋级", "未分配", "未识别", "未填写地区")]
        has_none = len(real) < len(vals)
        parts = []
        if real:
            parts.append("%s IN (%s)" % (col, ",".join("?" * len(real))))
            args += real
        if has_none:
            parts.append(none_test)
        if parts:
            where += " AND (" + " OR ".join(parts) + ")"

    if q:
        where += " AND (cu.name LIKE ? OR cu.id LIKE ? OR cu.alias LIKE ? OR COALESCE(cu.region,'') LIKE ? OR COALESCE(cu.address,'') LIKE ?)"
        args += ["%" + q + "%"] * 5
    if grades:
        in_or_none("cu.grade", grades, "(cu.grade IS NULL OR TRIM(cu.grade)='')")
    if stages:
        in_or_none("cu.stage", stages, "(cu.stage IS NULL OR TRIM(cu.stage)='')")
    if owners:
        in_or_none("cu.owner", owners, "(cu.owner IS NULL OR TRIM(cu.owner)='')")
    if regions:
        in_or_none("cu.region", regions, "(cu.region IS NULL OR TRIM(cu.region)='')")
    if modules:
        parts = []
        for m in modules:
            if m == "__none__":
                parts.append("(cu.modules IS NULL OR cu.modules IN ('','[]'))")
            else:
                parts.append("cu.modules LIKE ?")
                args.append('%"' + m + '"%')
        where += " AND (" + " OR ".join(parts) + ")"
    if bizs:
        parts = []
        for b in bizs:
            if b == "__none__":
                parts.append("(COALESCE(cu.platforms,'[]') IN ('','[]') AND COALESCE(cu.logistics,'[]') IN ('','[]'))")
            else:
                parts.append("(cu.platforms LIKE ? OR cu.logistics LIKE ?)")
                args += ['%"' + b + '"%', '%"' + b + '"%']
        where += " AND (" + " OR ".join(parts) + ")"
    if statuses:
        eff = _effective_status_sql()
        parts = []
        for st in statuses:
            parts.append(eff + "=?")
            args.append(st)
        where += " AND (" + " OR ".join(parts) + ")"
    return where, args


def _filters_active(params):
    if (params.get("q") or [""])[0].strip():
        return True
    for k in ("grade", "stage", "owner", "region", "module", "biz", "status"):
        if _param_list(params, k):
            return True
    return False


# 等级排序：S > A > B > C > K > D > 未赋级
GRADE_RANK_SQL = "CASE cu.grade WHEN 'S' THEN 6 WHEN 'A' THEN 5 WHEN 'B' THEN 4 WHEN 'C' THEN 3 WHEN 'K' THEN 2 WHEN 'D' THEN 1 ELSE 0 END"


def api_dashboard(params=None):
    params = params or {}
    ts = today_start()
    where, args = _customers_where(params)
    scope = "SELECT cu.id FROM customer cu " + where
    a = tuple(args)

    def one(sql, extra=None):
        return db.q1(sql, a + tuple(extra or []))["n"]

    eff = _effective_status_sql()
    counts = {
        "customers": one("SELECT COUNT(*) n FROM customer cu " + where),
        "all_customers": db.q1("SELECT COUNT(*) n FROM customer")["n"],
        "analyzed": one("SELECT COUNT(*) n FROM customer cu " + where + " AND cu.analyzed_at IS NOT NULL"),
        "messages": one("SELECT COUNT(*) n FROM message m WHERE m.customer_id IN (" + scope + ")"),
        "messages_today": one("SELECT COUNT(*) n FROM message m WHERE m.customer_id IN (" + scope + ") AND m.send_time>=?", (ts,)),
        "impl_needs": one("SELECT COUNT(*) n FROM requirement r WHERE r.customer_id IN (" + scope + ") AND r.kind='implementation' AND r.status NOT IN ('已解决','已忽略')"),
        "opt_needs": one("SELECT COUNT(*) n FROM requirement r WHERE r.customer_id IN (" + scope + ") AND r.kind='optimization' AND r.status NOT IN ('已解决','已忽略')"),
        "p0_needs": one("SELECT COUNT(*) n FROM requirement r WHERE r.customer_id IN (" + scope + ") AND r.priority='P0' AND r.status NOT IN ('已解决','已忽略')"),
        "risk": one("SELECT COUNT(*) n FROM customer cu " + where + " AND " + eff + " IN ('风险','流失预警')"),
        "comp_high": one("SELECT COUNT(DISTINCT cs.customer_id) n FROM competitor_signal cs WHERE cs.customer_id IN (" + scope + ") AND cs.level>=3"),
        "conversations": one("SELECT COUNT(*) n FROM conversation c WHERE c.customer_id IN (" + scope + ")"),
        "verified": one("SELECT COUNT(*) n FROM customer cu " + where + " AND cu.stage='已验收'"),
    }
    dist_rows = db.q("SELECT " + eff + " s, COUNT(*) n FROM customer cu " + where + " GROUP BY s", a)
    dist = {r["s"]: r["n"] for r in dist_rows}
    order = ["健康", "需关注", "风险", "长期未咨询", "流失预警", "未分析"]
    status_dist = [{"status": k, "n": dist.get(k, 0)} for k in order]

    risk = db.q(
        """SELECT cu.id, cu.name, cu.grade, cu.health, """ + eff + """ AS status, cu.needs, cu.comp, cu.summary FROM customer cu
           """ + where + """ AND """ + eff + """ IN ('风险','流失预警') ORDER BY cu.health ASC LIMIT 8""", a
    )
    recent = db.q(
        """SELECT r.*, cu.name AS customer_name, cu.grade AS grade FROM requirement r
           JOIN customer cu ON cu.id=r.customer_id """ + where + """ ORDER BY r.created_at DESC, r.id DESC LIMIT 8""", a
    )
    comps = db.q(
        """SELECT cs.*, cu.name AS customer_name FROM competitor_signal cs JOIN customer cu ON cu.id=cs.customer_id
           """ + where + """ ORDER BY cs.level DESC, cs.occurred_at DESC LIMIT 6""", a
    )
    req_cats = {}
    for kind in ("implementation", "optimization"):
        req_cats[kind] = [dict(r) for r in db.q(
            """SELECT r.category, COUNT(*) n FROM requirement r JOIN customer cu ON cu.id=r.customer_id
               """ + where + """ AND r.kind=? GROUP BY r.category ORDER BY n DESC""", a + (kind,))]
    comp_dist = [dict(r) for r in db.q(
        """SELECT cs.competitor, COUNT(*) n, MAX(cs.level) lv FROM competitor_signal cs JOIN customer cu ON cu.id=cs.customer_id
           """ + where + """ GROUP BY cs.competitor ORDER BY n DESC, lv DESC LIMIT 8""", a)]
    avg_sent = db.q1(
        """SELECT ROUND(AVG(idx)) a FROM sentiment_day s
           WHERE s.date=(SELECT MAX(date) FROM sentiment_day x WHERE x.customer_id=s.customer_id)
           AND s.customer_id IN (""" + scope + """)""", a
    )["a"]
    last = db.q1("SELECT * FROM sync_log ORDER BY id DESC LIMIT 1")
    owners = [r["owner"] for r in db.q(
        "SELECT DISTINCT owner FROM customer WHERE owner IS NOT NULL AND TRIM(owner) <> '' ORDER BY owner COLLATE NOCASE")]
    regions = [r["region"] for r in db.q(
        "SELECT DISTINCT TRIM(region) AS region FROM customer WHERE region IS NOT NULL AND TRIM(region) <> '' ORDER BY region COLLATE NOCASE")]
    return {
        "counts": counts,
        "filters_active": _filters_active(params),
        "owners": owners,
        "regions": regions,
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


CUST_SORT_SQL = {
    "customer": "cu.name COLLATE NOCASE",
    "grade": "CASE WHEN cu.grade IS NULL OR TRIM(cu.grade)='' THEN 1 ELSE 0 END, " + GRADE_RANK_SQL,
    "biz": "COALESCE(cu.platforms,'')",
    "kp": "CASE WHEN cu.kp IS NULL OR cu.kp='' OR cu.kp='[]' THEN 0 ELSE (LENGTH(cu.kp)-LENGTH(REPLACE(cu.kp,'\"role\"','')))/6 END",
    "stage": "cu.stage",
    "owner": "COALESCE(cu.owner,'') COLLATE NOCASE",
    "region": "COALESCE(cu.region,'') COLLATE NOCASE",
    "address": "COALESCE(cu.address,'') COLLATE NOCASE",
    "health": "cu.health IS NULL, COALESCE(cu.health,-1)",
    "comp": "COALESCE((SELECT MAX(k.level) FROM competitor_signal k WHERE k.customer_id=cu.id),0)",
    "active": "COALESCE((SELECT MAX(c.last_message_time) FROM conversation c WHERE c.customer_id=cu.id),0)",
}


def _customers_order(params):
    sort = (params.get("sort") or [""])[0].strip()
    order = (params.get("order") or [""])[0].strip().lower()
    direction = "ASC" if order == "asc" else "DESC"
    if sort == "hstatus":
        eff = _effective_status_sql()
        return (" ORDER BY CASE " + eff + " WHEN '流失预警' THEN 5 WHEN '长期未咨询' THEN 4 WHEN '风险' THEN 3 "
                "WHEN '需关注' THEN 2 WHEN '健康' THEN 1 ELSE 0 END %s, cu.name COLLATE NOCASE ASC, cu.id ASC" % direction)
    if sort == "grade":
        return " ORDER BY CASE WHEN cu.grade IS NULL OR TRIM(cu.grade)='' THEN 1 ELSE 0 END ASC, " + GRADE_RANK_SQL + " %s, cu.name COLLATE NOCASE ASC, cu.id ASC" % direction
    if sort == "health":
        return " ORDER BY (cu.health IS NULL) ASC, COALESCE(cu.health,-1) %s, cu.name COLLATE NOCASE ASC, cu.id ASC" % direction
    if sort in CUST_SORT_SQL:
        return " ORDER BY %s %s, cu.name COLLATE NOCASE ASC, cu.id ASC" % (CUST_SORT_SQL[sort], direction)
    eff = _effective_status_sql()
    # 默认排序：最近有聊天记录的客户 / 群优先置顶（按最近一条消息时间从新到旧；无聊天记录置底），
    # 同一时间再按健康风险优先、已分析优先、客户名称兜底。
    return (""" ORDER BY COALESCE((SELECT MAX(c.last_message_time) FROM conversation c WHERE c.customer_id=cu.id), 0) DESC,
             CASE """ + eff + """ WHEN '流失预警' THEN 0 WHEN '长期未咨询' THEN 1 WHEN '风险' THEN 2
             WHEN '需关注' THEN 3 WHEN '健康' THEN 4 ELSE 5 END,
             CASE WHEN cu.analyzed_at IS NOT NULL THEN 0 ELSE 1 END,
             cu.name COLLATE NOCASE ASC, cu.id ASC""")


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
           """ + base + _customers_order(params) + """ LIMIT ? OFFSET ?""",
        tuple(args + [page_size, offset]),
    )
    owners = [r["owner"] for r in db.q(
        "SELECT DISTINCT owner FROM customer WHERE owner IS NOT NULL AND TRIM(owner) <> '' ORDER BY owner COLLATE NOCASE")]
    regions = [r["region"] for r in db.q(
        "SELECT DISTINCT TRIM(region) AS region FROM customer WHERE region IS NOT NULL AND TRIM(region) <> '' ORDER BY region COLLATE NOCASE")]
    return {"total": total, "items": [cust_json(r) for r in rows], "page": page, "page_size": page_size, "pages": pages, "owners": owners, "regions": regions}


# ---------------------------------------------------------------- 客户地图看板

def _map_owners_regions():
    owners = [r["owner"] for r in db.q(
        "SELECT DISTINCT owner FROM customer WHERE owner IS NOT NULL AND TRIM(owner) <> '' ORDER BY owner COLLATE NOCASE")]
    regions = [r["region"] for r in db.q(
        "SELECT DISTINCT TRIM(region) AS region FROM customer WHERE region IS NOT NULL AND TRIM(region) <> '' ORDER BY region COLLATE NOCASE")]
    return owners, regions


def api_map_customers(params):
    """客户地图看板数据：沿用客户列表筛选；未定位客户返回原因；已定位客户带经纬度与精度级别。"""
    where, args = _customers_where(params)
    rows = db.q(
        """SELECT cu.id, cu.name, cu.grade, cu.stage, cu.owner, cu.region, cu.address,
                  cu.lat, cu.lng, cu.geo_level, cu.geo_label, cu.geo_city, cu.geo_district,
                  cu.geo_src, cu.geo_at, cu.health, cu.status, cu.analyzed_at
           FROM customer cu """ + where + """ ORDER BY cu.name COLLATE NOCASE, cu.id""",
        tuple(args),
    )
    points = []
    areas = {}
    unlocated = []
    no_source = unresolved = pending_exact = exact = 0
    for r in rows:
        d = geocode.ensure_customer_geo(r)
        addr = (d.get("address") or "").strip()
        region = (d.get("region") or "").strip()
        src = addr or region
        if not src:
            no_source += 1
        elif d.get("lat") is None or d.get("lng") is None:
            unresolved += 1
        level = (d.get("geo_level") or "").strip()
        if src and level != "amap":
            pending_exact += 1
        if d.get("lat") is not None and d.get("lng") is not None:
            city = (d.get("geo_city") or "").strip()
            dist = (d.get("geo_district") or "").strip()
            label = (d.get("geo_label") or "").strip()
            area = (city + " · " + dist) if (city and dist) else (city or label or src)
            if level == "amap":
                exact += 1
            points.append({
                "id": d["id"], "name": d.get("name") or "", "grade": d.get("grade") or "",
                "stage": d.get("stage") or "", "owner": d.get("owner") or "",
                "region": region, "address": addr,
                "lat": round(float(d["lat"]), 6), "lng": round(float(d["lng"]), 6),
                "level": level, "label": label, "area": area,
                "city": city, "district": dist,
                "source_kind": "address" if addr else "region",
            })
            a = areas.setdefault(area, {"area": area, "city": city, "district": dist, "n": 0, "amap": 0})
            a["n"] += 1
            if level == "amap":
                a["amap"] += 1
        else:
            if len(unlocated) < 40:
                if not src:
                    reason = "缺少详细地址 / 地区"
                else:
                    reason = "地址暂未能识别"
                unlocated.append({
                    "id": d["id"], "name": d.get("name") or "", "grade": d.get("grade") or "",
                    "owner": d.get("owner") or "", "region": region, "address": addr,
                    "reason": reason,
                })
    area_list = sorted(areas.values(), key=lambda x: (-x["n"], x["area"]))
    settings = db.load_settings()
    key = (settings.get("amap_key") or "").strip()
    owners, regions = _map_owners_regions()
    return {
        "total": len(rows),
        "located": len(points),
        "exact": exact,
        "approx": len(points) - exact,
        "unlocated": len(rows) - len(points),
        "no_source": no_source,
        "unresolved": unresolved,
        "pending_exact": pending_exact,
        "has_key": bool(key),
        "key_masked": db.mask_key(key),
        "points": points,
        "areas": area_list,
        "area_count": len(area_list),
        "unlocated_items": unlocated,
        "owners": owners,
        "regions": regions,
    }


def api_map_geocode(body):
    """启动后台任务：用高德 Web 服务精准解析客户详细地址（未配置 Key 时提示）。"""
    settings = db.load_settings()
    if not (settings.get("amap_key") or "").strip():
        raise BadRequest("还没有配置高德 Web 服务 Key：请到「数据接入与设置 → 客户地图」填写（高德开放平台可免费申请 Web 服务 Key）")
    ids = body.get("ids")
    if ids is not None:
        if not isinstance(ids, list):
            raise BadRequest("ids 必须是客户ID数组")
        ids = [str(x) for x in ids][:3000]
    force = bool(body.get("force"))
    with _START_LOCK:
        running = jobs.latest("geocode")
        if running and running.get("status") == "running":
            return {"job_id": running["id"], "running": True, "total": running.get("total") or 0}
        targets = geocode.list_targets(force=force, ids=ids)
        if not targets:
            return {"ok": True, "noop": True, "total": 0, "message": "没有需要精准解析的客户地址"}
        jid = jobs.create("geocode", len(targets), "准备精准解析 %d 个客户地址…" % len(targets))
        threading.Thread(target=geocode.run_geocode_job, args=(jid, ids, force), daemon=True).start()
        return {"job_id": jid, "total": len(targets), "running": False}


def api_map_test(body):
    settings = db.load_settings()
    key = str(body.get("key") or "").strip() or (settings.get("amap_key") or "").strip()
    if not key:
        return {"ok": False, "error": "请先填写或保存高德 Web 服务 Key"}
    return geocode.test_key(key)


# ---------------------------------------------------------------- 客户列表：导出 / 批量导入

EXPORT_HEADERS = ["客户ID", "客户名称", "客户等级", "实施状态", "实施负责人", "地区", "详细地址", "健康状态", "健康分", "使用板块", "业务情况", "群数", "消息数", "最近活跃时间"]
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
    order_sql = _customers_order(params)
    rows = db.q(
        """SELECT cu.*,
             (SELECT COUNT(*) FROM conversation c WHERE c.customer_id=cu.id) AS conv_count,
             (SELECT MAX(c.last_message_time) FROM conversation c WHERE c.customer_id=cu.id) AS last_active,
             (SELECT COUNT(*) FROM message m WHERE m.customer_id=cu.id) AS msg_count
           FROM customer cu """ + where + order_sql,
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
            d.get("region") or "",
            d.get("address") or "",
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
    if up in ("S", "A", "B", "C", "K", "D"):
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


def api_parse_table(body):
    """解析上传的表格文件（xlsx/xlsm/xls/csv/tsv）为二维数组，供客户信息批量导入复用。"""
    filename = str(body.get("filename") or "upload.xlsx")[:160]
    b64 = str(body.get("data_base64") or "")
    if b64.startswith("data:"):
        b64 = b64.split(",", 1)[1] if "," in b64 else ""
    if not b64:
        return None, "文件内容为空"
    try:
        raw = base64.b64decode(b64, validate=False)
    except Exception:
        return None, "文件内容编码不正确，无法解析"
    try:
        rows = tablefile.parse_table(filename, raw)
    except tablefile.TableError as e:
        return None, str(e)
    if not rows:
        return None, "表格是空的（至少需要一行表头 + 一行数据）"
    return {"ok": True, "filename": os.path.basename(filename), "rows": rows, "row_count": len(rows)}, None


IMPORT_HEADERS = ["客户ID", "客户名称", "客户等级", "实施状态", "实施负责人", "地区", "详细地址"]


def api_import_template_xlsx():
    """生成客户信息导入模板 .xlsx（带 5 行真实客户示例，含地区与详细地址列）。"""
    rows = db.q("SELECT id, name, grade, stage, owner, region, address FROM customer ORDER BY COALESCE(updated_at, created_at, 0) DESC, id LIMIT 5")
    data = [[r["id"] or "", r["name"] or "", r["grade"] or "", r["stage"] or "实施中", r["owner"] or "", r["region"] or "", r["address"] or ""] for r in rows]
    if not data:
        data = [["10023881", "示例客户", "S", "实施中", "张三", "深圳宝安", "广东省深圳市宝安区新安街道兴东社区 68 号"]]
    return tablefile.build_xlsx(IMPORT_HEADERS, data)


_ADDR_CLEAR_WORDS = ("无", "-", "—", "清除", "空", "NONE", "NULL", "未填写")
_GEO_RESET_SQL = ("lat=NULL", "lng=NULL", "geo_level=''", "geo_label=''", "geo_city=''",
                  "geo_district=''", "geo_src=''", "geo_at=NULL")


def _norm_address(v):
    """详细地址：合并多余空白并限制 200 字；返回规范化文本（不处理清空语义）。"""
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:200]


def api_customers_import(body):
    """按客户ID为准批量更新客户信息（客户名称 / 客户等级 / 实施状态 / 实施负责人 / 地区 / 详细地址）。"""
    rows = body.get("rows")
    if not isinstance(rows, list):
        return None, "请求格式不对：需要 rows 数组"
    existing = {str(r["id"]): dict(r) for r in db.q("SELECT id, name, grade, stage, owner, region, address FROM customer")}
    now = db.now()
    updated = 0
    unchanged = 0
    unmatched = []
    invalid = []
    no_id = 0
    c = db.conn()
    try:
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
            fields, vals, changes = [], [], {}
            name = item.get("name")
            if name is not None:
                name = str(name).strip()[:80]
                if name and name != (cust.get("name") or ""):
                    fields.append("name=?")
                    vals.append(name)
                    changes["name"] = name
            if "grade" in item:
                g, ok = _norm_grade_in(item.get("grade"))
                if not ok:
                    invalid.append("%s：等级「%s」无法识别（只能是 S/A/B/C/K/D，填「未赋级」可清空）" % (cid, item.get("grade")))
                    continue
                if g is not None and g != (cust.get("grade") or ""):
                    fields.append("grade=?")
                    vals.append(g)
                    changes["grade"] = g
            if "stage" in item:
                st, ok = _norm_stage_in(item.get("stage"))
                if not ok:
                    invalid.append("%s：实施状态「%s」无法识别（只能是 实施中 / 已验收）" % (cid, item.get("stage")))
                    continue
                if st is not None and st != (cust.get("stage") or ""):
                    fields.append("stage=?")
                    vals.append(st)
                    changes["stage"] = st
            if "owner" in item:
                raw_owner = item.get("owner")
                if raw_owner is not None:
                    raw_owner = str(raw_owner).strip()[:40]
                    # 空白单元格保持原值；只有明确填「无 / - / 清除」才清空实施负责人
                    if raw_owner == "":
                        ow = None
                    elif raw_owner in _STAGE_CLEAR_WORDS:
                        ow = ""
                    else:
                        ow = raw_owner
                    if ow is not None and ow != (cust.get("owner") or ""):
                        fields.append("owner=?")
                        vals.append(ow)
                        changes["owner"] = ow
            addr_changed = False
            region_changed = False
            if "address" in item:
                raw_addr = item.get("address")
                if raw_addr is not None:
                    addr = _norm_address(raw_addr)
                    # 空白单元格保持原值；明确填「无 / - / 清除」才清空详细地址
                    if addr == "":
                        ad = None
                    elif addr.upper() in _ADDR_CLEAR_WORDS:
                        ad = ""
                    else:
                        ad = addr
                    if ad is not None and ad != (cust.get("address") or ""):
                        fields.append("address=?")
                        vals.append(ad)
                        changes["address"] = ad
                        addr_changed = True
            if "region" in item:
                raw_region = item.get("region")
                if raw_region is not None:
                    # 地区统一去掉全部空白（「深圳 宝安」→「深圳宝安」），避免同一地区被拆成多个选项
                    raw_region = re.sub(r"\s+", "", str(raw_region))[:60]
                    # 空白单元格保持原值；明确填「无 / - / 清除」才清空地区
                    if raw_region == "":
                        rg = None
                    elif raw_region.upper() in ("无", "-", "—", "清除", "空", "NONE", "NULL", "未填写"):
                        rg = ""
                    else:
                        rg = raw_region
                    if rg is not None and rg != (cust.get("region") or ""):
                        fields.append("region=?")
                        vals.append(rg)
                        changes["region"] = rg
                        region_changed = True
            eff_address = changes.get("address", cust.get("address") or "")
            if addr_changed or (region_changed and not eff_address):
                fields.extend(_GEO_RESET_SQL)
            if not fields:
                unchanged += 1
                continue
            fields.append("updated_at=?")
            vals.append(now)
            c.execute("UPDATE customer SET " + ",".join(fields) + " WHERE id=?", tuple(vals + [cid]))
            # 同一 ID 在文件里出现多次时，后续行基于最新值比较
            cust.update(changes)
            updated += 1
        if updated:
            c.commit()
    except Exception:
        try:
            c.rollback()
        except Exception:
            pass
        raise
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
    row = dict(row)
    row["last_active"] = db.q1("SELECT MAX(last_message_time) mx FROM conversation WHERE customer_id=?", (cid,))["mx"]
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
    try:
        limit = int((params.get("limit") or ["200"])[0] or 200)
    except Exception:
        raise BadRequest("参数 limit 必须是整数")
    try:
        offset = int((params.get("offset") or ["0"])[0] or 0)
    except Exception:
        raise BadRequest("参数 offset 必须是整数")
    limit = max(1, min(500, limit))
    offset = max(0, offset)
    conv = (params.get("conv") or [""])[0].strip()
    where = " WHERE m.customer_id=? "
    args = [cid]
    if conv:
        where += " AND m.conversation_id=? "
        args.append(conv)
    total = db.q1("SELECT COUNT(*) n FROM message m " + where, tuple(args))["n"]

    # 从需求卡片「查看原话」跳转进来时，按 evidence_message_id 定位到原话附近的消息窗口。
    focus_raw = (params.get("focus") or [""])[0].strip()
    focus_id = None
    if focus_raw:
        try:
            focus_id = int(focus_raw)
        except Exception:
            raise BadRequest("参数 focus 必须是整数")
        target = db.q1(
            "SELECT m.message_id, m.send_time FROM message m " + where + " AND m.message_id=?",
            tuple(args + [focus_id]),
        )
        if not target:
            raise BadRequest("未找到对应的原话消息，可能聊天记录已更新或该消息已不在当前客户下")
        newer = db.q1(
            "SELECT COUNT(*) n FROM message m " + where
            + " AND (m.send_time > ? OR (m.send_time = ? AND m.message_id > ?))",
            tuple(args + [target["send_time"], target["send_time"], focus_id]),
        )["n"]
        # 目标消息上方保留一段上下文（最多 60 条，随 limit 自适应），让它自然出现在窗口中间
        pad = min(60, max(0, limit // 2))
        offset = max(0, int(newer) - pad)

    rows = db.q("SELECT m.*, c.name AS conv_name FROM message m LEFT JOIN conversation c ON c.conversation_id=m.conversation_id "
                + where + " ORDER BY m.send_time DESC, m.message_id DESC LIMIT ? OFFSET ?", tuple(args + [limit, offset]))
    internal = {r["display"] for r in db.q(
        "SELECT DISTINCT m.display FROM member m JOIN conversation c ON c.conversation_id=m.conversation_id WHERE c.customer_id=? AND m.is_internal=1",
        (cid,))}
    items = []
    for r in reversed(rows):
        d = dict(r)
        d["is_ours"] = d["sender"] in internal
        items.append(d)
    return {"total": total, "items": items, "limit": limit, "offset": offset,
            "has_more": offset + len(rows) < total, "focus_id": focus_id}


def _requirements_where(params, force_kind=None, ignore_dates=False):
    """构造需求看板通用筛选条件，供明细接口与培训排期接口复用。

    ignore_dates=True 时保留类别 / 优先级 / 客户条件但忽略产生时间，
    用于按日趋势：点击某天时仍返回其它日期，方便直接切换查看。
    """
    kind = force_kind or (params.get("kind") or [""])[0].strip()
    pri = (params.get("priority") or [""])[0].strip()
    date_from = (params.get("date_from") or [""])[0].strip()
    date_to = (params.get("date_to") or [""])[0].strip()
    grades = _param_list(params, "grade")
    stages = _param_list(params, "stage")
    owners = _param_list(params, "owner")
    regions = _param_list(params, "region")
    q = (params.get("q") or [""])[0].strip()[:100]
    submit_status = (params.get("submit_status") or [""])[0].strip()
    if submit_status not in ("", "客服已提需求", "待提需求"):
        raise BadRequest("客服提单状态不合法")

    def _day_start(value, label):
        try:
            d = datetime.datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            raise BadRequest("%s格式应为 YYYY-MM-DD" % label)
        return int(datetime.datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp())

    where = " WHERE 1=1 "
    args = []
    if kind in ("implementation", "optimization"):
        where += " AND r.kind=? "
        args.append(kind)
    if pri:
        where += " AND r.priority=? "
        args.append(pri)
    start_ts = end_ts = None
    if not ignore_dates:
        if date_from:
            start_ts = _day_start(date_from, "开始日期")
        if date_to:
            end_ts = _day_start(date_to, "结束日期") + 86400  # 结束日期当天包含在内
        if start_ts is not None and end_ts is not None and start_ts >= end_ts:
            raise BadRequest("开始日期不能晚于结束日期")
    # 「产生时间」优先取需求原话在聊天中的发生时间；缺失时回退到需求识别入库时间
    time_expr = "COALESCE(r.quote_time, r.created_at, 0)"
    if start_ts is not None:
        where += " AND " + time_expr + " >= ? "
        args.append(start_ts)
    if end_ts is not None:
        where += " AND " + time_expr + " < ? "
        args.append(end_ts)

    def _in_or_none(col, vals, none_test):
        nonlocal where, args
        real = [v for v in vals if v not in ("__none__", "未赋级", "未分配", "未识别", "未填写地区")]
        has_none = len(real) < len(vals)
        parts = []
        if real:
            parts.append("%s IN (%s)" % (col, ",".join("?" * len(real))))
            args += real
        if has_none:
            parts.append(none_test)
        if parts:
            where += " AND (" + " OR ".join(parts) + ")"

    # 实施培训需求看板 · 客户类别多选筛选（等级 / 实施状态 / 实施负责人 / 地区）
    if grades:
        _in_or_none("cu.grade", grades, "(cu.grade IS NULL OR TRIM(cu.grade)='')")
    if stages:
        _in_or_none("cu.stage", stages, "(cu.stage IS NULL OR TRIM(cu.stage)='')")
    if owners:
        _in_or_none("cu.owner", owners, "(cu.owner IS NULL OR TRIM(cu.owner)='')")
    if regions:
        _in_or_none("cu.region", regions, "(cu.region IS NULL OR TRIM(cu.region)='')")
    if q:
        # 客户ID / 客户名称关键词筛选（产品功能需求与实施培训需求看板共用）
        where += " AND (LOWER(COALESCE(r.customer_id,'')) LIKE ? OR LOWER(COALESCE(cu.name,'')) LIKE ?) "
        like = "%" + q.lower() + "%"
        args.extend([like, like])
    # 产品功能需求 · 客服是否已帮客户提需求（旧数据 / 未识别统一按「待提需求」处理）
    if kind == "optimization" and submit_status == "客服已提需求":
        where += " AND r.submit_status=? "
        args.append("客服已提需求")
    elif kind == "optimization" and submit_status == "待提需求":
        where += " AND (r.submit_status IS NULL OR TRIM(r.submit_status)='' OR r.submit_status='待提需求') "

    meta = {"kind": kind, "priority": pri, "date_from": date_from, "date_to": date_to,
            "grade": grades, "stage": stages, "owner": owners, "region": regions,
            "q": q, "submit_status": submit_status if kind == "optimization" else ""}
    return where, args, meta


def api_requirements(params):
    where, args, meta = _requirements_where(params)
    kind = meta["kind"]
    base_from = " FROM requirement r LEFT JOIN customer cu ON cu.id=r.customer_id "
    rows = db.q(
        "SELECT r.*, cu.name AS customer_name, cu.grade AS grade, cu.stage AS stage, cu.owner AS owner, "
        "TRIM(COALESCE(cu.region,'')) AS customer_region "
        + base_from + where +
        " ORDER BY CASE r.priority WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 ELSE 2 END, COALESCE(r.quote_time, r.created_at, 0) DESC, r.id DESC LIMIT 2000",
        tuple(args),
    )
    st = dict(db.q1(
        "SELECT COUNT(*) total, "
        "COALESCE(SUM(CASE WHEN r.status NOT IN ('已解决','已忽略') THEN 1 ELSE 0 END),0) open, "
        "COALESCE(SUM(CASE WHEN r.priority='P0' THEN 1 ELSE 0 END),0) p0, "
        "COALESCE(SUM(CASE WHEN r.priority='P1' THEN 1 ELSE 0 END),0) p1, "
        "COUNT(DISTINCT r.customer_id) customers, "
        "COALESCE(SUM(CASE WHEN r.kind='optimization' AND r.submit_status='客服已提需求' THEN 1 ELSE 0 END),0) submitted, "
        "COALESCE(SUM(CASE WHEN r.kind='optimization' AND (r.submit_status IS NULL OR TRIM(r.submit_status)='' OR r.submit_status='待提需求') THEN 1 ELSE 0 END),0) pending "
        + base_from + where,
        tuple(args),
    ) or {})
    # 按日趋势不受「产生时间」筛选影响：这样点击某一天柱子后其它日期仍保留，
    # 用户可以直接切换其它日期，或用时间快捷项 / 重置回到全部时间。
    trend_where, trend_args, _ = _requirements_where(params, force_kind=kind, ignore_dates=True)
    day_rows = db.q(
        "SELECT strftime('%Y-%m-%d', COALESCE(r.quote_time, r.created_at, 0), 'unixepoch', '+8 hours') AS day, COUNT(*) AS n "
        + base_from + trend_where + " GROUP BY day ORDER BY day DESC",
        tuple(trend_args),
    )
    counts = {r["kind"]: r["n"] for r in db.q("SELECT kind, COUNT(*) n FROM requirement GROUP BY kind")}
    item_dicts = [dict(r) for r in rows]
    groups_payload = []
    group_stats = {"group_count": len(item_dicts), "merged_groups": 0, "merged_items": 0, "duplicate_items": 0}
    if (params.get("group") or [""])[0].strip() in ("1", "true", "yes") and kind == "optimization":
        grouped = reqgroups.group_requirements(item_dicts)
        for gi, g in enumerate(grouped):
            group_stats_local = {
                "ids": [r["id"] for r in g],
                "count": len(g),
                "customer_count": len({r.get("customer_id") for r in g if r.get("customer_id")}),
                "titles": list(dict.fromkeys((r.get("title") or "").strip() for r in g if (r.get("title") or "").strip())),
                "priority": min((r.get("priority") or "P2" for r in g), key=lambda p: {"P0": 0, "P1": 1}.get(p, 2)),
            }
            groups_payload.append({"key": "g%d" % (gi + 1), **group_stats_local})
        group_stats = reqgroups.summarize_groups(grouped)
    owners = [r["owner"] for r in db.q(
        "SELECT DISTINCT owner FROM customer WHERE owner IS NOT NULL AND TRIM(owner) <> '' ORDER BY owner COLLATE NOCASE")]
    regions = [r["region"] for r in db.q(
        "SELECT DISTINCT TRIM(region) AS region FROM customer WHERE region IS NOT NULL AND TRIM(region) <> '' ORDER BY region COLLATE NOCASE")]
    return {
        "kind": kind,
        "items": item_dicts,
        "groups": groups_payload,
        "counts": {"implementation": counts.get("implementation", 0), "optimization": counts.get("optimization", 0)},
        "total": st.get("total") or 0,
        "stats": {
            "total": st.get("total") or 0,
            "open": st.get("open") or 0,
            "p0": st.get("p0") or 0,
            "p1": st.get("p1") or 0,
            "customers": st.get("customers") or 0,
            "submitted": st.get("submitted") or 0,
            "pending": st.get("pending") or 0,
            **group_stats,
        },
        "by_day": [{"day": r["day"], "n": r["n"]} for r in day_rows if r["day"]],
        "filters": meta,
        "owners": owners,
        "regions": regions,
    }


# 群内 Bug 工单看板：高严重度超过 7 天 / 中严重度超过 14 天仍未反馈处理结果，标记「超时未反馈」
TICKET_SEVERITIES = ("高", "中", "低")
TICKET_OVERDUE_HIGH_DAYS = 7
TICKET_OVERDUE_MEDIUM_DAYS = 14


def _ticket_overdue_sql(now_ts=None):
    now_ts = int(now_ts or time.time())
    high_cut = now_ts - TICKET_OVERDUE_HIGH_DAYS * 86400
    med_cut = now_ts - TICKET_OVERDUE_MEDIUM_DAYS * 86400
    base = "COALESCE(r.submit_time, r.report_time, r.created_at, 0)"
    status_open = "COALESCE(NULLIF(TRIM(r.result_status),''),'待反馈') <> '已反馈'"
    return ("(%s AND %s > 0 AND ((r.severity='高' AND %s <= %d) OR (r.severity='中' AND %s <= %d)))"
            % (status_open, base, base, high_cut, base, med_cut))


def _tickets_where(params, ignore_dates=False, now_ts=None):
    q = (params.get("q") or [""])[0].strip()[:100]
    severities = _param_list(params, "severity")
    for s in severities:
        if s not in TICKET_SEVERITIES:
            raise BadRequest("严重程度不合法")
    result_status = (params.get("result_status") or [""])[0].strip()
    if result_status not in ("", "待反馈", "已反馈"):
        raise BadRequest("工单处理结果状态不合法")
    overdue_raw = (params.get("overdue") or [""])[0].strip().lower()
    if overdue_raw in ("1", "true", "yes", "超时未反馈"):
        overdue = True
    elif overdue_raw in ("", "0", "false", "no"):
        overdue = False
    else:
        raise BadRequest("超时未反馈筛选不合法")
    date_from = (params.get("date_from") or [""])[0].strip()
    date_to = (params.get("date_to") or [""])[0].strip()
    grades = _param_list(params, "grade")
    stages = _param_list(params, "stage")
    owners = _param_list(params, "owner")
    regions = _param_list(params, "region")

    def _day_start(value, label):
        try:
            d = datetime.datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            raise BadRequest("%s格式应为 YYYY-MM-DD" % label)
        return int(datetime.datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp())

    where = " WHERE 1=1 "
    args = []
    if severities:
        where += " AND r.severity IN (%s) " % ",".join("?" * len(severities))
        args += severities
    if result_status == "已反馈":
        where += " AND COALESCE(NULLIF(TRIM(r.result_status),''),'待反馈')='已反馈' "
    elif result_status == "待反馈":
        where += " AND COALESCE(NULLIF(TRIM(r.result_status),''),'待反馈')<>'已反馈' "
    if overdue:
        where += " AND " + _ticket_overdue_sql(now_ts) + " "
    time_expr = "COALESCE(r.submit_time, r.report_time, r.created_at, 0)"
    if not ignore_dates:
        if date_from:
            where += " AND " + time_expr + " >= ? "
            args.append(_day_start(date_from, "开始日期"))
        if date_to:
            where += " AND " + time_expr + " < ? "
            args.append(_day_start(date_to, "结束日期") + 86400)
        if date_from and date_to and _day_start(date_from, "开始日期") >= _day_start(date_to, "结束日期") + 86400:
            raise BadRequest("开始日期不能晚于结束日期")

    def _in_or_none(col, vals, none_test):
        nonlocal where, args
        real = [v for v in vals if v not in ("__none__", "未赋级", "未分配", "未识别", "未填写地区")]
        has_none = len(real) < len(vals)
        parts = []
        if real:
            parts.append("%s IN (%s)" % (col, ",".join("?" * len(real))))
            args += real
        if has_none:
            parts.append(none_test)
        if parts:
            where += " AND (" + " OR ".join(parts) + ")"

    if grades:
        _in_or_none("cu.grade", grades, "(cu.grade IS NULL OR TRIM(cu.grade)='')")
    if stages:
        _in_or_none("cu.stage", stages, "(cu.stage IS NULL OR TRIM(cu.stage)='')")
    if owners:
        _in_or_none("cu.owner", owners, "(cu.owner IS NULL OR TRIM(cu.owner)='')")
    if regions:
        _in_or_none("cu.region", regions, "(cu.region IS NULL OR TRIM(cu.region)='')")
    if q:
        like = "%" + q.lower() + "%"
        where += (" AND (LOWER(COALESCE(r.customer_id,'')) LIKE ? OR LOWER(COALESCE(cu.name,'')) LIKE ? "
                  "OR LOWER(COALESCE(r.title,'')) LIKE ? OR LOWER(COALESCE(r.detail,'')) LIKE ? "
                  "OR LOWER(COALESCE(r.ticket_no,'')) LIKE ? OR LOWER(COALESCE(r.quote,'')) LIKE ? "
                  "OR LOWER(COALESCE(r.result_detail,'')) LIKE ?) ")
        args.extend([like] * 7)
    meta = {"q": q, "severity": severities, "result_status": result_status, "overdue": overdue,
            "date_from": date_from, "date_to": date_to,
            "grade": grades, "stage": stages, "owner": owners, "region": regions}
    return where, args, meta


def api_tickets(params):
    now_ts = int(time.time())
    where, args, meta = _tickets_where(params, now_ts=now_ts)
    base_from = " FROM ticket r LEFT JOIN customer cu ON cu.id=r.customer_id "
    overdue_sql = _ticket_overdue_sql(now_ts)
    rows = db.q(
        "SELECT r.*, cu.name AS customer_name, cu.grade AS grade, cu.stage AS stage, cu.owner AS owner, "
        "TRIM(COALESCE(cu.region,'')) AS customer_region "
        + base_from + where +
        " ORDER BY CASE r.severity WHEN '高' THEN 0 WHEN '中' THEN 1 WHEN '低' THEN 2 ELSE 3 END, "
        "CASE WHEN " + overdue_sql + " THEN 0 ELSE 1 END, "
        "COALESCE(r.submit_time, r.report_time, r.created_at, 0) DESC, r.id DESC LIMIT 2000",
        tuple(args),
    )
    items = []
    for row in rows:
        d = dict(row)
        status = (d.get("result_status") or "").strip() or "待反馈"
        d["result_status"] = status
        base_t = d.get("submit_time") or d.get("report_time") or d.get("created_at") or 0
        wait_days = max(0, int((now_ts - int(base_t)) // 86400)) if base_t else 0
        overdue = False
        overdue_reason = ""
        sev = d.get("severity") or ""
        if status != "已反馈" and base_t:
            if sev == "高" and wait_days >= TICKET_OVERDUE_HIGH_DAYS:
                overdue = True
                overdue_reason = "高严重度 · 已等待 %d 天未反馈（阈值 %d 天）" % (wait_days, TICKET_OVERDUE_HIGH_DAYS)
            elif sev == "中" and wait_days >= TICKET_OVERDUE_MEDIUM_DAYS:
                overdue = True
                overdue_reason = "中严重度 · 已等待 %d 天未反馈（阈值 %d 天）" % (wait_days, TICKET_OVERDUE_MEDIUM_DAYS)
        d["result_status"] = status
        d["wait_days"] = wait_days
        d["overdue"] = overdue
        d["overdue_reason"] = overdue_reason
        items.append(d)

    st = dict(db.q1(
        "SELECT COUNT(*) total, "
        "COALESCE(SUM(CASE WHEN r.severity='高' THEN 1 ELSE 0 END),0) high, "
        "COALESCE(SUM(CASE WHEN r.severity='中' THEN 1 ELSE 0 END),0) medium, "
        "COALESCE(SUM(CASE WHEN r.severity='低' THEN 1 ELSE 0 END),0) low, "
        "COALESCE(SUM(CASE WHEN COALESCE(NULLIF(TRIM(r.result_status),''),'待反馈')='已反馈' THEN 1 ELSE 0 END),0) feedback, "
        "COALESCE(SUM(CASE WHEN COALESCE(NULLIF(TRIM(r.result_status),''),'待反馈')<>'已反馈' THEN 1 ELSE 0 END),0) pending, "
        "COALESCE(SUM(CASE WHEN " + overdue_sql + " THEN 1 ELSE 0 END),0) overdue, "
        "COALESCE(SUM(CASE WHEN " + overdue_sql + " AND r.severity='高' THEN 1 ELSE 0 END),0) overdue_high, "
        "COALESCE(SUM(CASE WHEN " + overdue_sql + " AND r.severity='中' THEN 1 ELSE 0 END),0) overdue_medium, "
        "COUNT(DISTINCT r.customer_id) customers "
        + base_from + where,
        tuple(args),
    ) or {})
    # 按提出日期趋势：忽略时间筛选，点击柱子后其它日期仍保留，方便切换
    trend_where, trend_args, _ = _tickets_where(params, ignore_dates=True, now_ts=now_ts)
    day_rows = db.q(
        "SELECT strftime('%Y-%m-%d', COALESCE(r.submit_time, r.report_time, r.created_at, 0), 'unixepoch', '+8 hours') AS day, COUNT(*) AS n "
        + base_from + trend_where + " GROUP BY day ORDER BY day DESC",
        tuple(trend_args),
    )
    owners = [r["owner"] for r in db.q(
        "SELECT DISTINCT owner FROM customer WHERE owner IS NOT NULL AND TRIM(owner) <> '' ORDER BY owner COLLATE NOCASE")]
    regions = [r["region"] for r in db.q(
        "SELECT DISTINCT TRIM(region) AS region FROM customer WHERE region IS NOT NULL AND TRIM(region) <> '' ORDER BY region COLLATE NOCASE")]
    return {
        "items": items,
        "total": st.get("total") or 0,
        "stats": {
            "total": st.get("total") or 0,
            "high": st.get("high") or 0,
            "medium": st.get("medium") or 0,
            "low": st.get("low") or 0,
            "pending": st.get("pending") or 0,
            "feedback": st.get("feedback") or 0,
            "overdue": st.get("overdue") or 0,
            "overdue_high": st.get("overdue_high") or 0,
            "overdue_medium": st.get("overdue_medium") or 0,
            "customers": st.get("customers") or 0,
        },
        "by_day": [{"day": r["day"], "n": r["n"]} for r in day_rows if r["day"]],
        "filters": meta,
        "owners": owners,
        "regions": regions,
        "thresholds": {"high_days": TICKET_OVERDUE_HIGH_DAYS, "medium_days": TICKET_OVERDUE_MEDIUM_DAYS},
    }


# 同地区培训排期：每场建议集中触达的客户数
TRAINING_BATCH_SIZE = 4
_PRI_RANK = {"P0": 0, "P1": 1, "P2": 2}
_GRADE_RANK = {"S": 6, "A": 5, "B": 4, "C": 3, "K": 2, "D": 1}


def _training_customer_summary(c):
    needs = c.get("needs") or []
    needs.sort(key=lambda n: (_PRI_RANK.get(n.get("priority") or "", 2),
                              -(n.get("quote_time") or n.get("created_at") or 0),
                              -(n.get("id") or 0)))
    c["needs"] = needs
    c["need_count"] = len(needs)
    c["p0"] = sum(1 for n in needs if n.get("priority") == "P0")
    c["p1"] = sum(1 for n in needs if n.get("priority") == "P1")
    c["p2"] = sum(1 for n in needs if n.get("priority") not in ("P0", "P1"))
    return c


def _training_group_summary(region, customers_map, with_batches=True):
    customers = [_training_customer_summary(c) for c in customers_map.values()]
    customers.sort(key=lambda c: (-c["p0"], -c["p1"], -c["need_count"],
                                  -_GRADE_RANK.get((c.get("grade") or "").upper(), 0),
                                  c.get("customer_name") or ""))
    owners = []
    for c in customers:
        if c.get("owner") and c["owner"] not in owners:
            owners.append(c["owner"])
    out = {
        "region": region,
        "customer_count": len(customers),
        "need_count": sum(c["need_count"] for c in customers),
        "p0": sum(c["p0"] for c in customers),
        "p1": sum(c["p1"] for c in customers),
        "p2": sum(c["p2"] for c in customers),
        "owners": owners,
        "customers": customers if not with_batches else [],
    }
    if with_batches:
        batches = []
        for i in range(0, len(customers), TRAINING_BATCH_SIZE):
            chunk = customers[i:i + TRAINING_BATCH_SIZE]
            p0 = sum(c["p0"] for c in chunk)
            p1 = sum(c["p1"] for c in chunk)
            timing = "本周优先" if p0 else ("本周安排" if p1 else "下周安排")
            batches.append({
                "index": len(batches) + 1,
                "label": "第 %d 场" % (len(batches) + 1),
                "timing": timing,
                "customer_count": len(chunk),
                "need_count": sum(c["need_count"] for c in chunk),
                "p0": p0,
                "p1": p1,
                "customers": chunk,
            })
        out["batches"] = batches
        out["batch_count"] = len(batches)
    return out


def api_training_plan(params):
    """按客户地区聚合当前筛选范围内未解决的培训需求，生成同地区集中培训排期建议。"""
    where, args, meta = _requirements_where(params, force_kind="implementation")
    rows = db.q(
        "SELECT r.id, r.customer_id, r.title, r.priority, r.status, r.category, r.quote_time, r.created_at, "
        "r.evidence_message_id, cu.name AS customer_name, cu.grade AS grade, cu.stage AS stage, cu.owner AS owner, "
        "TRIM(COALESCE(cu.region,'')) AS customer_region "
        " FROM requirement r LEFT JOIN customer cu ON cu.id=r.customer_id "
        + where + " AND r.status NOT IN ('已解决','已忽略') "
        " ORDER BY CASE r.priority WHEN 'P0' THEN 0 WHEN 'P1' THEN 1 ELSE 2 END, "
        "COALESCE(r.quote_time, r.created_at, 0) DESC, r.id DESC",
        tuple(args),
    )
    named = {}
    missing = {}
    for row in rows:
        d = dict(row)
        region = (d.get("customer_region") or "").strip()
        key = re.sub(r"\s+", "", region).lower()
        bucket = named if key else missing
        gkey = key or "__none__"
        g = bucket.setdefault(gkey, {"region": region if key else "", "customers": {}, "labels": {}})
        if key:
            g["labels"][region] = g["labels"].get(region, 0) + 1
        cid = str(d.get("customer_id") or "")
        ckey = cid or ("unknown-" + str(d.get("id")))
        cust = g["customers"].setdefault(ckey, {
            "customer_id": cid,
            "customer_name": d.get("customer_name") or cid or "未知客户",
            "grade": d.get("grade") or "",
            "stage": d.get("stage") or "",
            "owner": d.get("owner") or "",
            "needs": [],
        })
        cust["needs"].append({
            "id": d.get("id"),
            "title": d.get("title") or "",
            "priority": d.get("priority") or "P2",
            "status": d.get("status") or "待确认",
            "category": d.get("category") or "",
            "quote_time": d.get("quote_time"),
            "created_at": d.get("created_at"),
            "evidence_message_id": d.get("evidence_message_id"),
        })

    groups = []
    for g in named.values():
        label = max(g["labels"].items(), key=lambda kv: (kv[1], len(kv[0])))[0] if g["labels"] else g["region"]
        groups.append(_training_group_summary(label, g["customers"], with_batches=True))
    groups.sort(key=lambda g: (-g["p0"], -g["p1"], -g["need_count"], -g["customer_count"], g["region"]))
    for i, g in enumerate(groups, 1):
        g["rank"] = i

    missing_customers = {}
    if missing:
        missing_customers = next(iter(missing.values()))["customers"]
    missing_summary = _training_group_summary("", missing_customers, with_batches=False)
    named_customers = sum(g["customer_count"] for g in groups)
    named_needs = sum(g["need_count"] for g in groups)
    return {
        "ok": True,
        "batch_size": TRAINING_BATCH_SIZE,
        "summary": {
            "region_count": len(groups),
            "customer_count": named_customers + missing_summary["customer_count"],
            "named_customer_count": named_customers,
            "need_count": named_needs + missing_summary["need_count"],
            "batch_count": sum(g["batch_count"] for g in groups),
            "missing_customer_count": missing_summary["customer_count"],
            "missing_need_count": missing_summary["need_count"],
        },
        "groups": groups,
        "missing": {
            "customer_count": missing_summary["customer_count"],
            "need_count": missing_summary["need_count"],
            "customers": missing_summary["customers"],
        },
        "filters": meta,
    }


def api_settings_get():
    # Windows 版：每次读取设置前自动识别并写回 wecom-agent / 企业微信数据目录，用户无需手工填写
    if sys.platform == "win32":
        try:
            wecom.auto_configure()
        except Exception:
            pass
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
        "has_amap_key": bool((s.get("amap_key") or "").strip()),
        "amap_key_masked": db.mask_key(s.get("amap_key") or ""),
        "providers": llm.PROVIDERS,
        "wecom": wecom_status(),
        "wecom_agent_dir": s.get("wecom_agent_dir") or "",
        "wecom_data_dir": s.get("wecom_data_dir") or "",
        "wecom_paths": wecom.resolved(),
        "platform": sys.platform,
        "packaged": "/contents/resources/" in wecom.binary_label().replace("\\", "/").lower(),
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
    if "wecom_data_dir" in body and body.get("wecom_manual"):
        # 设置页「保存手动目录」= 用户显式指定，后续不再被自动识别覆盖（检测数据源时的临时保存不算）
        s["wecom_data_dir_auto"] = False
    if isinstance(body.get("amap_key"), str) and body["amap_key"].strip():
        s["amap_key"] = body["amap_key"].strip()
    if body.get("clear_amap_key"):
        s["amap_key"] = ""
    db.save_settings(s)
    if "wecom_agent_dir" in body or "wecom_data_dir" in body:
        _DOCTOR_CACHE.update({"at": 0, "val": None})
    return api_settings_get()


def api_wecom_auto():
    """设置页「重新自动识别」：重新扫描并写回 wecom-agent / 企业微信数据目录（忽略旧的保存值）。"""
    if sys.platform == "win32":
        try:
            wecom.auto_configure(force=True)
        except Exception:
            pass
    _DOCTOR_CACHE.update({"at": 0, "val": None})
    return api_settings_get()


def api_wecom_test():
    """设置页「检测数据源」：macOS 真读一次 wecom-local 会话列表（暴露完全磁盘访问权限问题）；Windows 走 wecom-agent。"""
    r = wecom.test_connection()
    _DOCTOR_CACHE.update({"at": 0, "val": None})
    return r


def api_settings_models(body):
    """设置页「同步模型列表」：尽力向服务商 GET /models 拉取实时模型 ID，失败则回退内置常用列表。"""
    s = db.load_settings()
    pid = (body.get("provider") or s.get("provider") or "doubao").strip()
    meta = llm.provider_meta(pid)
    builtin = list(meta.get("models") or [])
    base = body.get("base_url") if body.get("base_url") is not None else (s.get("base_url") or meta.get("base_url") or "")
    base = (base or "").strip()
    if not base:
        base = (meta.get("base_url") or "").strip()
    key = str(body.get("api_key") or "").strip() or (s.get("api_key") or "").strip()
    if pid == "mock":
        return {"ok": True, "live": False, "models": ["mock"], "live_count": 0, "message": "演示模型无需同步"}
    if pid == "custom" and not base:
        return {"ok": False, "live": False, "models": builtin, "error": "自定义服务商请先填写 Base URL"}
    try:
        live = llm.list_models(base, key)
    except llm.LLMError as e:
        return {"ok": False, "live": False, "models": builtin, "error": str(e)}
    merged = []
    for m in list(live) + builtin:
        if m and m not in merged:
            merged.append(m)
    return {
        "ok": True,
        "live": True,
        "models": merged,
        "live_count": len(live),
        "message": "已从服务商同步 %d 个模型（已过滤非对话模型，内置常用模型保留在末尾）" % len(live),
    }


def api_onboarding_seen():
    """首次启动引导展示完成后写入本地设置，后续启动不再重复弹出。"""
    s = db.load_settings()
    s["onboarding_seen"] = True
    db.save_settings(s)
    return {"ok": True, "onboarding_seen": True}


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
        self.send_header("X-Content-Type-Options", "nosniff")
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
        raw = self.rfile.read(min(n, 12_000_000))
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def _serve_static(self, rel):
        rel = urllib.parse.unquote(rel).lstrip("/")
        if not rel:
            rel = "index.html"
        static_root = os.path.realpath(STATIC_DIR)
        full = os.path.realpath(os.path.join(static_root, rel))
        try:
            inside = os.path.commonpath([static_root, full]) == static_root
        except ValueError:
            inside = False
        if not inside or not os.path.isfile(full):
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
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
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

        # 仅接受来自本机地址的访问，防 DNS rebinding 把外部域名解析到 127.0.0.1 后读取数据
        host_header = (self.headers.get("Host") or "").strip()
        if host_header.startswith("["):
            hostname = host_header[1:host_header.find("]")].lower() if "]" in host_header else ""
        else:
            hostname = host_header.rsplit(":", 1)[0].lower()
        if hostname not in ("127.0.0.1", "localhost", "::1"):
            self._send_json({"error": "forbidden host"}, 403)
            return

        # 防止外部网页通过浏览器向本机 127.0.0.1 服务发起跨站写请求（如修改设置/关闭服务）
        if method in ("POST", "PATCH", "PUT"):
            origin = (self.headers.get("Origin") or "").strip()
            if origin:
                try:
                    host = (urllib.parse.urlparse(origin).hostname or "").lower()
                except Exception:
                    host = ""
                if host not in ("127.0.0.1", "localhost"):
                    self._send_json({"error": "forbidden origin"}, 403)
                    return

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
            if method == "GET" and path == "/api/update/check":
                force = str((params.get("force") or ["0"])[0]).lower() in ("1", "true", "yes")
                return self._send_json(api_update_check(force=force))
            if method == "GET" and path == "/api/dashboard":
                return self._send_json(api_dashboard(params))
            if method == "GET" and path == "/api/map/customers":
                return self._send_json(api_map_customers(params))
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
            if method == "POST" and path == "/api/customers/parse-table":
                res, err = api_parse_table(body)
                if err:
                    return self._send_json({"error": err}, 400)
                return self._send_json(res)
            if method == "GET" and path == "/api/customers/import-template.xlsx":
                raw = api_import_template_xlsx()
                fname = urllib.parse.quote("客户信息导入模板.xlsx")
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                self.send_header("Content-Disposition", "attachment; filename=\"import-template.xlsx\"; filename*=UTF-8\'\'" + fname)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                try:
                    self.wfile.write(raw)
                except BrokenPipeError:
                    pass
                return
            if method == "POST" and path == "/api/customers/import":
                res, err = api_customers_import(body)
                if err:
                    return self._send_json({"error": err}, 400)
                return self._send_json(res)
            if method == "GET" and path == "/api/training-plan":
                return self._send_json(api_training_plan(params))
            if method == "GET" and path == "/api/requirements":
                return self._send_json(api_requirements(params))
            if method == "GET" and path == "/api/tickets":
                return self._send_json(api_tickets(params))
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
                if method == "GET" and len(segs) == 4 and segs[3] == "acceptance-report":
                    row = db.q1("SELECT id, name FROM customer WHERE id=?", (cid,))
                    if not row:
                        return self._send_json({"error": "客户不存在"}, 404)
                    groups = [r["name"] for r in db.q(
                        "SELECT name FROM conversation WHERE customer_id=? AND TRIM(COALESCE(name,''))<>'' "
                        "ORDER BY COALESCE(last_message_time,0) DESC, conversation_id", (cid,))]
                    try:
                        raw = acceptance.build_report(row["id"], row["name"], groups)
                    except acceptance.TemplateError as e:
                        return self._send_json({"error": "生成验收单失败：%s" % str(e)[:200]}, 500)
                    fname = urllib.parse.quote(acceptance.filename(row["id"], row["name"]))
                    self.send_response(200)
                    self.send_header("Content-Type", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
                    self.send_header("Content-Disposition", "attachment; filename=\"acceptance-report.docx\"; filename*=UTF-8''" + fname)
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    try:
                        self.wfile.write(raw)
                    except BrokenPipeError:
                        pass
                    return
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
                        days = int(body.get("days") if body.get("days") not in (None, "") else 14)
                    except Exception:
                        return self._send_json({"error": "同步天数需要是 1~36500 的正整数"}, 400)
                    if days < 1 or days > 36500:
                        return self._send_json({"error": "同步天数需要是 1~36500 的正整数"}, 400)
                    try:
                        r = sync.sync_customer(cid, days=days)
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
                        if g not in ("", "S", "A", "B", "C", "K", "D"):
                            return self._send_json({"error": "等级只能是 S/A/B/C/K/D 或空"}, 400)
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
                        args.append(str(body["owner"] or "").strip()[:40])
                    addr_changed = False
                    region_changed = False
                    if "address" in body:
                        addr = _norm_address(body.get("address") or "")
                        if addr != (row["address"] or ""):
                            fields.append("address=?")
                            args.append(addr)
                            addr_changed = True
                    if "region" in body:
                        rg = re.sub(r"\s+", "", str(body["region"] or ""))[:60]
                        if rg != (row["region"] or ""):
                            fields.append("region=?")
                            args.append(rg)
                            region_changed = True
                    eff_address = addr if "address" in body else (row["address"] or "")
                    region_affects_geo = region_changed and not str(eff_address or "").strip()
                    if addr_changed or region_affects_geo:
                        # 地址变化，或没有详细地址时地区变化：地图定位缓存失效
                        fields.extend(_GEO_RESET_SQL)
                    if fields:
                        fields.append("updated_at=?")
                        args.append(db.now())
                        args.append(cid)
                        db.ex("UPDATE customer SET " + ",".join(fields) + " WHERE id=?", tuple(args))
                    row = db.q1(
                        "SELECT cu.*, (SELECT MAX(c.last_message_time) FROM conversation c WHERE c.customer_id=cu.id) AS last_active "
                        "FROM customer cu WHERE cu.id=?", (cid,))
                    return self._send_json(cust_json(row))

            # ------- 需求状态
            if method == "PATCH" and len(segs) == 3 and segs[0] == "api" and segs[1] == "requirements":
                rid = segs[2]
                st = str(body.get("status") or "").strip()
                if st not in ("待确认", "已确认", "已提单", "已解决", "已忽略"):
                    return self._send_json({"error": "状态不合法"}, 400)
                cur = db.ex("UPDATE requirement SET status=? WHERE id=?", (st, rid))
                if cur.rowcount == 0:
                    return self._send_json({"error": "需求不存在"}, 404)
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
                with _START_LOCK:
                    running = jobs.latest("sync")
                    if running and running.get("status") == "running":
                        return self._send_json({"job_id": running["id"], "running": True})
                    jid = jobs.create("sync", 0, "准备同步…")
                    threading.Thread(target=sync.run_sync_job, args=(jid, scope, analyze_after), daemon=True).start()
                return self._send_json({"job_id": jid})

            if method == "POST" and path == "/api/analyze":
                with _START_LOCK:
                    running = jobs.latest("analyze")
                    if running and running.get("status") == "running":
                        return self._send_json({"job_id": running["id"], "running": True})
                    ids = body.get("ids")
                    if ids:
                        if not isinstance(ids, list):
                            return self._send_json({"error": "ids 必须是客户ID数组"}, 400)
                        ids = [str(x) for x in ids][:200]
                    elif body.get("all"):
                        ids = analyze.select_targets(None)      # 所有有聊天记录的客户
                    else:
                        try:
                            limit = int(body.get("limit") if body.get("limit") not in (None, "") else 20)
                        except Exception:
                            return self._send_json({"error": "limit 必须是 1~500 的正整数"}, 400)
                        if limit < 1 or limit > 500:
                            return self._send_json({"error": "limit 必须是 1~500 的正整数"}, 400)
                        ids = analyze.select_targets(limit)
                    if not ids:
                        return self._send_json({"error": "没有可分析的客户：请先同步今日聊天记录"}, 400)
                    jid = jobs.create("analyze", len(ids), "准备分析…")
                    threading.Thread(target=analyze.run_analysis_job, args=(jid, ids), daemon=True).start()
                return self._send_json({"job_id": jid, "total": len(ids)})

            if method == "POST" and path == "/api/settings":
                return self._send_json(api_settings_save(body))
            if method == "POST" and path == "/api/settings/models":
                return self._send_json(api_settings_models(body))
            if method == "POST" and path == "/api/settings/test":
                return self._send_json(api_settings_test(body))
            if method == "POST" and path == "/api/onboarding/seen":
                return self._send_json(api_onboarding_seen())
            if method == "POST" and path == "/api/settings/test-wecom":
                return self._send_json(api_wecom_test())
            if method == "POST" and path == "/api/settings/auto-wecom":
                return self._send_json(api_wecom_auto())
            if method == "POST" and path == "/api/map/geocode":
                return self._send_json(api_map_geocode(body))
            if method == "POST" and path == "/api/map/test":
                return self._send_json(api_map_test(body))

            if method == "POST" and path == "/api/shutdown":
                threading.Thread(target=self._delayed_shutdown, daemon=True).start()
                return self._send_json({"ok": True, "message": "本地服务已关闭"})

            return self._send_json({"error": "not found", "path": path}, 404)
        except BadRequest as e:
            return self._send_json({"error": str(e)}, 400)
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

    def finish(self):
        try:
            super().finish()
        finally:
            db.close_thread()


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
    # Windows 版：启动即自动识别 wecom-agent 与企微数据目录并写回设置（零配置）
    if sys.platform == "win32":
        try:
            wecom.auto_configure()
        except Exception:
            pass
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
