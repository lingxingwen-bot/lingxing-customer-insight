# -*- coding: utf-8 -*-
"""群成员缓存 + 客户侧 KP 角色推断。

角色识别按优先级综合三类线索：
1. 群昵称 / 姓名里的明确岗位词（如「王总」「李财务」「供应链-张」）；
2. 聊天内容（自我介绍、职责关键词、别人的称呼），本地规则兜底，不依赖大模型；
3. AI 分析时由模型根据上下文给出的 key_people 角色，写回 customer.kp 与 member 缓存。
"""
import re

import db
import wecom

ROLE_ORDER = ["老板", "财务负责人", "供应链负责人", "运营负责人", "IT 对接人"]
_NOISE_SENDERS = {"未知", "系统消息", "微信用户", "微信系统", "群助手", "消息助手", "撤回了一条消息"}

# 群昵称 / 姓名里的岗位词（英文词用边界，避免 Kitty 之类被误判成 IT）
ROLE_NAME_PATTERNS = [
    ("老板", re.compile(
        r"老板|总经理|创始人|董事长|法人|总裁|股东|公司负责人|企业负责人|"
        r"(?<![A-Za-z])CEO(?![A-Za-z])|"
        r"(?<![\u4e00-\u9fa5A-Za-z])[\u4e00-\u9fa5]{1,3}总(?![\u4e00-\u9fa5])", re.I)),
    ("财务负责人", re.compile(r"财务|会计|出纳|税务|成本核算|核算会计|(?<![A-Za-z])CFO(?![A-Za-z])", re.I)),
    ("供应链负责人", re.compile(
        r"供应链|采购|物流|仓储|仓库|仓管|关务|报关|船务|头程|(?<![A-Za-z])PMC(?![A-Za-z])", re.I)),
    ("运营负责人", re.compile(
        r"运营|店长|电商|亚马逊|Amazon|业务|销售|广告|推广|(?<![A-Za-z])listing(?![A-Za-z])", re.I)),
    ("IT 对接人", re.compile(
        r"(?<![A-Za-z])IT(?![A-Za-z])|信息部|信息化|技术(?:部|支持|对接|负责)?|系统管理员|网管|ERP\s*管理员", re.I)),
]

# 聊天内容里的职责关键词：{角色: [(正则, 权重), ...]}
ROLE_CONTENT_RULES = [
    ("财务负责人", [
        (r"财务", 3), (r"会计", 3), (r"出纳", 3), (r"(?<![A-Za-z])CFO(?![A-Za-z])", 3),
        (r"税务|报税|税率", 2), (r"对账", 2), (r"发票|开票", 2), (r"报销", 2),
        (r"凭证|记账|账务|调账", 2), (r"应收|应付|回款", 2), (r"费用单|费用管理", 2),
        (r"结算单|利润报表|成本核算|核算", 1.5), (r"付款|收款", 1),
        (r"利润|成本|费用|分摊|结算|余额", 0.5),
    ]),
    ("供应链负责人", [
        (r"供应链", 3), (r"供应商", 2), (r"采购单|采购订单|采购", 1.5),
        (r"仓储|仓管|仓库", 2), (r"入库单|出库单|调拨单|发货单", 1.5),
        (r"入库|出库|库存", 1), (r"调拨|盘点", 1.5), (r"头程|清关|报关|货代|船务", 2),
        (r"补货|备货|补货单", 1.5), (r"装箱|箱唛|料号|(?<![A-Za-z])BOM(?![A-Za-z])", 1.5),
        (r"物流", 1.5), (r"海外仓|退货|质检|生产", 1), (r"货件", 1),
        (r"(?<![A-Za-z])PMC(?![A-Za-z])", 2), (r"发货", 0.8),
        (r"SKU|sku", 0.5), (r"FBA", 0.5),
    ]),
    ("运营负责人", [
        (r"运营", 3), (r"广告|推广|投放", 1.5), (r"促销|秒杀|优惠券|折扣", 1.5),
        (r"listing|Listing", 1.5), (r"关键词|转化率|点击率|主图", 1.5),
        (r"(?<![A-Za-z])ACOS(?![A-Za-z])", 1.5), (r"站外|(?<![A-Za-z])Deal(?![A-Za-z])", 1.5),
        (r"review|差评", 1.5), (r"评论|销量|排名", 1), (r"上新|选品", 1),
        (r"店铺|站点", 0.8), (r"活动", 0.5), (r"业务|销售", 0.8),
    ]),
    ("IT 对接人", [
        (r"系统管理员|网管", 3), (r"接口|(?<![A-Za-z])API(?![A-Za-z])", 1.5),
        (r"系统对接|信息化|信息部", 2), (r"技术", 1.5),
        (r"对接", 0.5), (r"授权|账号|权限|登录", 0.3),
    ]),
]

# 明确的自我介绍，优先级高于普通词频
ROLE_SELF_PATTERNS = [
    ("老板", re.compile(
        r"(?:我|本人|这边)(?:是|就是|负责)(?:公司)?(?:的)?(?:老板|总经理|创始人|董事长|法人|股东|CEO|ceo|公司负责人)|我们公司(?:是|由)我")),
    ("财务负责人", re.compile(
        r"(?:我|本人|这边)(?:是|负责|做|管|干)(?:公司)?(?:的)?(?:财务|会计|出纳|CFO|税务|成本核算)|我们(?:这边)?(?:是|负责|做)(?:财务|会计)")),
    ("供应链负责人", re.compile(
        r"(?:我|本人|这边)(?:是|负责|做|管|干)(?:公司)?(?:的)?(?:供应链|采购|物流|仓库|仓储|仓管|PMC)|我们(?:这边)?(?:是|负责|做)(?:供应链|采购|物流|仓储)")),
    ("运营负责人", re.compile(
        r"(?:我|本人|这边)(?:是|负责|做|管|干)(?:公司)?(?:的)?(?:运营|广告|推广|电商运营|店铺)|我们(?:这边)?(?:是|负责|做)(?:运营|广告|推广)")),
    ("IT 对接人", re.compile(
        r"(?:我|本人|这边)(?:是|负责|做|管)(?:公司)?(?:的)?(?:IT|it|技术|系统管理员|信息部|信息化)|我是(?:做|搞)(?:IT|it|技术)的")),
]

_CONTENT_PATTERNS = [
    (role, [(re.compile(pat, re.I), w) for pat, w in rules]) for role, rules in ROLE_CONTENT_RULES
]


def infer_role(text):
    """根据群昵称 / 姓名判断岗位角色；无法判断返回「成员」。"""
    t = str(text or "")
    if not t.strip():
        return "成员"
    for role, pat in ROLE_NAME_PATTERNS:
        if pat.search(t):
            return role
    return "成员"


def normalize_role_label(value):
    """把模型 / 人工给出的角色文本归一到系统固定角色枚举。"""
    s = str(value or "").strip()
    if not s:
        return "成员"
    if s in ROLE_ORDER or s == "成员":
        return s
    low = s.lower()
    if any(k in s for k in ("老板", "总经理", "创始人", "董事长", "总裁", "法人", "股东", "决策人", "公司负责人", "企业负责人")) \
            or re.search(r"(?<![a-z])(ceo|boss)(?![a-z])", low):
        return "老板"
    if any(k in s for k in ("财务", "会计", "出纳", "税务", "成本核算")) or re.search(r"(?<![a-z])cfo(?![a-z])", low):
        return "财务负责人"
    if any(k in s for k in ("供应链", "采购", "物流", "仓储", "仓库", "仓管", "关务", "报关", "船务", "头程")) \
            or re.search(r"(?<![a-z])pmc(?![a-z])", low):
        return "供应链负责人"
    if any(k in s for k in ("运营", "广告", "推广", "电商", "店长", "销售", "业务", "市场")):
        return "运营负责人"
    if any(k in s for k in ("技术", "信息", "系统管理员", "网管", "信息化")) or re.search(r"(?<![a-z])it(?![a-z])", low):
        return "IT 对接人"
    return "成员"


def infer_role_from_texts(texts):
    """根据某位客户侧成员自己的聊天内容推断角色。

    保守策略：需要明显优势才给角色，判定不明确时保持「成员」，避免乱贴标签。
    """
    if not texts:
        return "成员"
    text = "\n".join(str(t or "") for t in texts)
    if not text.strip():
        return "成员"
    scores = {}
    for role, rules in _CONTENT_PATTERNS:
        total = 0.0
        for pat, w in rules:
            hits = len(pat.findall(text))
            if hits:
                total += w * min(hits, 3)
        scores[role] = total
    for role, pat in ROLE_SELF_PATTERNS:
        if pat.search(text):
            scores[role] = scores.get(role, 0.0) + 10.0
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], ROLE_ORDER.index(kv[0])))
    top_role, top = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    if top >= 8.0 and top >= second * 1.6 and (top - second) >= 4.0:
        return top_role
    return "成员"


def is_internal_member(name, display, real_name=""):
    t = (name or "") + (display or "") + (real_name or "")
    return "领星" in t or "ASINKING" in t.upper() or "asinking" in t.lower()


def _valid_name(display, name=""):
    """过滤脱敏昵称（**光），优先用可用昵称，其次用群名片/真实姓名。"""
    for v in (display, name):
        s = (v or "").strip()
        if s and not s.startswith("*") and not s.startswith("＊"):
            return s
    return ""


def _person_match(a, b):
    a = re.sub(r"\s+", " ", str(a or "")).strip()
    b = re.sub(r"\s+", " ", str(b or "")).strip()
    if not a or not b:
        return False
    if a == b:
        return True
    return len(a) >= 2 and len(b) >= 2 and (a in b or b in a)


def _persist_member_roles(cid, role_by_name):
    """把最终角色写回 member 缓存，后续同步/刷新不再退回「成员」。"""
    if not role_by_name:
        return
    rows = db.q(
        """SELECT m.conversation_id, m.name, m.display FROM member m
           JOIN conversation c ON c.conversation_id=m.conversation_id
           WHERE c.customer_id=? AND m.is_internal=0""", (cid,))
    for r in rows:
        disp = r["display"] or r["name"] or ""
        for pname, role in role_by_name.items():
            if role and role != "成员" and (_person_match(disp, pname) or _person_match(r["name"], pname)):
                db.ex(
                    "UPDATE member SET role=? WHERE conversation_id=? AND name=? AND display=? AND role<>?",
                    (role, r["conversation_id"], r["name"], r["display"], role),
                )
                break


def apply_kp_roles(cid, items, msgs=None):
    """合并 LLM 输出的 key_people 角色到 customer.kp / member 缓存。

    items: [{"name": "客户侧发言人", "role": "运营负责人"}]
    msgs: 可选，分析时的消息列表；只允许更新/补充聊天中出现过的客户侧成员，避免模型编造。
    """
    row = db.q1("SELECT kp FROM customer WHERE id=?", (cid,))
    if not isinstance(items, list):
        return db.jload((row or {"kp": "[]"})["kp"], [])
    kp = db.jload((row or {"kp": "[]"})["kp"], [])
    if not isinstance(kp, list):
        kp = []
    allowed = [str(p.get("name") or "").strip() for p in kp if isinstance(p, dict) and p.get("name")]
    if msgs is not None:
        for m in msgs:
            s = str((m["sender"] if hasattr(m, "keys") else "") or "").strip()
            if s and s not in _NOISE_SENDERS and not is_internal_member(s, s) and not s.startswith(("*", "＊")):
                allowed.append(s)
    updates = {}
    for it in items[:12]:
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "").strip()
        role = normalize_role_label(it.get("role"))
        if not name or role == "成员":
            continue
        # 名称必须能在现有 KP 或客户侧发言人里找到（允许昵称包含关系）
        matched = None
        for cand in allowed:
            if _person_match(name, cand):
                matched = cand
                break
        if not matched:
            continue
        # 群昵称里写死的岗位词可信度更高，不让模型覆盖反例（如「李财务」被改判运营）
        explicit = infer_role(matched)
        hit = None
        for p in kp:
            if isinstance(p, dict) and p.get("name") and _person_match(str(p["name"]), matched):
                hit = p
                break
        if hit:
            if explicit == "成员" or explicit == role:
                hit["role"] = role
                updates[str(hit["name"])] = role
        elif len(kp) < 8:
            kp.append({"name": matched, "role": role})
            updates[matched] = role
    if updates:
        db.ex("UPDATE customer SET kp=?, updated_at=? WHERE id=?", (db.jdump(kp), db.now(), cid))
        _persist_member_roles(cid, updates)
    return kp


def refresh_members(cid, force=False, best_effort=False, api=True):
    """拉取客户所有群的成员（有缓存则直接读缓存），并更新 customer.kp。

    api=True 时对没有成员缓存的群调用企微接口（分析 / 手动刷新时用）；
    api=False 时只读本地成员缓存 + 聊天发言人统计（同步聊天记录后快速更新 KP，不额外调企微）。
    角色识别顺序：群昵称/姓名中的岗位词 → 已有 member.role（含模型上次识别）→ 聊天内容规则。
    best_effort=True 时单个群拉取失败会跳过该群、继续处理其它群。
    """
    convs = db.q("SELECT conversation_id, name FROM conversation WHERE customer_id=?", (cid,))
    fetched = 0
    fail_convs = 0
    if api:
        for conv in convs:
            cached = db.q1("SELECT COUNT(*) c FROM member WHERE conversation_id=?", (conv["conversation_id"],))["c"]
            if cached and not force:
                continue
            try:
                data = wecom.members(conv["conversation_id"])
            except Exception:
                if best_effort:
                    fail_convs += 1
                    continue
                raise
            members = data.get("members") or []
            c = db.conn()
            c.execute("DELETE FROM member WHERE conversation_id=?", (conv["conversation_id"],))
            for m in members:
                name = (m.get("name") or "").strip()
                display = (m.get("display_name") or m.get("real_name") or name).strip()
                real_name = m.get("real_name") or ""
                internal = 1 if is_internal_member(name, display, real_name) else 0
                role = "领星" if internal else infer_role(" ".join([name, display, real_name]))
                c.execute(
                    "INSERT OR REPLACE INTO member(conversation_id, name, display, is_internal, role) VALUES(?,?,?,?,?)",
                    (conv["conversation_id"], name or display, display, internal, role),
                )
            c.execute("UPDATE conversation SET members=? WHERE conversation_id=?", (data.get("member_count") or len(members), conv["conversation_id"]))
            c.commit()
            fetched += 1

    rows = db.q(
        """SELECT m.display, m.name, m.role, COUNT(*) c FROM member m
           JOIN conversation c ON c.conversation_id = m.conversation_id
           WHERE c.customer_id=? AND m.is_internal=0 GROUP BY m.display, m.name, m.role""",
        (cid,),
    )
    # 成员表去重：同一个 display 只留一个角色，优先保留有角色信息的
    by_key = {}
    for r in rows:
        disp = _valid_name(r["display"], r["name"])
        if not disp:
            continue
        role = r["role"] or "成员"
        # 兼容旧缓存：之前按姓名误判成「成员」的，重新用昵称/姓名规则判定一次
        if role == "成员":
            role = infer_role(" ".join([r["name"] or "", r["display"] or ""]))
        cur = by_key.get(disp)
        if not cur or (cur["role"] == "成员" and role != "成员"):
            by_key[disp] = {"name": disp, "role": role, "msg_count": 0, "_texts": []}

    # 聊天发言人补充：不依赖成员接口，保证同步新消息后 KP 也能立即更新；并按发言活跃度排序
    msg_rows = db.q(
        """SELECT sender, text FROM message
           WHERE customer_id=? AND is_revoke=0 AND sender IS NOT NULL AND TRIM(sender)!=''
           ORDER BY send_time ASC, message_id ASC""",
        (cid,),
    )
    for r in msg_rows:
        sender = (r["sender"] or "").strip()
        if not sender or sender in _NOISE_SENDERS:
            continue
        if is_internal_member(sender, sender, ""):
            continue
        if sender.startswith("*") or sender.startswith("＊"):
            continue
        hit = None
        if sender in by_key:
            hit = by_key[sender]
        else:
            for k, p in by_key.items():
                if k and (k == sender or k in sender or sender in k):
                    hit = p
                    break
        if hit:
            hit["msg_count"] += 1
            if len(hit["_texts"]) < 300:
                t = (r["text"] or "").strip()
                if t:
                    hit["_texts"].append(t[:500])
            if hit["role"] == "成员":
                by_name_role = infer_role(sender)
                if by_name_role != "成员":
                    hit["role"] = by_name_role
        else:
            texts = [(r["text"] or "").strip()[:500]] if (r["text"] or "").strip() else []
            by_key[sender] = {"name": sender, "role": infer_role(sender), "msg_count": 1, "_texts": texts}

    # 聊天内容规则补全角色（仅对仍是「成员」且未在群昵称体现岗位的人）
    inferred = {}
    for p in by_key.values():
        if p["role"] == "成员" and p["_texts"]:
            role = infer_role_from_texts(p["_texts"])
            if role != "成员":
                p["role"] = role
                inferred[p["name"]] = role

    people = list(by_key.values())
    strong = [p for p in people if p["role"] in ROLE_ORDER]
    strong.sort(key=lambda p: (ROLE_ORDER.index(p["role"]), -p["msg_count"], p["name"]))
    active = [p for p in people if p["role"] not in ROLE_ORDER and p["msg_count"] > 0]
    active.sort(key=lambda p: (-p["msg_count"], p["name"]))
    inactive = [p for p in people if p["role"] not in ROLE_ORDER and p["msg_count"] <= 0]
    inactive.sort(key=lambda p: p["name"])

    if strong:
        chosen = strong[:6]
        if len(chosen) < 3:
            for p in active:
                if len(chosen) >= 3:
                    break
                if p["name"] not in {x["name"] for x in chosen}:
                    chosen.append(p)
    else:
        chosen = active[:3] or inactive[:3]
    kp = [{"name": p["name"], "role": p["role"]} for p in chosen if p.get("name")]

    if not kp:
        old = db.q1("SELECT kp FROM customer WHERE id=?", (cid,))
        old_kp = db.jload(old["kp"], []) if old else []
        # 没拿到新数据时不清空已有 KP（避免接口临时失败导致回退为空）
        if old_kp:
            return {"kp": old_kp, "member_count": len(people), "fetched_convs": fetched, "failed_convs": fail_convs}

    db.ex("UPDATE customer SET kp=?, updated_at=? WHERE id=?", (db.jdump(kp), db.now(), cid))
    _persist_member_roles(cid, {p["name"]: p["role"] for p in kp if p.get("role") and p["role"] != "成员"})
    return {"kp": kp, "member_count": len(people), "fetched_convs": fetched, "failed_convs": fail_convs,
            "role_updates": inferred}


def backfill_empty_kp(api=False, limit=None):
    """给已有聊天记录但 KP 为空的客户补齐 KP。api=False 时纯本地计算，不调用企微接口。"""
    sql = """SELECT cu.id FROM customer cu
             WHERE (cu.kp IS NULL OR cu.kp='' OR cu.kp='[]')
               AND EXISTS (SELECT 1 FROM message m WHERE m.customer_id=cu.id)
             ORDER BY cu.id"""
    if limit:
        sql += " LIMIT %d" % int(limit)
    ids = [r["id"] for r in db.q(sql)]
    updated = 0
    for cid in ids:
        try:
            r = refresh_members(cid, best_effort=True, api=api)
            if r.get("kp"):
                updated += 1
        except Exception:
            continue
    return {"candidates": len(ids), "updated": updated}


def backfill_kp_roles(api=False, limit=None):
    """给已有 KP 但角色还是「成员」的客户补全角色。

    只更新现有 KP 条目的角色，不增删 KP 名单；依据群昵称、member 缓存里已有的角色
    以及该成员自己的聊天内容推断。api=True 时先补拉缺失的群成员缓存。
    """
    sql = """SELECT id FROM customer
             WHERE (kp LIKE '%"role": "成员"%' OR kp LIKE '%"role":"成员"%')
             ORDER BY id"""
    if limit:
        sql += " LIMIT %d" % int(limit)
    ids = [r["id"] for r in db.q(sql)]
    updated = 0
    changed_roles = 0
    for cid in ids:
        try:
            row = db.q1("SELECT kp FROM customer WHERE id=?", (cid,))
            kp = db.jload((row or {"kp": "[]"})["kp"], [])
            if not isinstance(kp, list) or not kp:
                continue
            if api:
                # 需要补远端群成员缓存时，对没有缓存的群拉一次成员（不改 KP 名单）
                convs = db.q("SELECT conversation_id FROM conversation WHERE customer_id=?", (cid,))
                for conv in convs:
                    cached = db.q1("SELECT COUNT(*) c FROM member WHERE conversation_id=?", (conv["conversation_id"],))["c"]
                    if cached:
                        continue
                    try:
                        data = wecom.members(conv["conversation_id"])
                    except Exception:
                        continue
                    c = db.conn()
                    c.execute("DELETE FROM member WHERE conversation_id=?", (conv["conversation_id"],))
                    for m in data.get("members") or []:
                        name = (m.get("name") or "").strip()
                        display = (m.get("display_name") or m.get("real_name") or name).strip()
                        real_name = m.get("real_name") or ""
                        internal = 1 if is_internal_member(name, display, real_name) else 0
                        role = "领星" if internal else infer_role(" ".join([name, display, real_name]))
                        c.execute(
                            "INSERT OR REPLACE INTO member(conversation_id, name, display, is_internal, role) VALUES(?,?,?,?,?)",
                            (conv["conversation_id"], name or display, display, internal, role),
                        )
                    c.commit()
            # 该客户的成员缓存角色
            member_roles = {}
            for r in db.q(
                    """SELECT m.display, m.name, m.role FROM member m
                       JOIN conversation c ON c.conversation_id=m.conversation_id
                       WHERE c.customer_id=? AND m.is_internal=0""", (cid,)):
                disp = _valid_name(r["display"], r["name"])
                if disp and r["role"] and r["role"] != "成员":
                    member_roles[disp] = r["role"]
            msgs = db.q("SELECT sender, text FROM message WHERE customer_id=? AND is_revoke=0", (cid,))
            updates = {}
            for p in kp:
                if not isinstance(p, dict):
                    continue
                name = str(p.get("name") or "").strip()
                if not name or (p.get("role") and p.get("role") != "成员"):
                    continue
                role = infer_role(name)
                if role == "成员":
                    for disp, r in member_roles.items():
                        if _person_match(disp, name):
                            role = r
                            break
                if role == "成员":
                    texts = []
                    for m in msgs:
                        sender = (m["sender"] or "").strip()
                        if sender and (_person_match(sender, name) or _person_match(name, sender)):
                            t = (m["text"] or "").strip()
                            if t:
                                texts.append(t[:500])
                                if len(texts) >= 300:
                                    break
                    role = infer_role_from_texts(texts)
                if role and role != "成员":
                    p["role"] = role
                    updates[name] = role
                    changed_roles += 1
            if updates:
                db.ex("UPDATE customer SET kp=?, updated_at=? WHERE id=?", (db.jdump(kp), db.now(), cid))
                _persist_member_roles(cid, updates)
                updated += 1
        except Exception:
            continue
    return {"candidates": len(ids), "updated": updated, "roles": changed_roles}


def customer_members(cid):
    rows = db.q(
        """SELECT DISTINCT m.name, m.display, m.is_internal, m.role, m.conversation_id, c.name AS conv_name
           FROM member m JOIN conversation c ON c.conversation_id = m.conversation_id
           WHERE c.customer_id=? ORDER BY m.is_internal, m.role, m.display""",
        (cid,),
    )
    internal, external = [], []
    seen = set()
    for r in rows:
        key = (r["display"], r["is_internal"])
        if key in seen:
            continue
        seen.add(key)
        item = {"name": r["name"], "display": r["display"] or r["name"], "role": r["role"], "conversation": r["conv_name"]}
        (internal if r["is_internal"] else external).append(item)
    return {"internal": internal, "external": external}
