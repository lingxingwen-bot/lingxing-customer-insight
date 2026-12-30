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

SYSTEM_PROMPT = """你是领星ERP实施顾问团队的客户洞察分析助手。你会收到一个企业客户在企微服务群里最近一段时间的聊天记录。
请从聊天记录中抽取：实施需求、产品优化需求、竞品信号、客户情绪，以及客户业务画像。严格按指定 JSON 输出，只输出 JSON 本身，不要 markdown 代码块，不要任何解释。

判定原则：
1. 只依据聊天记录，不编造、不推测；没有发现就返回空数组或空字符串。
2. 每条需求/竞品必须带 quote（聊天原文摘录，≤40字，必须原样摘录）、quote_sender（发言人）、quote_time（如 2026-12-30 18:22）、confidence（0~1）。
3. kind 区分：
   - implementation（实施需求）= 客户要顾问/客服帮忙做的事：数据初始化、基础配置、流程搭建、培训赋能、系统对接、权限报表；
   - optimization（产品优化需求）= 客户对领星ERP产品本身的不满或建议：功能缺失、Bug、体验吐槽、性能。
4. 寒暄、催进度、单纯问价格/续费不算需求；只有抱怨「系统/产品」才进优化需求。
5. priority：P0=阻塞业务/有流失风险，P1=重要待办，P2=一般。
6. 竞品 level：1=随口提到，2=在做对比/试用，3=已切部分业务，4=准备切换/流失风险。
7. 判断要克制保守，宁缺毋滥。"""

SCHEMA_HINT = """请输出如下结构的 JSON：
{
  "summary": "30~60字概括该客户近期状态（进展、痛点、风险）",
  "profile": {"platforms": ["Amazon"], "logistics": ["FBA"], "modules": ["订单","库存"], "category": "如 3C/家居/服装，未知留空", "sites": "如 美国站/欧洲站，未知留空"},
  "requirements": [
    {"kind": "implementation 或 optimization", "category": "实施类：数据初始化|基础配置|流程搭建|培训赋能|系统对接|权限报表；优化类：功能缺失|Bug|体验吐槽|性能",
     "title": "不超过18字的标题", "detail": "一句话说明", "priority": "P0/P1/P2",
     "quote": "原文摘录", "quote_sender": "发言人", "quote_time": "2026-12-30 18:22", "confidence": 0.85}
  ],
  "competitors": [
    {"competitor": "竞品名", "level": 1, "quote": "原文摘录", "quote_sender": "发言人", "quote_time": "2026-12-30 18:22",
     "confidence": 0.8, "suggestion": "一句话建议动作"}
  ],
  "sentiment": {"index": 75, "neg_ratio": 0.1, "neg_topic": "负面话题，没有就空字符串", "quote": "负面原话，没有就空字符串"}
}"""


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
        reqs.append({
            "kind": kind, "category": cat, "title": title, "detail": (r.get("detail") or "").strip()[:300],
            "priority": pri, "quote": quote, "quote_sender": (r.get("quote_sender") or (mm["sender"] if mm else "") or ""),
            "quote_time": mm["send_time"] if mm else (_parse_ts(r.get("quote_time")) or now_ts),
            "evidence_message_id": mm["message_id"] if mm else None,
            "confidence": max(0.0, min(1.0, conf)),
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
