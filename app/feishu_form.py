# -*- coding: utf-8 -*-
"""飞书需求单（提交用户反馈）预填辅助。

预填链接格式：<FORM_URL>?prefill_<字段名>=<URL 编码值>&...
注意：
- 字段名、选项、模块-落地页关联记录名必须与飞书表单逐字一致；
- 区域无法识别时默认「全球（无区域特性）」，竞品默认「无」，角色默认「其他」；
- 模块-落地页使用 app/module_pages.py 中全量 368 个真实记录名做白名单校验 / 模糊匹配。
"""
import difflib
import json
import re

import module_pages

FORM_URL = "https://lingxing.feishu.cn/share/base/form/shrcnOspSrrMvfCXnCH1pdmYWYd"
SUBMITTER = "领星小文"

ROLE_OPTIONS = ["老板", "财务", "运营", "仓管", "采购", "物流", "客服", "开发", "其他"]
COMPETITOR_OPTIONS = [
    "无", "积加", "赛狐", "速易特", "船长", "易仓", "马帮", "通途", "店小秘", "赛盒", "自研系统",
    "聚水潭", "数字酋长", "点金", "妙手", "旺店通", "ECPP", "H10", "upseller", "优麦云", "全卖通",
    "碧水潭", "美客多", "鲸汇", "shein", "千易", "4KMILES", "其他",
]
PLATFORM_OPTIONS = [
    "亚马逊", "Shopify", "Walmart", "MercadoLibre", "Temu", "TikTok", "SHEIN", "阿里国际", "AliExpress",
    "ShopLazza", "ShopLine", "UEESHOP", "eBay", "Wayfair", "Shopee", "SPOTTER", "Lazada", "OZON",
    "Rakuten", "LINE SHOPPING", "Coupang", "Cdiscount", "OTTO", "Kaufland", "Qoo10", "Wish", "Newegg",
    "Teapplix", "Mirakl", "Allegro", "自定义平台", "独立站", "新平台", "多平台",
]
REGION_OPTIONS = [
    "全球（无区域特性）", "北美", "欧洲", "拉美（墨西哥、巴西、智利）", "东南亚", "日韩",
    "中东（沙特、阿联酋）", "俄罗斯", "其他",
]
REGION_DEFAULT = "全球（无区域特性）"
QUICK_TYPE_OPTIONS = [
    "导出增加字段", "打印增加字段", "增加排序", "增加记忆选项", "增加默认值", "增加搜索项", "页面卡顿",
    "API接口新增查看字段", "增加页面已有字段筛选", "增加气泡提醒",
]
MODULE_PAGE_OPTIONS = list(module_pages.MODULE_PAGES)
MODULE_PAGE_DEFAULT = "全局-全局"
_JUNK_PAGE_WORDS = ("已弃用", "废弃", "勿选", "测试", "旧版", "停止更新")
# 给模型选择用的选项（剔除测试/废弃/待定记录），校验与表单预填仍使用全量 368 项
PROMPT_MODULE_PAGE_OPTIONS = [
    p for p in MODULE_PAGE_OPTIONS
    if p.strip() and not p.strip().endswith("-") and not any(k in p for k in _JUNK_PAGE_WORDS)
]

ROLE_MAP = {
    "老板": "老板", "创始人": "老板", "总经理": "老板", "ceo": "老板", "董事长": "老板",
    "财务负责人": "财务", "财务总监": "财务", "财务": "财务", "会计": "财务",
    "运营负责人": "运营", "运营总监": "运营", "运营": "运营",
    "供应链负责人": "采购", "采购负责人": "采购", "采购": "采购", "供应链": "采购",
    "物流负责人": "物流", "物流": "物流",
    "仓库管理员": "仓管", "仓管": "仓管", "仓库": "仓管",
    "客服": "客服",
    "it对接人": "开发", "it 对接人": "开发", "it": "开发", "技术负责人": "开发", "技术": "开发", "开发": "开发",
    "其他": "其他",
}

PLATFORM_MAP = {
    "amazon": "亚马逊", "亚马逊": "亚马逊",
    "shopify": "Shopify",
    "walmart": "Walmart", "沃尔玛": "Walmart",
    "mercadolibre": "MercadoLibre", "mercado libre": "MercadoLibre", "美客多": "MercadoLibre",
    "temu": "Temu",
    "tiktok shop": "TikTok", "tiktok": "TikTok",
    "shein": "SHEIN", "阿里国际": "阿里国际", "阿里国际站": "阿里国际",
    "aliexpress": "AliExpress", "速卖通": "AliExpress",
    "shoplazza": "ShopLazza", "shopline": "ShopLine", "ueeshop": "UEESHOP",
    "ebay": "eBay", "wayfair": "Wayfair", "shopee": "Shopee", "lazada": "Lazada",
    "ozon": "OZON", "rakuten": "Rakuten", "coupang": "Coupang", "wish": "Wish",
    "newegg": "Newegg", "allegro": "Allegro", "独立站": "独立站",
}

REGION_RULES = [
    ("北美", ["北美", "美国", "加拿大", "US", "USA", "CA"]),
    ("欧洲", ["欧洲", "英国", "德国", "法国", "意大利", "西班牙", "荷兰", "波兰", "瑞典", "EU"]),
    ("拉美（墨西哥、巴西、智利）", ["拉美", "墨西哥", "巴西", "智利", "MercadoLibre", "美客多"]),
    ("东南亚", ["东南亚", "新加坡", "泰国", "越南", "马来西亚", "印尼", "菲律宾", "Shopee", "Lazada"]),
    ("日韩", ["日韩", "日本", "韩国", "JP", "KR"]),
    ("中东（沙特、阿联酋）", ["中东", "沙特", "阿联酋", "迪拜", "阿联酋"]),
    ("俄罗斯", ["俄罗斯", "俄语", "OZON"]),
    ("全球（无区域特性）", ["全球", "全站点", "多站点"]),
]

BENEFIT_BY_CATEGORY = {
    "产品功能需求": "以便于提升工作效率，满足实际业务场景的需要。",
}


def _norm_key(s):
    s = str(s or "").strip().replace("－", "-").replace("—", "-").replace("–", "-").replace("_", "-")
    s = re.sub(r"\s+", "", s)
    return s.casefold()


_PAGE_BY_KEY = {_norm_key(p): p for p in MODULE_PAGE_OPTIONS}


def _pick_option(value, options, default=""):
    s = str(value or "").strip()
    if not s:
        return default
    if s in options:
        return s
    k = _norm_key(s)
    for o in options:
        if _norm_key(o) == k:
            return o
    return default


def normalize_role(value):
    s = str(value or "").strip()
    if not s:
        return "其他"
    if s in ROLE_OPTIONS:
        return s
    low = s.lower()
    for key in sorted(ROLE_MAP.keys(), key=len, reverse=True):
        if key in low:
            return ROLE_MAP[key]
    return "其他"


def normalize_competitor(value):
    s = str(value or "").strip()
    if not s:
        return "无"
    if s in COMPETITOR_OPTIONS:
        return s
    low = s.lower()
    for o in COMPETITOR_OPTIONS:
        if o != "无" and o.lower() in low:
            return o
    return "无"


def normalize_platform(value):
    s = str(value or "").strip()
    if not s:
        return ""
    if s in PLATFORM_OPTIONS:
        return s
    low = s.lower()
    for key in sorted(PLATFORM_MAP.keys(), key=len, reverse=True):
        if key in low:
            return PLATFORM_MAP[key]
    for o in PLATFORM_OPTIONS:
        if o.lower() in low:
            return o
    return ""


def normalize_quick_type(value):
    s = str(value or "").strip()
    if not s:
        return ""
    if s in QUICK_TYPE_OPTIONS:
        return s
    low = s.lower()
    for o in QUICK_TYPE_OPTIONS:
        if o.lower() in low or low in o.lower():
            return o
    return ""


def normalize_region(value):
    """区域：识别不到、跨多区域或非枚举值时默认「全球（无区域特性）」。"""
    s = str(value or "").strip()
    if not s:
        return REGION_DEFAULT
    if s in REGION_OPTIONS:
        return s
    k = _norm_key(s)
    for o in REGION_OPTIONS:
        if _norm_key(o) == k:
            return o
    opts = []
    for opt, kws in REGION_RULES:
        for kw in kws:
            if kw.lower() in s.lower():
                opts.append(opt)
                break
    uniq = list(dict.fromkeys(opts))
    if len(uniq) == 1:
        return uniq[0]
    return REGION_DEFAULT


def resolve_module_page(value, text=""):
    """按白名单精确 / 模糊匹配「模块-落地页」；匹配不到返回空字符串。"""
    v = str(value or "").strip()
    text = str(text or "")
    if v:
        if v in MODULE_PAGE_OPTIONS:
            return v
        k = _norm_key(v)
        if k in _PAGE_BY_KEY:
            return _PAGE_BY_KEY[k]
        # 模型常见输出：只给了落地页 / 模块名略有差异 / 带多余说明
        cands = [p for p in MODULE_PAGE_OPTIONS if p and (k == _norm_key(p) or k in _norm_key(p) or _norm_key(p) in k)]
        if len(cands) == 1:
            return cands[0]
        # 取出模块前缀（如「财务-利润表」里的 财务），候选只在同模块内找
        if "-" in v:
            mod = _norm_key(v.split("-", 1)[0])
            leaf = _norm_key(v.split("-", 1)[1])
            same_mod = [p for p in MODULE_PAGE_OPTIONS if _norm_key(p).startswith(mod + "-")]
            if leaf:
                leaf_hits = [p for p in same_mod if leaf and (leaf in _norm_key(p) or _norm_key(p).split("-", 1)[-1] in leaf)]
                if len(leaf_hits) == 1:
                    return leaf_hits[0]
                if leaf_hits:
                    cands = leaf_hits
                elif same_mod:
                    cands = same_mod
    else:
        cands = list(PROMPT_MODULE_PAGE_OPTIONS)

    # 用文本模糊打分：优先完整落地页子串、词块命中，再退到字符相似度
    query = (v + " " + text).strip()
    q_low = query.casefold()
    best, best_score = "", 0.0
    for p in cands:
        if not p:
            continue
        mod, _, leaf = p.partition("-")
        score = 0.0
        if leaf and len(leaf) >= 2:
            if leaf.casefold() in q_low:
                score += 3.0 + min(2.0, len(leaf) / 6.0)
            else:
                tokens = [t for t in re.split(r"[/、，,（）()\s·]+", leaf) if len(t) >= 2]
                hits = sum(1 for t in tokens if t.casefold() in q_low)
                if tokens:
                    score += 1.6 * hits / len(tokens)
                grams = {leaf[i:i + 2] for i in range(max(0, len(leaf) - 1))}
                if grams:
                    gh = sum(1 for g in grams if g in text)
                    score += 0.8 * gh / len(grams)
        if mod and len(mod) >= 2 and mod.casefold() in (v + " " + text).casefold():
            score += 0.5
        if v:
            score += 1.5 * difflib.SequenceMatcher(None, _norm_key(v), _norm_key(p)).ratio()
        if score > best_score:
            best_score, best = score, p
    if best and best_score >= 1.1:
        return best
    return ""


def normalize_module_page(value, text="", default=MODULE_PAGE_DEFAULT):
    return resolve_module_page(value, text) or default


def _jload(v, default):
    if isinstance(v, (list, dict)):
        return v
    if not v:
        return default
    try:
        return json.loads(v)
    except Exception:
        return default


def _map_role(raw):
    raw = (raw or "").strip()
    if not raw:
        return ""
    low = raw.lower()
    for key in sorted(ROLE_MAP.keys(), key=len, reverse=True):
        if key in low:
            return ROLE_MAP[key]
    return ""


def _infer_role(req, customer):
    """返回 (反馈角色选项, 描述里的身份称谓)。"""
    sender = str(req.get("quote_sender") or "").strip()
    kp = _jload(customer.get("kp"), []) or []
    matched_role = ""
    if sender and isinstance(kp, list):
        for p in kp:
            if not isinstance(p, dict):
                continue
            name = str(p.get("name") or "").strip()
            if name and (name == sender or name in sender or sender in name):
                matched_role = str(p.get("role") or "").strip()
                break
    role_from_kp = _map_role(matched_role)
    if role_from_kp:
        return role_from_kp, matched_role or role_from_kp
    role_from_sender = _map_role(sender)
    if role_from_sender:
        return role_from_sender, (matched_role or role_from_sender)
    return "其他", "客户方成员"


def _infer_platform(req, customer):
    plats = _jload(customer.get("platforms"), []) or []
    if isinstance(plats, str):
        plats = [plats]
    known = []
    for p in plats:
        opt = normalize_platform(p)
        if opt and opt not in known:
            known.append(opt)
    if len(known) == 1:
        return known[0]
    if len(known) > 1:
        return "多平台"
    text = " ".join(str(x or "") for x in (req.get("title"), req.get("detail"), req.get("quote")))
    opt = normalize_platform(text)
    return opt or ""


def _infer_region(customer):
    sites = str(customer.get("sites") or "").strip()
    if not sites:
        return REGION_DEFAULT
    opts = []
    for opt, kws in REGION_RULES:
        for kw in kws:
            if kw.lower() in sites.lower():
                opts.append(opt)
                break
    uniq = list(dict.fromkeys(opts))
    if len(uniq) == 1:
        return uniq[0]
    return REGION_DEFAULT


def _infer_module_page(req):
    text = " ".join(str(x or "") for x in (req.get("title"), req.get("detail"), req.get("quote")))
    raw = str(req.get("module_page") or "").strip()
    return normalize_module_page(raw, text)


def _build_description(req, role_desc, module_page):
    scene = "使用领星ERP" + ("「%s」" % module_page.replace("-", "·") if module_page else "")
    title = str(req.get("title") or "").strip()
    detail = str(req.get("detail") or "").strip().rstrip("。.；; ")
    if detail and detail not in title:
        if len(detail) > 150:
            detail = detail[:150].rstrip() + "…"
        detail_part = "（%s）" % detail
    else:
        detail_part = ""
    benefit = BENEFIT_BY_CATEGORY.get(str(req.get("category") or "").strip(), "以便于提升日常工作效率，减少人工操作。")
    desc = "作为%s，在%s场景下，想要%s%s，%s" % (role_desc, scene, title, detail_part, benefit)
    quote = str(req.get("quote") or "").strip()
    if quote:
        if len(quote) > 120:
            quote = quote[:120].rstrip() + "…"
        desc += "\n客户原话：“%s”" % quote
    return desc


def build_prefill(req, customer):
    """根据一条产品功能需求 + 客户信息生成飞书需求单预填字段。"""
    req = dict(req or {})
    customer = dict(customer or {})
    cid = str(customer.get("id") or req.get("customer_id") or "").strip()
    raw_role = str(req.get("feedback_role") or "").strip()
    if raw_role:
        role_opt = normalize_role(raw_role)
        _, kp_role = _infer_role(req, customer)
        role_desc = kp_role if kp_role in ROLE_OPTIONS or kp_role in ("财务负责人", "运营负责人", "供应链负责人", "IT对接人") else (
            role_opt if role_opt != "其他" else "客户方成员")
        if role_opt == "其他":
            role_desc = "客户方成员"
    else:
        role_opt, role_desc = _infer_role(req, customer)
        role_opt = normalize_role(role_opt)
    platform = normalize_platform(req.get("platform")) or _infer_platform(req, customer)
    region = normalize_region(req.get("region")) if req.get("region") else _infer_region(customer)
    module_page = _infer_module_page(req)
    competitor = normalize_competitor(req.get("competitor"))
    quick_type = normalize_quick_type(req.get("quick_type"))
    desc = str(req.get("feedback_desc") or "").strip()
    if not desc or "想要" not in desc:
        desc = _build_description(req, role_desc, module_page)

    fields = {
        "企业ID": cid if re.fullmatch(r"\d{6,10}", cid) else "",
        "模块-落地页": module_page,
        "反馈描述": desc,
        "反馈角色": role_opt,
        "已支持的竞品": competitor,
        "反馈平台": platform,
        "区域": region,
        "快速需求类型": quick_type,
        "提交人": SUBMITTER,
    }
    hints = {
        "企业ID": "关联记录：须与飞书表单中的企业ID记录名一致" if fields["企业ID"] else "非数字客户ID，无法预填，请到飞书表单手动选择",
        "模块-落地页": "关联记录：从 368 个模块-落地页中按需求内容匹配，未命中默认「全局-全局」，可手动改选",
        "反馈描述": "按「作为……，在……场景下，想要……，以便于……」模板生成，可自行修改",
        "反馈角色": "按提出人 / 群成员身份推断，默认其他，可调整",
        "已支持的竞品": "默认「无」，可调整",
        "反馈平台": "按客户平台 / 需求内容推断，未识别请手选" if platform else "未识别到客户平台，请手动选择",
        "区域": "按客户主要站点 / 需求内容推断，无法识别默认「全球（无区域特性）」",
        "快速需求类型": "按内容匹配，未识别不预填（选填）",
        "提交人": "默认提交人，可修改",
    }
    customer_public = {
        "id": cid,
        "name": customer.get("name") or "",
        "grade": customer.get("grade") or "",
        "platforms": _jload(customer.get("platforms"), []) or [],
        "sites": customer.get("sites") or "",
    }
    req_public = {
        "id": req.get("id"),
        "kind": req.get("kind") or "optimization",
        "title": req.get("title") or "",
        "category": req.get("category") or "",
        "status": req.get("status") or "",
        "quote": req.get("quote") or "",
        "quote_sender": req.get("quote_sender") or "",
        "quote_time": req.get("quote_time"),
        "evidence_message_id": req.get("evidence_message_id"),
        "module_page": req.get("module_page") or "",
        "region": req.get("region") or "",
        "feedback_role": req.get("feedback_role") or "",
        "platform": req.get("platform") or "",
        "competitor": req.get("competitor") or "",
        "quick_type": req.get("quick_type") or "",
    }
    return {
        "form_url": FORM_URL,
        "fields": fields,
        "auto": {k: bool(str(v or "").strip()) for k, v in fields.items()},
        "hints": hints,
        "options": {
            "反馈角色": ROLE_OPTIONS,
            "已支持的竞品": COMPETITOR_OPTIONS,
            "反馈平台": PLATFORM_OPTIONS,
            "区域": REGION_OPTIONS,
            "快速需求类型": QUICK_TYPE_OPTIONS,
            "模块-落地页": MODULE_PAGE_OPTIONS,
        },
        "customer": customer_public,
        "requirement": req_public,
    }
