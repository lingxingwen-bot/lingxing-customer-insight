# -*- coding: utf-8 -*-
"""LLM 分析：实施需求 / 产品优化需求 / 竞品信号 / 客户情绪 / 健康分。

支持并发（ThreadPoolExecutor），每个客户一次 LLM 调用；mock 模式不触网，用规则生成演示结果。
"""
import concurrent.futures
import datetime
import json
import re
import time
import traceback

import db
import jobs
import llm
import members

TZ = datetime.timezone(datetime.timedelta(hours=8))

IMPL_CATS = ["数据初始化", "基础配置", "流程搭建", "培训赋能", "系统对接", "权限报表"]
OPT_CATS = ["功能缺失", "Bug", "体验吐槽", "性能"]

COMPETITORS = ["店小秘", "马帮", "通途", "易仓", "积加", "赛狐", "领星", "跨境卫士", "船长BI", "Sellfox", "数字酋长", "芒果店长"]
NEG_WORDS = ["投诉", "垃圾", "太差", "受不了", "退费", "退款", "换系统", "失望", "不满意", "太慢", "难用", "麻烦死", "气死", "差评"]
ASK_WORDS = ["怎么", "如何", "能不能", "可以帮", "帮我", "培训", "导入", "配置", "授权", "对接", "设置", "创建", "同步", "开通", "加一下", "拉一下"]
BUG_WORDS = ["报错", "bug", "Bug", "BUG", "不行", "没反应", "同步不了", "打不开", "丢失", "对不上", "错误"]

SYSTEM_PROMPT = """你是领星ERP实施顾问团队的客户洞察分析助手。根据企业客户在企微服务群的聊天记录，抽取实施需求、产品优化需求、竞品信号、客户情绪和业务画像。严格按指定 JSON 输出，只输出 JSON，不要 markdown 或解释。

判定原则：
1. 只依据聊天记录，不编造、不推测；没有就返回空数组或空字符串。
2. 每条需求/竞品必须带 quote（原文摘录≤40字）、quote_sender、quote_time、confidence（0~1）。
3. kind 区分：
   - implementation（实施需求）= 需要实施顾问/客服后续实际投入动作，且聊天中有明确请求、约定或待办：数据初始化、基础配置、流程搭建、培训赋能、系统对接、权限报表。
   - optimization（产品优化需求）= 客户对领星ERP产品本身的不满或建议：功能缺失、Bug、体验吐槽、性能。
4. 实施需求从严（宁缺毋滥）：单次问入口/怎么点/字段含义/怎么导出且已解答的答疑、规则确认、寒暄催进度、报价续费充值、产品功能咨询，都不算 implementation。
5. 故障/报错类（订单下单报错、审核不通过、同步失败、授权失效/被停用、权限不足、数据对不上、页面报错、功能无法使用、操作失败）绝不算培训需求；疑似产品缺陷归 optimization/Bug，其他只有确需顾问执行配置/开通/对接动作时才可记 implementation。
6. 培训赋能（培训需求）仅当综合上下文确认「客户某板块基础操作熟练度确实低，需要安排培训/带教」才生成，必须有明确证据：客户不会/不懂/不熟悉/没学过；连最基础操作都不会或做错（如不会创建 SKU、不会走基础发货流程、不会创建采购单/入库单/调拨单、不会基础订单/库存盘点）；新员工/新团队/新开站点未培训；同一板块短期多次反复问基础操作；客户主动要求培训/带教。反例（不要生成）：单次问入口/按钮/字段/导出、客服已解决的单个操作问题、报错/故障、预约会议/日常答疑。权限未开/账号未授权/入口找不到/界面与教程不一致属于权限或配置问题，不算培训。培训证据必须能在聊天原话（quote）里直接看到；只有模型转述的不算。生成时 title 写「板块+基础能力」（如「发货流程基础培训」「SKU 创建培训」），detail 写「板块+哪种基础操作/流程不会+上下文依据」；证据不足就不输出。
7. priority：P0=阻塞业务/流失风险，P1=重要待办，P2=一般；竞品 level：1=随口提到，2=对比/试用，3=已切部分业务，4=准备切换。
8. 不确定是否属于实施或培训需求时不输出。"""

SCHEMA_HINT = """请输出如下结构的 JSON：
{
  "summary": "30~60字概括该客户近期状态（进展、痛点、风险）",
  "profile": {"platforms": ["Amazon"], "logistics": ["FBA"], "modules": ["订单","库存"], "category": "如 3C/家居/服装，未知留空", "sites": "如 美国站/欧洲站，未知留空"},
  "requirements": [
    {"kind": "implementation 或 optimization", "category": "实施类：数据初始化|基础配置|流程搭建|培训赋能（仅板块级基础熟练度确实低，须满足提示词第6条）|系统对接|权限报表；优化类：功能缺失|Bug|体验吐槽|性能",
     "title": "不超过18字的标题（培训类须写板块+基础能力）", "detail": "一句话说明（培训类须写板块+基础操作不会+上下文依据）", "priority": "P0/P1/P2",
     "quote": "原文摘录", "quote_sender": "发言人", "quote_time": "2026-12-30 18:22", "confidence": 0.85}
  ],
  "competitors": [
    {"competitor": "竞品名", "level": 1, "quote": "原文摘录", "quote_sender": "发言人", "quote_time": "2026-12-30 18:22",
     "confidence": 0.8, "suggestion": "一句话建议动作"}
  ],
  "sentiment": {"index": 75, "neg_ratio": 0.1, "neg_topic": "负面话题，没有就空字符串", "quote": "负面原话，没有就空字符串"}
}"""

# 培训需求二次校验（兜底后处理）：避免把一次性答疑、故障排查、预约会议、权限/入口问题误判成培训需求
TRAIN_SIGNAL_RE = re.compile(r"不会|不懂|不熟悉|不熟|没学过|没培训|未培训|新人|新来的|新同事|新员工|新团队|新开站点|零基础|基础操作|基础流程|基础.{0,6}(流程|操作|发货|SKU|sku|创建|采购|订单|库存|入库|出库)|不太会|不会做|不会用|操作不熟|熟练度|带教|从没做过|做错|操作错误|多次询问|反复询问|多次问|反复问|系统学习|教我")
TRAIN_REQ_RE = re.compile(r"(安排|申请|预约|需要|希望|要求|想要|进行|组织|开展|提供|做).{0,16}培训|培训(需求|课程|计划|赋能)|培训一下|培训下|带教|教我|教一下|教下|教程")
TRAIN_STRONG_RE = re.compile(r"基础操作|基础流程|基础.{0,6}(流程|操作|发货|SKU|sku|创建|采购|订单|库存|入库|出库)|零基础|新人|新来的|新同事|新员工|新团队|新开站点|没学过|没培训|未培训|不熟悉|不熟|熟练度|带教|操作不熟|系统学习|从没做过|做错|操作错误|反复询问|多次询问|反复问|多次问|教一下|教我")
TRAIN_FAULT_RE = re.compile(r"报错|失败|异常|无法提交|审核不通过|同步不了|打不开|没反应|对不上|数据不对|丢失|权限不足|没有权限|被停用|失效|提单|bug", re.I)
TRAIN_PERM_RE = re.compile(r"权限|授权|找不到.{0,6}入口|入口.{0,6}找不到|未开通|暂无操作权限|界面与教程不一致")
TRAIN_DONE_RE = re.compile(r"已解答|已给出操作指引|已给出指引|客服已解答|已由客服解答|已解决|已回复")
TRAIN_LOOKUP_RE = re.compile(r"怎么操作|怎么弄|怎么设置|怎么用|怎么下载|怎么创建|怎么调|怎么导出|在哪里|在哪|如何")


def _training_need_ok(title, detail, quote, conf):
    q = quote or ""
    all_text = " ".join([title or "", detail or "", q])
    if conf < 0.55:
        return False
    req = TRAIN_REQ_RE.search(q)
    strong = TRAIN_STRONG_RE.search(q)
    if req or strong:
        evidence = True
    else:
        # 原话只有「不会/不懂」等弱信号时，必须是明确的板块基础/新人/反复询问上下文（且不是单次入口步骤提问）
        weak = re.search(r"不会|不懂|不熟|不熟悉", q)
        ctx = re.search(r"新人|新来的|新同事|新员工|新团队|新开站点|没学过|零基础|基础操作|基础流程|多次|反复", (detail or "") + " " + (title or ""))
        evidence = bool(weak and ctx and not TRAIN_LOOKUP_RE.search(q))
    if not evidence:
        return False
    # 故障/报错、权限/入口问题不算培训：除非原话有明确培训请求
    if (TRAIN_FAULT_RE.search(all_text) or TRAIN_PERM_RE.search(q)) and not req:
        return False
    # 已由客服解答/给出指引的单次咨询，不算培训
    if TRAIN_DONE_RE.search(all_text) and not re.search(r"安排|待|需要|希望|申请|预约", all_text):
        return False
    # 原话只是问入口/步骤的单次操作咨询，无明确培训请求/熟练度证据，不算培训
    if TRAIN_LOOKUP_RE.search(q) and not (req or strong):
        return False
    return True


# ---------------------------------------------------------------- prompt

def _fmt_ts(ts):
    try:
        return datetime.datetime.fromtimestamp(int(ts), TZ).strftime("%m-%d %H:%M")
    except Exception:
        return ""


def build_prompt(customer, convs, msgs, days=14):
    """构造 messages；msgs 为 sqlite Row 列表（按时间升序）。"""
    budget = 9000
    picked = []
    used = 0
    for m in reversed(msgs):
        txt = (m["text"] or "").replace("\n", " ").strip()
        if not txt or m["is_revoke"]:
            continue
        txt = txt[:180]
        line = "[%s] %s: %s" % (_fmt_ts(m["send_time"]), m["sender"] or "未知", txt)
        if used + len(line) > budget and picked:
            break
        picked.append(line)
        used += len(line)
    picked.reverse()
    lines = picked

    groups = "、".join(sorted({(c["name"] or "") for c in convs}))[:200]
    cid = customer["id"]
    name = customer["name"]
    kp = db.jload(dict(customer).get("kp"), []) or []
    kp_txt = "、".join(
        (str(p.get("name") or "") + ("（%s）" % p["role"] if p.get("role") and p.get("role") != "成员" else ""))
        for p in kp if isinstance(p, dict) and p.get("name")
    )[:160]
    span_from = _fmt_ts(msgs[0]["send_time"]) if msgs else ""
    span_to = _fmt_ts(msgs[-1]["send_time"]) if msgs else ""
    head = (
        "客户：%s（客户ID：%s，等级：%s，实施状态：%s）\n服务群：%s\n关键人（KP）：%s\n聊天时间：%s ~ %s，共 %d 条\n\n聊天记录：\n"
        % (name, cid, customer["grade"] or "未赋级", customer["stage"] or "实施中", groups or "未知", kp_txt or "未知", span_from, span_to, len(lines))
    )
    user = head + "\n".join(lines) + "\n\n" + SCHEMA_HINT
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def parse_json_content(content):
    s = (content or "").strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    try:
        return json.loads(s)
    except Exception:
        pass
    i, j = s.find("{"), s.rfind("}")
    if i >= 0 and j > i:
        try:
            return json.loads(s[i:j + 1])
        except Exception:
            pass
    raise ValueError("模型输出不是合法 JSON：%s" % s[:120])


# ---------------------------------------------------------------- mock 规则分析

def mock_analyze(customer, msgs):
    reqs = []
    seen = set()

    def add(kind, cat, title, detail, pri, m):
        key = (kind, title)
        if key in seen:
            return
        seen.add(key)
        reqs.append({
            "kind": kind, "category": cat, "title": title[:18], "detail": detail,
            "priority": pri, "quote": (m["text"] or "")[:40], "quote_sender": m["sender"] or "",
            "quote_time": _fmt_ts(m["send_time"]), "confidence": 0.6, "_mid": m["message_id"], "_ts": m["send_time"],
        })

    for m in msgs:
        t = (m["text"] or "").strip()
        if not t or m["is_revoke"]:
            continue
        if any(w in t for w in BUG_WORDS):
            add("optimization", "Bug", t[:18], "客户反馈系统异常：" + t[:60], "P1", m)
        elif any(w in t for w in ["培训", "不会", "不懂", "不熟悉", "没学过"]):
            add("implementation", "培训赋能", t[:18], "客户提出培训/基础操作指导需求：" + t[:60], "P2", m)
        elif any(w in t for w in ASK_WORDS):
            add("implementation", "基础配置", t[:18], "客户提出协助事项：" + t[:60], "P2", m)
        if len(reqs) >= 5:
            break

    comps = []
    for m in msgs:
        t = (m["text"] or "")
        for c in COMPETITORS:
            if c in t and c != "领星":
                level = 2 if any(w in t for w in ["对比", "比较", "试用", "也在看", "报价"]) else 1
                comps.append({
                    "competitor": c, "level": level, "quote": t[:40], "quote_sender": m["sender"] or "",
                    "quote_time": _fmt_ts(m["send_time"]), "confidence": 0.6,
                    "suggestion": "安排竞品对比沟通，确认客户关注点", "_mid": m["message_id"], "_ts": m["send_time"],
                })
                break
        if comps:
            break

    total = len(msgs)
    neg_msgs = [m for m in msgs if any(w in (m["text"] or "") for w in NEG_WORDS)]
    neg_ratio = round(len(neg_msgs) / total, 2) if total else 0
    idx = max(20, min(95, 80 - int(neg_ratio * 60)))
    neg_topic = ""
    neg_quote = ""
    if neg_msgs:
        neg_topic = "系统/服务不满"
        neg_quote = (neg_msgs[-1]["text"] or "")[:40]
    summary = "%s 近 14 天有 %d 条群消息，%s。（演示模型生成，非真实大模型分析）" % (
        customer["name"], total, "存在负面情绪" if neg_msgs else "沟通整体平稳")
    return {
        "summary": summary,
        "profile": {"platforms": ["Amazon"] if "亚马逊" in "".join((m["text"] or "") for m in msgs) else [], "logistics": [], "modules": [], "category": "", "sites": ""},
        "requirements": reqs,
        "competitors": comps,
        "sentiment": {"index": idx, "neg_ratio": neg_ratio, "neg_topic": neg_topic, "quote": neg_quote},
    }


# ---------------------------------------------------------------- 执行单个客户

def _parse_ts(s):
    if not s:
        return 0
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%m-%d %H:%M"):
        try:
            dt = datetime.datetime.strptime(str(s).strip(), fmt)
            if fmt == "%m-%d %H:%M":
                dt = dt.replace(year=datetime.datetime.now(TZ).year)
            return int(dt.replace(tzinfo=TZ).timestamp())
        except Exception:
            continue
    return 0


def _match_msg(quote, msgs):
    q = (quote or "").strip()
    if not q:
        return None
    for m in msgs:
        if q[:16] and q[:16] in (m["text"] or ""):
            return m
    for m in msgs:
        t = (m["text"] or "")
        if q[:8] and q[:8] in t:
            return m
    return None


def compute_health(sent_index, need_count, max_level, neg_ratio):
    h = (sent_index if sent_index is not None else 70)
    h -= min(10, int(need_count * 1.5))
    h -= {1: 2, 2: 10, 3: 20, 4: 30}.get(int(max_level or 0), 0)
    h -= int(round((neg_ratio or 0) * 20))
    h = max(0, min(100, int(round(h))))
    if h >= 80:
        st = "健康"
    elif h >= 65:
        st = "需关注"
    elif h >= 50:
        st = "风险"
    else:
        st = "流失预警"
    return h, st


def analyze_one(cid, settings):
    cust = db.q1("SELECT * FROM customer WHERE id=?", (cid,))
    if not cust:
        return {"id": cid, "status": "skipped", "reason": "客户不存在"}
    convs = db.q("SELECT conversation_id, name FROM conversation WHERE customer_id=?", (cid,))
    # 候选扩到 400 条（prompt 仍受 build_prompt 的字符预算约束，不会多耗 token）；
    # 这样消息条数多但单条短的群能把时间跨度覆盖得更完整。
    msgs = db.q("SELECT * FROM message WHERE customer_id=? ORDER BY send_time DESC LIMIT 400", (cid,))
    msgs = list(reversed(msgs))
    if not msgs:
        return {"id": cid, "status": "skipped", "reason": "暂无消息，请先同步"}

    # 分析时同步刷新群成员并推断 KP（成员已有缓存时只做本地重算，不调用企微）
    try:
        members.refresh_members(cid, best_effort=True)
        cust = db.q1("SELECT * FROM customer WHERE id=?", (cid,)) or cust
    except Exception:
        traceback.print_exc()

    provider = (settings.get("provider") or "doubao").lower()
    if provider == "mock":
        data = mock_analyze(cust, msgs)
        model_tag = "mock（演示）"
    else:
        content = llm.chat(settings, build_prompt(cust, convs, msgs))
        data = parse_json_content(content["content"])
        model_tag = "%s / %s" % (provider, content.get("model") or settings.get("model") or "")

    # ---- 清洗 requirements
    now_ts = db.now()
    reqs = []
    for r in (data.get("requirements") or [])[:20]:
        if not isinstance(r, dict):
            continue
        kind = "optimization" if str(r.get("kind", "")).lower().startswith(("optim", "opt", "product")) else "implementation"
        cat = (r.get("category") or "").strip()
        if kind == "implementation" and cat not in IMPL_CATS:
            cat = "基础配置"
        if kind == "optimization" and cat not in OPT_CATS:
            cat = "功能缺失"
        title = (r.get("title") or "").strip()[:30] or (r.get("detail") or "")[:18]
        if not title:
            continue
        pri = str(r.get("priority") or "P2").upper()
        if pri not in ("P0", "P1", "P2"):
            pri = "P2"
        quote = (r.get("quote") or "").strip()[:200]
        mm = _match_msg(quote, msgs)
        try:
            conf = float(r.get("confidence") or 0.7)
        except Exception:
            conf = 0.7
        conf = max(0.0, min(1.0, conf))
        detail = (r.get("detail") or "").strip()[:300]
        if kind == "implementation" and cat == "培训赋能" and not _training_need_ok(title, detail, quote, conf):
            continue
        reqs.append({
            "kind": kind, "category": cat, "title": title, "detail": detail,
            "priority": pri, "quote": quote, "quote_sender": (r.get("quote_sender") or (mm["sender"] if mm else "") or ""),
            "quote_time": mm["send_time"] if mm else (_parse_ts(r.get("quote_time")) or now_ts),
            "evidence_message_id": mm["message_id"] if mm else None,
            "confidence": conf,
        })

    # ---- 清洗 competitors
    comps = []
    for c in (data.get("competitors") or [])[:10]:
        if not isinstance(c, dict):
            continue
        name = (c.get("competitor") or "").strip()[:30]
        if not name:
            continue
        try:
            level = int(c.get("level") or 1)
        except Exception:
            level = 1
        level = max(1, min(4, level))
        quote = (c.get("quote") or "").strip()[:200]
        mm = _match_msg(quote, msgs)
        try:
            conf = float(c.get("confidence") or 0.7)
        except Exception:
            conf = 0.7
        comps.append({
            "competitor": name, "level": level, "quote": quote,
            "quote_sender": c.get("quote_sender") or (mm["sender"] if mm else ""),
            "occurred_at": mm["send_time"] if mm else (_parse_ts(c.get("quote_time")) or now_ts),
            "evidence_message_id": mm["message_id"] if mm else None,
            "confidence": max(0.0, min(1.0, conf)),
            "suggestion": (c.get("suggestion") or "").strip()[:200],
        })

    # ---- sentiment
    s = data.get("sentiment") or {}
    try:
        s_idx = int(float(s.get("index", 70)))
    except Exception:
        s_idx = 70
    s_idx = max(0, min(100, s_idx))
    try:
        neg_ratio = float(s.get("neg_ratio") or 0)
    except Exception:
        neg_ratio = 0.0
    neg_ratio = max(0.0, min(1.0, neg_ratio))
    neg_topic = (s.get("neg_topic") or "").strip()[:100]
    neg_quote = (s.get("quote") or "").strip()[:200]

    # ---- profile
    prof = data.get("profile") or {}
    if not isinstance(prof, dict):
        prof = {}
    platforms = [str(x)[:30] for x in (prof.get("platforms") or []) if x][:8]
    logistics = [str(x)[:20] for x in (prof.get("logistics") or []) if x][:6]
    modules = [str(x)[:20] for x in (prof.get("modules") or []) if x][:10]
    category = str(prof.get("category") or "")[:40]
    sites = str(prof.get("sites") or "")[:40]

    # ---- 落库（覆盖该客户上次分析结果）
    c = db.conn()
    c.execute("DELETE FROM requirement WHERE customer_id=?", (cid,))
    c.execute("DELETE FROM competitor_signal WHERE customer_id=?", (cid,))
    for r in reqs:
        c.execute(
            """INSERT INTO requirement(customer_id, kind, category, title, detail, priority, status, quote, quote_sender, quote_time, evidence_message_id, confidence, created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (cid, r["kind"], r["category"], r["title"], r["detail"], r["priority"], "待确认", r["quote"],
             r["quote_sender"], r["quote_time"], r["evidence_message_id"], r["confidence"], now_ts),
        )
    for k in comps:
        c.execute(
            """INSERT INTO competitor_signal(customer_id, competitor, level, quote, quote_sender, occurred_at, evidence_message_id, confidence, suggestion, created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (cid, k["competitor"], k["level"], k["quote"], k["quote_sender"], k["occurred_at"], k["evidence_message_id"], k["confidence"], k["suggestion"], now_ts),
        )

    day = datetime.datetime.now(TZ).strftime("%Y-%m-%d")
    c.execute(
        """INSERT INTO sentiment_day(customer_id, date, idx, pos, neg, neg_topic, quote, msg_count) VALUES(?,?,?,?,?,?,?,?)
           ON CONFLICT(customer_id, date) DO UPDATE SET idx=excluded.idx, pos=excluded.pos, neg=excluded.neg,
             neg_topic=excluded.neg_topic, quote=excluded.quote, msg_count=excluded.msg_count""",
        (cid, day, s_idx, round(1 - neg_ratio, 2), neg_ratio, neg_topic, neg_quote, len(msgs)),
    )

    max_level = max([k["level"] for k in comps], default=0)
    top_comp = max(comps, key=lambda x: x["level"], default=None)
    comp_text = ("%s · L%d" % (top_comp["competitor"], top_comp["level"])) if top_comp else ""
    health, status = compute_health(s_idx, len(reqs), max_level, neg_ratio)
    summary = (data.get("summary") or "").strip()[:400]

    c.execute(
        """UPDATE customer SET summary=?, needs=?, comp=?, platforms=?, logistics=?, modules=?, category=?, sites=?,
                  health=?, status=?, model=?, analyzed_at=?, updated_at=? WHERE id=?""",
        (summary, len(reqs), comp_text, db.jdump(platforms), db.jdump(logistics), db.jdump(modules), category, sites,
         health, status, model_tag, now_ts, now_ts, cid),
    )
    c.commit()
    kp_count = len(db.jload(dict(cust).get("kp"), []) or [])
    return {"id": cid, "status": "ok", "needs": len(reqs), "comps": len(comps), "health": health, "kp_count": kp_count}


# ---------------------------------------------------------------- 批量 + 任务

def select_targets(limit=20):
    """按 等级 → 最近活跃 排序选出要分析的客户（只挑有聊天记录的）；limit 为 None/0 表示全部。"""
    sql = """SELECT cu.id FROM customer cu
           JOIN (SELECT customer_id, MAX(send_time) mx FROM message GROUP BY customer_id) m ON m.customer_id=cu.id
           ORDER BY CASE cu.grade WHEN 'S' THEN 0 WHEN 'A' THEN 1 WHEN 'B' THEN 2 ELSE 3 END, m.mx DESC"""
    if limit:
        return [r["id"] for r in db.q(sql + " LIMIT ?", (int(limit),))]
    return [r["id"] for r in db.q(sql)]


def run_analysis_job(jid, ids):
    settings = db.load_settings()
    workers = max(1, min(12, int(settings.get("max_workers") or 6)))
    jobs.update(jid, total=len(ids), done=0, failed=0, detail="并发分析中（%d 并发）…" % workers)
    ok = skipped = failed = 0
    errs = []
    t0 = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(analyze_one, cid, settings): cid for cid in ids}
        for fu in concurrent.futures.as_completed(futs):
            cid = futs[fu]
            try:
                r = fu.result()
                if r.get("status") == "ok":
                    ok += 1
                else:
                    skipped += 1
            except Exception as e:
                failed += 1
                if len(errs) < 3:
                    errs.append("%s: %s" % (cid, str(e)[:150]))
                traceback.print_exc()
            j = jobs.get(jid) or {}
            jobs.update(jid, done=min(len(ids), (j.get("done") or 0) + 1), failed=failed)
    dur = int(time.time() - t0)
    result = {"ok": ok, "skipped": skipped, "failed": failed, "dur": dur, "errors": errs}
    if failed and ok == 0 and skipped == 0:
        jobs.finish(jid, "failed", error=errs[0] if errs else "全部失败", result=result)
    else:
        jobs.finish(jid, "done", result=result)
