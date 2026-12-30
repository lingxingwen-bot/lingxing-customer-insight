# -*- coding: utf-8 -*-
"""飞书需求单（提交用户反馈）预填辅助。

预填链接格式：<FORM_URL>?prefill_<字段名>=<URL 编码值>&...
注意：
- 字段名必须与飞书表单逐字一致；
- 单选 / 关联记录字段的值必须与表单里的选项 / 记录名逐字一致，
  无法确认的值留空，由用户在弹窗中确认或到飞书表单手动选择，不强行猜测。
"""
import json
import re

FORM_URL = "https://lingxing.feishu.cn/share/base/form/shrcnOspSrrMvfCXnCH1pdmYWYd"
SUBMITTER = "黄嘉俊"

ROLE_OPTIONS = ["老板", "财务", "运营", "仓管", "采购", "物流", "客服", "开发", "其他"]
COMPETITOR_OPTIONS = ["无", "积加", "赛狐", "速易特", "船长", "易仓", "马帮", "通途", "店小秘", "赛盒", "自研系统", "聚水潭", "数字酋长"]
PLATFORM_OPTIONS = ["亚马逊", "Shopify", "Walmart", "MercadoLibre", "Temu", "TikTok", "SHEIN", "阿里国际", "AliExpress", "ShopLazza", "ShopLine", "UEESHOP", "eBay"]
REGION_OPTIONS = ["全球（无区域特性）", "北美", "欧洲", "拉美（墨西哥、巴西、智利）", "东南亚", "日韩", "中东（沙特、阿联酋）", "俄罗斯", "其他"]
QUICK_TYPE_OPTIONS = ["导出增加字段", "打印增加字段", "增加排序", "增加记忆选项", "增加默认值", "增加搜索项", "页面卡顿", "API接口新增查看字段", "增加页面已有字段筛选", "增加气泡提醒"]
# 已确认的「模块-落地页」关联记录名（按需补充）；其余留空由用户在弹窗 / 飞书表单中选择
MODULE_PAGE_OPTIONS = ["财务-利润报表"]

ROLE_MAP = {
    "老板": "老板", "创始人": "老板", "总经理": "老板", "ceo": "老板", "董事长": "老板",
    "财务负责人": "财务", "财务总监": "财务", "财务": "财务", "会计": "财务",
    "运营负责人": "运营", "运营总监": "运营", "运营": "运营",
    "供应链负责人": "采购", "采购负责人": "采购", "采购": "采购", "供应链": "采购",
    "物流负责人": "物流", "物流": "物流",
    "仓库管理员": "仓管", "仓管": "仓管", "仓库": "仓管",
    "客服": "客服",
    "it对接人": "开发", "it": "开发", "技术负责人": "开发", "技术": "开发", "开发": "开发",
    "其他": "其他",
}

PLATFORM_MAP = {
    "amazon": "亚马逊", "亚马逊": "亚马逊",
    "shopify": "Shopify",
    "walmart": "Walmart", "沃尔玛": "Walmart",
    "mercadolibre": "MercadoLibre", "mercadolibre": "MercadoLibre",
    "temu": "Temu", "tiktok shop": "TikTok", "tiktok": "TikTok",
    "shein": "SHEIN", "阿里国际": "阿里国际",
    "aliexpress": "AliExpress", "速卖通": "AliExpress",
    "shoplazza": "ShopLazza", "shopline": "ShopLine", "ueeshop": "UEESHOP",
    "ebay": "eBay",
}

REGION_RULES = [
    ("北美", ["北美", "美国", "加拿大"]),
    ("欧洲", ["欧洲", "英国", "德国", "法国", "意大利", "西班牙", "荷兰", "波兰", "瑞典"]),
    ("拉美（墨西哥、巴西、智利）", ["拉美", "墨西哥", "巴西", "智利"]),
    ("东南亚", ["东南亚", "新加坡", "泰国", "越南", "马来西亚", "印尼", "菲律宾"]),
    ("日韩", ["日韩", "日本", "韩国"]),
    ("中东（沙特、阿联酋）", ["中东", "沙特", "阿联酋", "迪拜"]),
    ("俄罗斯", ["俄罗斯", "俄语"]),
    ("全球（无区域特性）", ["全球", "全站点"]),
]

BENEFIT_BY_CATEGORY = {
    "Bug": "以便于尽快恢复正常的业务操作，避免影响日常使用。",
    "性能": "以便于提升页面加载与操作速度，减少等待时间。",
    "体验吐槽": "以便于降低操作成本，让日常使用更顺畅。",
    "功能缺失": "以便于提升工作效率，满足实际业务场景的需要。",
}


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
    for p in plats:
        key = str(p or "").strip().lower()
        if key in PLATFORM_MAP:
            return PLATFORM_MAP[key]
    text = " ".join(str(x or "") for x in (req.get("title"), req.get("detail"), req.get("quote"))).lower()
    for key in ("mercadolibre", "tiktok", "shopify", "walmart", "沃尔玛", "amazon", "亚马逊", "temu", "ebay", "shein", "阿里国际", "aliexpress", "速卖通", "shoplazza", "shopline", "ueeshop"):
        if key in text:
            return PLATFORM_MAP.get(key, "")
    return ""


def _infer_region(customer):
    sites = str(customer.get("sites") or "").strip()
    if not sites:
        return ""
    hits = []
    for opt, kws in REGION_RULES:
        pos = None
        for kw in kws:
            i = sites.find(kw)
            if i >= 0 and (pos is None or i < pos):
                pos = i
        if pos is not None:
            hits.append((pos, opt))
    # 只命中一个区域时预填；同时涉及多个区域时不强行猜，留给用户手选
    opts = {opt for _, opt in hits}
    if len(opts) == 1:
        return hits[0][1]
    return ""


def _infer_module_page(req):
    text = " ".join(str(x or "") for x in (req.get("title"), req.get("detail"), req.get("quote")))
    if ("利润表" in text or ("利润" in text and "报表" in text)) and "财务-利润报表" in MODULE_PAGE_OPTIONS:
        return "财务-利润报表"
    return ""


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
    """根据一条产品优化需求 + 客户信息生成飞书需求单预填字段建议。"""
    req = dict(req or {})
    customer = dict(customer or {})
    cid = str(customer.get("id") or req.get("customer_id") or "").strip()
    role_opt, role_desc = _infer_role(req, customer)
    platform = _infer_platform(req, customer)
    region = _infer_region(customer)
    module_page = _infer_module_page(req)
    desc = _build_description(req, role_desc, module_page)

    fields = {
        "企业ID": cid if re.fullmatch(r"\d{6,10}", cid) else "",
        "模块-落地页": module_page,
        "反馈描述": desc,
        "反馈角色": role_opt,
        "已支持的竞品": "无",
        "反馈平台": platform,
        "区域": region,
        "快速需求类型": "",
        "提交人": SUBMITTER,
    }
    hints = {
        "企业ID": "关联记录：须与飞书表单中的企业ID记录名一致" if fields["企业ID"] else "非数字客户ID，无法预填，请到飞书表单手动选择",
        "模块-落地页": "关联记录：须与表单下拉中的记录名逐字一致（如 财务-利润报表），未命中请手动选择" if module_page else "关联记录名未确认，未预填；请在弹窗填好或到飞书表单手动选择",
        "反馈描述": "按「作为……，在……场景下，想要……，以便于……」模板生成，可自行修改",
        "反馈角色": "按提出人 / 群成员身份推断，可调整",
        "已支持的竞品": "默认「无」",
        "反馈平台": "按客户平台 / 需求内容推断，未识别请手选" if platform else "未识别到客户平台，请手动选择",
        "区域": "按客户主要站点推断，多区域或未识别请手选" if region else "未识别到明确区域，请手动选择",
        "快速需求类型": "选填，不预填",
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
