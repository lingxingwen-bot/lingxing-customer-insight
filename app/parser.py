# -*- coding: utf-8 -*-
"""群名解析：从企微群名识别客户 ID / 公司名 / 群类型，并合并同 ID 多群。"""
import re
import unicodedata

# 命中这些词才算「领星客户服务群」候选
GROUP_KEYWORDS = ("领星", "asinking")
# 内部群 / 非客户群，直接排除
EXCLUDE_KEYWORDS = ("领星内部", "内部群", "领星科技", "领星网络", "领星全员")

ID_RE = re.compile(r"(?<!\d)(\d{6,8})(?!\d)")

# 群名里要剥掉的修饰词（按长度优先匹配）
NOISE_WORDS = [
    "领星erp", "领星erp", "领星软件", "领星跨境", "领星云", "领星", "asinking",
    "亚马逊广告", "云报关", "金蝶", "erp", "跨境电商", "跨境",
    "服务群", "实施群", "项目群", "交付群", "对接群", "沟通群", "培训群", "售后群", "答疑群",
    "财务服务群", "财务群", "供应链群", "广告群", "服务", "客户群", "群",
]
# 群类型
KIND_RULES = [
    ("财务", "财务群"),
    ("供应链", "供应链群"), ("采购", "供应链群"), ("仓", "供应链群"), ("物流", "供应链群"),
    ("广告", "广告群"),
    ("报关", "关务群"), ("关务", "关务群"), ("退税", "关务群"),
    ("培训", "培训群"),
]

_SEP_RE = re.compile(r"[&＆\-—_×*·•,，、|｜/\\\s【】\[\]（）(){}<>《》\"'“”‘’#＃$＄@]+")
_NORM_RE = re.compile(r"[\s\-—_·•.。,，、&＆/\\]+")


def is_candidate(name: str) -> bool:
    if not name:
        return False
    n = name.strip()
    low = n.lower()
    for bad in EXCLUDE_KEYWORDS:
        if bad in n:
            return False
    return any(k in low for k in GROUP_KEYWORDS)


def normalize(text: str) -> str:
    """全角转半角、英文小写、去分隔符空格，用于比对。"""
    t = unicodedata.normalize("NFKC", text or "").lower()
    t = _NORM_RE.sub("", t)
    return t


def extract_id(name: str):
    m = ID_RE.search(name or "")
    return m.group(1) if m else None


def extract_company(name: str, cid: str = None) -> str:
    """去掉 ID、修饰词、分隔符后剩下的公司名。"""
    t = name or ""
    if cid:
        t = t.replace(cid, " ", 1)
    t = _SEP_RE.sub(" ", t)
    low_t = t.lower()
    for w in NOISE_WORDS:
        # 英文词用不区分大小写，中文按原样
        if w.isascii():
            t = re.sub(re.escape(w), " ", t, flags=re.I)
        else:
            t = t.replace(w, " ")
    t = _SEP_RE.sub(" ", t).strip()
    t = re.sub(r"\s+", " ", t)
    # 去掉纯数字 / 单字符残留
    parts = [p for p in t.split(" ") if p and not p.isdigit() and len(p) >= 2]
    if not parts:
        # 实在剥空了就退回原始群名
        return re.sub(r"\s+", " ", name or "").strip()
    return " ".join(parts)[:40]


def group_kind(name: str) -> str:
    for kw, kind in KIND_RULES:
        if kw in (name or ""):
            return kind
    return "服务群"


def full_match_len(name: str) -> int:
    """「完整写法」权重：带有限公司/科技/贸易/实业/电子等更完整。"""
    score = len(name or "")
    for w in ("有限公司", "科技", "贸易", "实业", "电子", "跨境", "电商", "供应链", "集团"):
        if w in (name or ""):
            score += 6
    return score


def parse_group(name: str, conversation_id: str = ""):
    """返回 dict：是否候选、客户ID、公司名、群类型、别名"""
    if not is_candidate(name):
        return None
    cid = extract_id(name)
    company = extract_company(name, cid)
    kind = group_kind(name)
    # 无 ID 的候选群：用 conversation_id 的哈希做临时 key，等待人工并入
    key = cid if cid else ("P-" + (conversation_id.split(":")[-1][-8:] if conversation_id else "unknown"))
    return {
        "customer_id": key,
        "has_id": bool(cid),
        "company": company,
        "kind": kind,
        "alias": company,
    }
