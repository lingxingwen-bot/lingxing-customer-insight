# -*- coding: utf-8 -*-
"""客户地址地理编码：离线省/市/区县中心点近似解析 + 可选高德 Web 服务精准解析。

- 未配置高德 Key 时：按详细地址（没有详细地址时退回客户地区）里的省/市/区县名称，
  匹配内置行政区划中心点（app/geo_cn.py），定位到区县级或市级（近似）。
- 配置高德 Web 服务 Key 后：可调用高德地理编码接口，把地址解析到街道/门牌（精准）。
  解析结果与来源地址写入 customer 表缓存（geo_src 记录解析时的地址文本，地址修改后自动失效）。
"""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import db
import geo_cn
import jobs

AMAP_GEOCODE_URL = "https://restapi.amap.com/v3/geocode/geo"
GEOCODE_INTERVAL = 0.18  # 秒，控制高德 Web 服务调用频率（个人 Key 通常 3~5 QPS）


class GeocodeError(Exception):
    def __init__(self, message, fatal=False):
        super().__init__(message)
        self.fatal = fatal


# ------------------------------------------------------------------ 离线解析

_CITY_LIST = geo_cn.CITIES
_DISTRICTS = geo_cn.DISTRICTS
_CITY_FULL = {c[0]: i for i, c in enumerate(_CITY_LIST)}
_CITY_SHORT = {}
for _i, _c in enumerate(_CITY_LIST):
    _CITY_SHORT.setdefault(_c[1], []).append(_i)
_CITY_DIST_FULL = []
_CITY_DIST_SHORT = []
for _i, _dl in enumerate(_DISTRICTS):
    _full, _short = {}, {}
    for _d in _dl:
        _full.setdefault(_d[0], []).append(_d)
        if len(_d[1]) >= 2:
            _short.setdefault(_d[1], []).append(_d)
    _CITY_DIST_FULL.append(_full)
    _CITY_DIST_SHORT.append(_short)
_DIST_FULL_GLOBAL = {}
for _i, _dl in enumerate(_DISTRICTS):
    for _d in _dl:
        _DIST_FULL_GLOBAL.setdefault(_d[0], []).append((_i, _d))
_PROV_FULL = {p[0]: p for p in geo_cn.PROVINCES}
_PROV_SHORT = {}
for _p in geo_cn.PROVINCES:
    _PROV_SHORT.setdefault(_p[1], []).append(_p)


def _clean(text):
    return re.sub(r"\s+", "", str(text or ""))


def _city_hit(norm):
    """优先完整城市名（深圳市），其次唯一城市简称（深圳）。返回 (城市下标, 命中片段) 或 None。"""
    best = None
    for name, idx in _CITY_FULL.items():
        pos = norm.find(name)
        if pos >= 0:
            cand = (len(name), -pos, idx, name)
            if best is None or cand > best:
                best = cand
    if best:
        return best[2], best[3]
    # 简称唯一；若命中位置就是地址开头的省名（如「海南省…」匹配到海南藏族自治州简称），跳过
    best = None
    for short, idxs in _CITY_SHORT.items():
        if len(short) < 2:
            continue
        pos = norm.find(short)
        if pos < 0:
            continue
        # 简称后面紧跟「区」时，它是市辖区名的一部分（如 朝阳区），不能当成朝阳市
        end = pos + len(short)
        if end < len(norm) and norm[end] == "区":
            continue
        if pos == 0 and any(norm.startswith(p[0]) or norm.startswith(p[1] + "省") or norm.startswith(p[1] + "市")
                            for p in geo_cn.PROVINCES if p[1] == short):
            continue
        for idx in idxs:
            cand = (len(short), -pos, idx, short)
            if best is None or cand > best:
                best = cand
    return (best[2], best[3]) if best else None


def _district_hit(city_idx, norm):
    """在城市范围内匹配区县：先完整名，再唯一简称（如 深圳 + 宝安 → 宝安区）。"""
    full = _CITY_DIST_FULL[city_idx]
    best = None
    for name, items in full.items():
        pos = norm.find(name)
        if pos >= 0:
            cand = (len(name), -pos, items[0])
            if best is None or cand > best:
                best = cand
    if best:
        return best[2]
    short = _CITY_DIST_SHORT[city_idx]
    best = None
    for name, items in short.items():
        if len(items) != 1:
            continue
        pos = norm.find(name)
        if pos >= 0:
            cand = (len(name), -pos, items[0])
            if best is None or cand > best:
                best = cand
    return best[2] if best else None


def resolve_offline(text):
    """离线解析地址文本 → dict(lng, lat, level, label, city, district, province) 或 None。"""
    norm = _clean(text)
    if not norm:
        return None
    # 1) 城市（完整名 / 唯一简称）+ 该城市下的区县
    hit = _city_hit(norm)
    if hit:
        ci, _frag = hit
        city = _CITY_LIST[ci]
        d = _district_hit(ci, norm)
        if d:
            return {
                "lng": d[2], "lat": d[3], "level": "district",
                "label": city[0] + d[0], "city": city[0], "district": d[0],
                "province": city[2], "city_adcode": city[5],
            }
        return {
            "lng": city[3], "lat": city[4], "level": "city",
            "label": city[0], "city": city[0], "district": "",
            "province": city[2], "city_adcode": city[5],
        }
    # 2) 没有城市上下文时，仅接受全国唯一的区县完整名（如「宝安区新安街道」）
    hits = []
    for name, items in _DIST_FULL_GLOBAL.items():
        if name in norm:
            for ci, d in items:
                hits.append((len(name), name, ci, d))
    if hits:
        hits.sort(key=lambda x: (-x[0], x[1]))
        top = [h for h in hits if h[0] == hits[0][0]]
        # 同名区县（如 朝阳区 北京/长春）无法判断时宁可不错标，交给高德 Key 精准解析
        if len(top) == 1:
            _, _name, ci, d = top[0]
            city = _CITY_LIST[ci]
            return {
                "lng": d[2], "lat": d[3], "level": "district",
                "label": city[0] + d[0], "city": city[0], "district": d[0],
                "province": city[2], "city_adcode": city[5],
            }
    # 3) 省级完整名 / 唯一简称
    for name, p in _PROV_FULL.items():
        if name in norm:
            return {"lng": p[2], "lat": p[3], "level": "province", "label": p[0],
                    "city": "", "district": "", "province": p[0], "city_adcode": ""}
    for short, items in _PROV_SHORT.items():
        if len(short) >= 2 and short in norm and len(items) == 1:
            p = items[0]
            return {"lng": p[2], "lat": p[3], "level": "province", "label": p[0],
                    "city": "", "district": "", "province": p[0], "city_adcode": ""}
    return None


# ------------------------------------------------------------------ 高德精准解析

_AMAP_ERR = {
    "INVALID_USER_KEY": "高德 Key 无效或已删除，请检查 Key 是否完整",
    "INVALID_USER_SCODE": "高德 Key 未通过安全校验，请确认创建时服务平台选择「Web 服务」",
    "INVALID_USER_IP": "当前 IP 不在该高德 Key 的白名单内",
    "USERKEY_PLAT_NOMATCH": "该高德 Key 不是「Web 服务」类型，请在高德开放平台重新创建 Web 服务 Key",
    "DAILY_QUERY_OVER_LIMIT": "高德 Key 今日调用量已达上限，请明天再试或更换 Key",
    "OVER_LIMIT": "高德 Key 调用频率超限，请稍后重试",
    "USER_DAILY_QUERY_OVER_LIMIT": "高德 Key 今日调用量已达上限",
    "INSUFFICIENT_PRIVILEGES": "该高德 Key 暂无地理编码权限",
    "SERVICE_NOT_AVAILABLE": "高德地理编码服务暂时不可用，请稍后重试",
}
_FATAL_INFOCODES = set(_AMAP_ERR.keys())


def _http_get_json(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "LingxingCustomerInsight/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _plain(v):
    if isinstance(v, list):
        return ""
    return str(v or "").strip()


def amap_geocode(address, key, city_hint=""):
    """调用高德 Web 服务地理编码接口，返回定位 dict；失败抛 GeocodeError。"""
    address = str(address or "").strip()
    key = str(key or "").strip()
    if not address:
        raise GeocodeError("地址为空")
    if not key:
        raise GeocodeError("尚未配置高德 Web 服务 Key", fatal=True)
    params = {"key": key, "address": address, "output": "JSON"}
    if city_hint:
        params["city"] = city_hint
        params["citylimit"] = "false"
    url = AMAP_GEOCODE_URL + "?" + urllib.parse.urlencode(params)
    try:
        data = _http_get_json(url)
    except GeocodeError:
        raise
    except urllib.error.HTTPError as e:
        raise GeocodeError("高德接口请求失败（HTTP %s），请检查网络" % e.code)
    except urllib.error.URLError:
        raise GeocodeError("无法连接高德接口，请检查本机网络或防火墙")
    except TimeoutError:
        raise GeocodeError("高德接口请求超时，请稍后重试")
    except Exception:
        raise GeocodeError("高德接口返回内容异常，请稍后重试")
    if str(data.get("status")) != "1":
        info = str(data.get("info") or "")
        code = str(data.get("infocode") or "")
        msg = _AMAP_ERR.get(info) or _AMAP_ERR.get(code) or ("高德接口返回错误：%s（%s）" % (info or "未知错误", code or "-"))
        raise GeocodeError(msg, fatal=(info in _FATAL_INFOCODES or code in _FATAL_INFOCODES))
    geos = data.get("geocodes") or []
    if not geos:
        raise GeocodeError("高德未找到该地址")
    g = geos[0] or {}
    loc = str(g.get("location") or "")
    try:
        lng, lat = [float(x) for x in loc.split(",", 1)]
    except Exception:
        raise GeocodeError("高德返回的经纬度无法解析")
    prov = _plain(g.get("province"))
    city = _plain(g.get("city")) or prov
    district = _plain(g.get("district"))
    label = str(g.get("formatted_address") or address).strip()
    return {
        "lng": round(lng, 6), "lat": round(lat, 6), "level": "amap",
        "label": label[:160], "city": city, "district": district,
        "province": prov, "adcode": _plain(g.get("adcode")), "raw_level": _plain(g.get("level")),
    }


def test_key(key, address="深圳市宝安区人民政府"):
    try:
        g = amap_geocode(address, key)
        return {"ok": True, "address": g["label"], "lng": g["lng"], "lat": g["lat"],
                "level": g.get("raw_level") or g["level"], "message": "高德 Key 可用，已解析「%s」" % g["label"]}
    except GeocodeError as e:
        return {"ok": False, "error": str(e)}


# ------------------------------------------------------------------ 数据库缓存 + 后台任务

GEO_UPDATE_SQL = (
    "lat=?, lng=?, geo_level=?, geo_label=?, geo_city=?, geo_district=?, geo_src=?, geo_at=?"
)
RESET_GEO_SQL = "lat=NULL, lng=NULL, geo_level='', geo_label='', geo_city='', geo_district='', geo_src='', geo_at=NULL"


def source_text(row):
    r = dict(row)
    return (str(r.get("address") or "").strip() or str(r.get("region") or "").strip())


def _apply_geo(cid, g, source):
    db.ex("UPDATE customer SET " + GEO_UPDATE_SQL + " WHERE id=?",
          (g["lat"], g["lng"], g["level"], g.get("label") or source,
           g.get("city") or "", g.get("district") or "", source, db.now(), cid))


def ensure_customer_geo(row):
    """返回带 geo 字段的 dict：latest 精准结果优先；否则离线解析并写回缓存。"""
    d = dict(row)
    src = source_text(d)
    if not src:
        d["_geo_none"] = True
        return d
    if d.get("geo_src") == src and d.get("geo_level") and d.get("lat") is not None and d.get("lng") is not None:
        return d
    if d.get("geo_src") == src and not d.get("geo_level"):
        return d  # 已尝试过离线解析但未识别，等高德 Key 精准解析
    g = resolve_offline(src)
    if g:
        _apply_geo(d["id"], g, src)
        d.update({"lat": g["lat"], "lng": g["lng"], "geo_level": g["level"],
                  "geo_label": g["label"], "geo_city": g["city"], "geo_district": g["district"],
                  "geo_src": src, "geo_at": db.now()})
    else:
        db.ex("UPDATE customer SET " + GEO_UPDATE_SQL + " WHERE id=?",
              (None, None, "", "", "", "", src, db.now(), d["id"]))
        d.update({"lat": None, "lng": None, "geo_level": "", "geo_label": "",
                  "geo_city": "", "geo_district": "", "geo_src": src})
    return d


def list_targets(force=False, ids=None):
    rows = db.q("SELECT id, name, address, region, lat, lng, geo_level, geo_src FROM customer ORDER BY id")
    id_set = set(str(x) for x in ids) if ids is not None else None
    out = []
    for r in rows:
        d = dict(r)
        if id_set is not None and str(d["id"]) not in id_set:
            continue
        src = source_text(d)
        if not src:
            continue
        if not force and d.get("geo_level") == "amap" and d.get("geo_src") == src and d.get("lat") is not None:
            continue
        d["_src"] = src
        out.append(d)
    return out


def run_geocode_job(jid, ids=None, force=False):
    """后台任务：调用高德 Web 服务逐条解析客户地址（控制频率，失败继续）。"""
    settings = db.load_settings()
    key = (settings.get("amap_key") or "").strip()
    if not key:
        jobs.finish(jid, "failed", error="尚未配置高德 Web 服务 Key")
        return
    targets = list_targets(force=force, ids=ids)
    total = len(targets)
    jobs.update(jid, total=total, done=0, failed=0, detail="准备精准解析 %d 个客户地址…" % total)
    if not total:
        jobs.finish(jid, "done", {"done": 0, "failed": 0, "total": 0, "errors": []})
        return
    ok = fail = 0
    errs = []
    fatal = None
    for i, r in enumerate(targets):
        src = r["_src"]
        hint = (resolve_offline(src) or {}).get("city") or ""
        try:
            g = amap_geocode(src, key, hint)
            _apply_geo(r["id"], g, src)
            ok += 1
        except GeocodeError as e:
            if e.fatal:
                fatal = str(e)
                break
            fail += 1
            if len(errs) < 12:
                errs.append("%s：%s" % (r["id"], str(e)))
        jobs.update(jid, done=ok + fail, failed=fail,
                    detail="正在解析客户地址 %d / %d（成功 %d · 失败 %d）" % (i + 1, total, ok, fail))
        if i < total - 1:
            time.sleep(max(0.0, float(GEOCODE_INTERVAL)))
    result = {"done": ok, "failed": fail, "total": total, "errors": errs}
    if fatal:
        jobs.finish(jid, "failed", result, error=fatal)
    else:
        jobs.finish(jid, "done", result)
