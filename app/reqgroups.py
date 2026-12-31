# -*- coding: utf-8 -*-
"""产品功能需求 · 相同 / 相似需求汇总（纯标准库、本地可解释算法）。

思路：
1. 只比较需求标题（标题已由模型归一为「模块/对象 + 能力」的短句），避免反馈描述里的
   套话造成误合并；
2. 标题去掉「支持 / 新增 / 增加 / 功能」等泛化词后，提取中文二元组与英文/数字词
   （SKU、ASIN、MCP、OpenAPI…），用 Dice 相似度 + 短标题包含度计算文本相似度；
3. 结合「模块-落地页」约束：顶级模块不同（如 采购 vs 财务）大幅降权，同一落地页略微加权，
   避免仅因为「批量导出」这类通用能力就跨模块合并；
4. 相似度达到阈值（默认 0.55）归入同一组；聚类时对已有多个成员的组要求平均相似度
   也达标，避免 A~B、B~C 但 A 与 C 无关的链式误合并。
"""
import re

DEFAULT_THRESHOLD = 0.55
_GENERIC_WORDS = (
    "功能需求", "新增一个", "增加一个", "支持", "新增", "增加", "添加", "实现",
    "希望", "需要", "可以", "能否", "能够", "优化", "功能", "需求", "页面", "界面",
    "一个", "进行",
)
_GENERIC_RE = re.compile("|".join(re.escape(w) for w in _GENERIC_WORDS))


def normalize_title(text):
    """标题归一：小写、去符号空格、去泛化词。"""
    s = (text or "").strip().lower()
    s = re.sub(r"[\s\W_]+", "", s)
    s = _GENERIC_RE.sub("", s)
    return s


def title_tokens(text):
    """中文二元组 + 连续英文/数字词集合。"""
    s = normalize_title(text)
    out = set(re.findall(r"[a-z0-9]+", s))
    zh = "".join(re.findall(r"[\u4e00-\u9fff]", s))
    if len(zh) == 1:
        out.add(zh)
    else:
        out.update(zh[i:i + 2] for i in range(max(0, len(zh) - 1)))
    return out


def _module_root(page):
    page = (page or "").strip()
    if not page:
        return ""
    return re.split(r"[-－—·/]", page, maxsplit=1)[0].strip().lower()


def _module_factor(ma, mb):
    ma = (ma or "").strip()
    mb = (mb or "").strip()
    if not ma or not mb:
        return 1.0
    if ma == mb:
        return 1.08
    if _module_root(ma) and _module_root(ma) == _module_root(mb):
        return 1.0
    return 0.25


def _text_similarity(a, b):
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ta, tb = title_tokens(a), title_tokens(b)
    if not ta or not tb:
        return 0.0
    shared = ta & tb
    if len(shared) < 2:
        return 0.0
    dice = 2.0 * len(shared) / (len(ta) + len(tb))
    score = dice
    # 短标题完整包含于长标题：如「SKU支持空格」与「产品管理SKU支持空格字符」
    if min(len(ta), len(tb)) >= 4:
        score = max(score, 0.8 * len(shared) / min(len(ta), len(tb)))
    return score


def similarity(a, b):
    """两条需求（dict，含 title/module_page）的相似度 0~1。"""
    na = normalize_title(a.get("title"))
    nb = normalize_title(b.get("title"))
    if not na or not nb:
        return 0.0
    factor = _module_factor(a.get("module_page"), b.get("module_page"))
    if na == nb:
        return min(1.0, factor)
    return max(0.0, min(1.0, _text_similarity(na, nb) * factor))


def group_requirements(items, threshold=DEFAULT_THRESHOLD):
    """把需求按相同/相似聚合。返回 [[req, ...], ...]，组内与组间保持传入顺序。

    传入 items 通常已按「优先级 -> 产生时间倒序」排序，因此每组第一条是代表需求，
    以其标题作为汇总标题。
    """
    clusters = []
    for item in items:
        best = None
        best_key = None
        for idx, cl in enumerate(clusters):
            scores = [similarity(item, m) for m in cl]
            top = max(scores)
            if top < threshold:
                continue
            avg = sum(scores) / len(scores)
            # 超过 2 条后启用平均相似度护栏，避免链式误合并
            if len(cl) > 2 and avg < threshold * 0.65:
                continue
            key = (top, avg)
            if best_key is None or key > best_key:
                best_key = key
                best = idx
        if best is None:
            clusters.append([item])
        else:
            clusters[best].append(item)
    return clusters


def summarize_groups(groups):
    """看板统计口径：汇总主题数、合并组数、被合并条目数、减少的重复条目数。"""
    merged = [g for g in groups if len(g) > 1]
    return {
        "group_count": len(groups),
        "merged_groups": len(merged),
        "merged_items": sum(len(g) for g in merged),
        "duplicate_items": sum(len(g) - 1 for g in merged),
    }
