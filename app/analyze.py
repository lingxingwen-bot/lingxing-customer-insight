# -*- coding: utf-8 -*-
"""LLM 分析：实施需求 / 产品功能需求 / 竞品信号 / 客户情绪 / 健康分。

支持并发（ThreadPoolExecutor），每个客户一次 LLM 调用；mock 模式不触网，用规则生成演示结果。
"""
import concurrent.futures
import datetime
import difflib
import json
import re
import time
import traceback

import db
import feishu_form
import jobs
import llm
import members

TZ = datetime.timezone(datetime.timedelta(hours=8))

IMPL_CATS = ["数据初始化", "基础配置", "流程搭建", "培训赋能", "系统对接", "权限报表"]
OPT_CATS = ["产品功能需求"]

COMPETITORS = ["店小秘", "马帮", "通途", "易仓", "积加", "赛狐", "领星", "跨境卫士", "船长BI", "Sellfox", "数字酋长", "芒果店长"]
NEG_WORDS = ["投诉", "垃圾", "太差", "受不了", "退费", "退款", "换系统", "失望", "不满意", "太慢", "难用", "麻烦死", "气死", "差评"]
ASK_WORDS = ["怎么", "如何", "能不能", "可以帮", "帮我", "培训", "导入", "配置", "授权", "对接", "设置", "创建", "同步", "开通", "加一下", "拉一下"]
BUG_WORDS = ["报错", "bug", "Bug", "BUG", "不行", "没反应", "同步不了", "打不开", "丢失", "对不上", "错误"]

SYSTEM_PROMPT = """你是领星ERP实施顾问团队的客户洞察分析助手。根据企业客户在企微服务群的聊天记录，抽取实施需求、产品功能需求、竞品信号、客户情绪和业务画像。严格按指定 JSON 输出，只输出 JSON，不要 markdown 或解释。

判定原则：
1. 只依据聊天记录，不编造、不推测；没有就返回空数组或空字符串。每条需求必须带 quote（原文摘录≤40字）、quote_sender、quote_time、confidence（0~1）。
2. kind 区分：
   - implementation（实施需求）= 需要实施顾问/客服后续实际投入动作，且聊天中有明确请求、约定或待办：数据初始化、基础配置、流程搭建、培训赋能、系统对接、权限报表。
   - optimization（产品功能需求）= 客户明确希望领星ERP产品新增或扩展目前没有的功能/字段/能力，需要产品研发投入实现（如新增导出/打印字段、排序/筛选/搜索项、默认值/记忆选项、提醒、新平台/渠道/物流/支付对接、API/接口新增字段、新增页面或模块能力等）。只统计产品新增功能需求。
3. 实施需求从严（宁缺毋滥）：单次问入口/怎么点/字段含义/怎么导出且已解答的答疑、规则确认、寒暄催进度、报价续费充值、产品功能咨询，都不算 implementation。
4. 故障/报错类（订单下单报错、审核不通过、同步失败、授权失效/被停用、权限不足、数据对不上、页面报错、功能无法使用、操作失败）绝不算培训需求，也绝不算产品功能需求（optimization），不要输出为需求；其他只有确需顾问执行配置/开通/对接动作时才可记 implementation。
5. 培训赋能（培训需求）仅当综合上下文确认「客户某板块基础操作熟练度确实低，需要安排培训/带教」才生成，必须有明确证据：客户不会/不懂/不熟悉/没学过；连最基础操作都不会或做错（如不会创建 SKU、不会走基础发货流程、不会创建采购单/入库单/调拨单、不会基础订单/库存盘点）；新员工/新团队/新开站点未培训；同一板块短期多次反复问基础操作；客户主动要求培训/带教。反例（不要生成）：单次问入口/按钮/字段/导出、客服已解决的单个操作问题、报错/故障、预约会议/日常答疑。权限未开/账号未授权/入口找不到/界面与教程不一致属于权限或配置问题，不算培训。培训证据必须能在聊天原话（quote）里直接看到；只有模型转述的不算。生成时 title 写「板块+基础能力」（如「发货流程基础培训」「SKU 创建培训」），detail 写「板块+哪种基础操作/流程不会+上下文依据」；证据不足就不输出。
6. 产品功能需求（optimization）严格判定（宁缺毋滥）：
   - 必须能明确看出「客户想要新增或扩展什么功能/字段/能力/对接」，且当前产品没有；只是抱怨难用、吐槽、催进度、问工单、问已有功能怎么用、问排期、报 Bug、反馈性能慢、卡顿，一律不输出。
   - category 固定输出 "产品功能需求"。
   - title 写新增功能（≤18字），detail 用一句话客观说明客户场景与希望新增的功能（不要把 bug 或情绪写进需求）。
   - module_page 必须从文末《模块-落地页选项》中逐字选择最准确的一项（格式如「模块-落地页」），不得自造、不得留空；确实无法定位具体页面时选「全局-全局」。
   - feedback_role 从反馈角色选项选一个（默认「其他」）；platform 从反馈平台选项选一个（无法识别留空字符串）；region 从区域选项选一个，无法识别或跨区域默认「全球（无区域特性）」；competitor 默认「无」（聊天明确提到竞品时才选对应竞品）；quick_type 从快速需求类型选项选匹配的一项，不匹配留空字符串。
   - 每条产品功能需求只对应一个具体新增功能，不要把多个需求合并。
   - 同时判断我司客服 / 实施顾问是否已帮客户提需求：客户提出该功能需求后，我司人员在聊天中明确回复已帮忙提需求 / 已提交需求 / 已反馈给产品（如「这边帮您提个需求」「已经帮您提交需求」「已反馈给产品」），则 service_submitted 填 true，并把该回复原文摘录到 service_reply_quote；只有客户自己说要提、或我司只回复「收到 / 我看看 / 稍后处理」不算。没有明确回复则 service_submitted 填 false，service_reply_quote 留空。必须严格依据聊天记录，不得编造。
7. priority：P0=阻塞业务/流失风险，P1=重要待办，P2=一般；竞品 level：1=随口提到，2=对比/试用，3=已切部分业务，4=准备切换。
8. 不确定是否属于实施、培训或产品功能需求时不输出。
9. key_people：根据聊天记录识别客户侧关键人的具体角色，role 只能是「老板 / 财务负责人 / 供应链负责人 / 运营负责人 / IT 对接人 / 成员」之一；name 必须原样抄写聊天记录中出现过的客户侧发言人（不含领星同事）。判断线索：群昵称/自我介绍（如「我负责财务」「我是做运营的」）、他人称呼（如「X总」通常为老板/负责人）、发言内容（对账/开票/报销/利润→财务负责人；采购/供应商/头程/仓储/发货→供应链负责人；广告/Listing/活动/销量→运营负责人；系统/接口/账号/IT→IT 对接人）。无法判断写「成员」，不要编造；最多 8 人。
10. 群内 Bug 与工单（tickets）单独抽取：客户在群里反馈的系统故障 / Bug（页面报错、提交失败、数据错误或丢失、功能不可用、闪退、同步异常等）填进 tickets 数组；只是不会操作、权限未开、功能咨询、功能建议、普通吐槽不算 Bug。每条必须：
   - title ≤18 字概括 Bug 问题，detail 用一句话客观说明客户遇到的具体现象和影响范围；
   - severity 只能是「高 / 中 / 低」：高=核心业务阻塞、数据错乱或丢失、订单/资金风险、大面积不可用；中=重要功能不可用但有临时绕过或影响部分业务；低=界面显示/轻微体验问题；
   - quote / quote_sender / quote_time 对应客户反馈该 Bug 的原话、发言人和时间；
   - 判断我司客服 / 实施顾问是否明确回复已帮客户提工单（如「这边帮您提个工单」「已提交工单」「已经创建工单」或给出工单号）：明确已提则 ticket_submitted 填 true，并把该回复原文摘录到 ticket_reply_quote、提取 ticket_no（没提到留空）；只回复「收到 / 我看看 / 稍后回复」、或客户自己说要提工单、或客服说还没提/暂不提，必须填 false；
   - 若我司人员后续在群里反馈了该工单的处理结果（如已修复、下个版本修复、已排期、处理中、无法复现、暂不处理等），result_feedback 填 true，result_quote 摘录我司回复原文，result_detail 用一句话概括处理结果；没有反馈则 false、其余留空；
   - 只输出能明确看出是客户反馈 Bug 的条目，宁缺毋滥。"""

SCHEMA_HINT = """请输出如下结构的 JSON：
{
  "summary": "30~60字概括该客户近期状态（进展、痛点、风险）",
  "profile": {"platforms": ["Amazon"], "logistics": ["FBA"], "modules": ["订单","库存"], "category": "如 3C/家居/服装，未知留空", "sites": "如 美国站/欧洲站，未知留空"},
  "requirements": [
    {"kind": "implementation 或 optimization",
     "category": "实施类：数据初始化|基础配置|流程搭建|培训赋能（仅板块级基础熟练度确实低，须满足提示词第5条）|系统对接|权限报表；产品功能需求固定为：产品功能需求",
     "title": "不超过18字的标题（培训类须写板块+基础能力；产品功能需求写新增功能）",
     "detail": "一句话说明（培训类须写板块+基础操作不会+上下文依据；产品功能需求写客户场景与希望新增的功能）",
     "priority": "P0/P1/P2",
     "module_page": "仅 optimization 填：从文末模块-落地页选项逐字选择最准确的一项，如 财务-利润报表；implementation 留空",
     "feedback_role": "仅 optimization 填：反馈角色选项之一；implementation 留空",
     "platform": "仅 optimization 填：反馈平台选项之一，无法识别留空；implementation 留空",
     "region": "仅 optimization 填：区域选项之一，无法识别或跨区域填 全球（无区域特性）；implementation 留空",
     "competitor": "仅 optimization 填：已支持的竞品选项，默认 无；implementation 留空",
     "quick_type": "仅 optimization 填：快速需求类型选项之一或留空；implementation 留空",
     "service_submitted": "仅 optimization 填：我司客服/顾问在客户提出后是否明确回复已帮客户提需求/已提交/已反馈给产品，true 或 false",
     "service_reply_quote": "仅 service_submitted=true 时填：我司人员回复原文摘录（≤40字），否则留空",
     "quote": "原文摘录", "quote_sender": "发言人", "quote_time": "2026-12-30 18:22", "confidence": 0.85}
  ],
  "competitors": [
    {"competitor": "竞品名", "level": 1, "quote": "原文摘录", "quote_sender": "发言人", "quote_time": "2026-12-30 18:22",
     "confidence": 0.8, "suggestion": "一句话建议动作"}
  ],
  "tickets": [
    {"title": "≤18字Bug问题概括", "detail": "客户遇到的Bug现象与影响",
     "severity": "高|中|低",
     "quote": "客户反馈Bug原话摘录", "quote_sender": "发言人", "quote_time": "2026-12-30 18:22",
     "ticket_submitted": "我司客服/顾问是否明确回复已提工单，true 或 false",
     "ticket_reply_quote": "仅 ticket_submitted=true 时填：我司确认提工单的回复原文摘录，否则留空",
     "ticket_no": "工单号（如提到，否则留空）",
     "result_feedback": "后续我司是否反馈了该工单处理结果，true 或 false",
     "result_quote": "仅 result_feedback=true 时填：我司反馈处理结果的回复原文摘录，否则留空",
     "result_detail": "仅 result_feedback=true 时填：一句话处理结果，否则留空",
     "confidence": 0.8}
  ],
  "sentiment": {"index": 75, "neg_ratio": 0.1, "neg_topic": "负面话题，没有就空字符串", "quote": "负面原话，没有就空字符串"},
  "key_people": [
    {"name": "聊天记录中出现的客户侧发言人姓名（原样抄写）", "role": "老板|财务负责人|供应链负责人|运营负责人|IT 对接人|成员"}
  ]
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


# 产品功能需求二次校验（兜底后处理）：只保留明确「新增/扩展功能」的请求，拒绝 Bug / 性能 / 吐槽 / 工单 / 纯修复
FEATURE_ASK_RE = re.compile(
    r"增加|新增|加一个|加个|加字段|加一列|新功能|新字段|新页面|新平台|新渠道|新接口|"
    r"开发.{0,12}(功能|接口|平台|字段)|"
    r"支持.{0,10}(新|自动|批量|多选|自定义|导出|打印|推送|同步|对接|字段|筛选|排序|提醒|API|接口|平台|渠道|功能)|"
    r"希望.{0,12}(支持|增加|新增|加|可以)|想要.{0,12}(支持|增加|新增|加|可以|能)|"
    r"建议.{0,12}(支持|增加|新增|加|可以)|能否.{0,8}(支持|增加|新增)|能不能.{0,8}(支持|增加|新增)|"
    r"需要.{0,10}(新增|增加|支持)"
)
FEATURE_BAD_RE = re.compile(
    r"报错|失败|异常|闪退|崩溃|打不开|无法使用|用不了|对不上|数据不对|丢失|没反应|不生效|错误|"
    r"卡顿|太慢|很慢|加载慢|吐槽|垃圾|差评|工单|退款|退费", re.I)
FEATURE_FIX_RE = re.compile(r"修复|解决|排查|尽快处理|什么时候|排期|进度")


def _feature_need_ok(title, detail, quote, conf):
    if conf < 0.55:
        return False
    text = " ".join([title or "", detail or "", quote or ""])
    if not title or not FEATURE_ASK_RE.search(text):
        return False
    strong_add = re.search(r"新增|增加|加一个|加个|加字段|加一列|新功能|新字段|支持.{0,8}(新|对接|字段|导出|打印|排序|筛选|提醒|批量|多选|自定义|API|接口|平台|渠道)", text)
    # 只描述故障/性能/吐槽/工单且没有明确新增功能诉求，不算产品功能需求
    if FEATURE_BAD_RE.search(text) and not strong_add:
        return False
    # 核心诉求是修复/催进度且没有明确新增动作，不算
    if FEATURE_FIX_RE.search(text) and not strong_add:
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
    options_txt = (
        "\n\n【飞书需求收集表选项（产品功能需求必须逐字使用）】\n"
        "模块-落地页（从以下选项选最准确的一个，逐字输出）："
        + "、".join(feishu_form.PROMPT_MODULE_PAGE_OPTIONS) + "\n"
        "反馈角色：" + "、".join(feishu_form.ROLE_OPTIONS) + "\n"
        "反馈平台：" + "、".join(feishu_form.PLATFORM_OPTIONS) + "\n"
        "区域：" + "、".join(feishu_form.REGION_OPTIONS) + "（无法识别默认 " + feishu_form.REGION_DEFAULT + "）\n"
        "已支持的竞品：" + "、".join(feishu_form.COMPETITOR_OPTIONS) + "（默认 无）\n"
        "快速需求类型（选填，匹配不到留空）：" + "、".join(feishu_form.QUICK_TYPE_OPTIONS)
    )
    user = head + "\n".join(lines) + "\n\n" + SCHEMA_HINT + options_txt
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
        if any(w in t for w in ["希望支持", "希望增加", "能否支持", "能不能支持", "新增功能", "增加一个", "加一个"]) and not any(w in t for w in BUG_WORDS):
            add("optimization", "产品功能需求", t[:18], "客户希望新增功能：" + t[:60], "P2", m)
        elif any(w in t for w in BUG_WORDS):
            continue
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

    tickets = []
    for i, m in enumerate(msgs):
        t = (m["text"] or "").strip()
        if not t or m["is_revoke"] or not BUG_ISSUE_RE.search(t):
            continue
        submit_m = None
        for m2 in msgs[i + 1:]:
            t2 = (m2["text"] or "").strip()
            if is_ticket_submit_reply(t2) and members.is_internal_member(m2["sender"] or "", m2["sender"] or ""):
                submit_m = m2
                break
        if not submit_m:
            continue
        result_m = None
        for m2 in msgs:
            if int(m2["send_time"] or 0) < int(submit_m["send_time"] or 0):
                continue
            t2 = (m2["text"] or "").strip()
            if is_ticket_result_reply(t2) and members.is_internal_member(m2["sender"] or "", m2["sender"] or ""):
                result_m = m2
                break
        tickets.append({
            "title": t[:18], "detail": "客户反馈：" + t[:80], "severity": normalize_ticket_severity("", t),
            "quote": t[:40], "quote_sender": m["sender"] or "", "quote_time": _fmt_ts(m["send_time"]),
            "ticket_submitted": True, "ticket_reply_quote": (submit_m["text"] or "")[:40],
            "ticket_no": extract_ticket_no(submit_m["text"] or ""),
            "result_feedback": bool(result_m), "result_quote": (result_m["text"] or "")[:40] if result_m else "",
            "result_detail": (result_m["text"] or "")[:80] if result_m else "", "confidence": 0.6,
            "_mid": m["message_id"], "_ts": m["send_time"],
        })
        if len(tickets) >= 3:
            break
    return {
        "summary": summary,
        "profile": {"platforms": ["Amazon"] if "亚马逊" in "".join((m["text"] or "") for m in msgs) else [], "logistics": [], "modules": [], "category": "", "sites": ""},
        "requirements": reqs,
        "competitors": comps,
        "tickets": tickets,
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


# ---- 产品功能需求 · 客服是否已帮客户提需求（从我司客服 / 顾问回复识别）
SUBMIT_REPLY_WINDOW = 14 * 86400  # 客户提出需求后 14 天内的我司回复才算对应这条需求
SERVICE_SUBMIT_RE = re.compile(
    r"(?:帮|给|为)(?:您|你).{0,14}(?:提|提交|反馈|报|登记|记录|转).{0,14}(?:需求|产品)"
    r"|(?:已|已经).{0,8}(?:帮您|给您|帮你|给你)?(?:提|提交|反馈|提报)(?:了|个|一下|上|交)?(?:.{0,6})(?:需求|产品)"
    r"|(?:这边|我这边)(?:帮您|给您|帮你|给你).{0,10}(?:提|提交|反馈|提报)(?:了|个|一下|上|交)?(?:.{0,6})(?:需求|产品)"
    r"|(?:帮您|给您|帮你|给你)(?:提|提交|反馈|提报)(?:上去|了|个|一下|上|交)?(?:哈|呢|啦|去|了|！|!|。|，|$)"
    r"|(?:帮您|给您|帮你|给你)提单"
    r"|(?:这个|该|此)?需求.{0,12}(?:帮|给|为)(?:您|你).{0,8}(?:提|提交|反馈|报|转)"
    r"|(?:已|已经).{0,6}(?:提单|提需求|提交需求|提交了需求|反馈产品|提上去了|提报上去了)"
    r"|需求.{0,6}(?:已|已经).{0,6}(?:提|提交|反馈|提单|提报)"
    r"|(?:提单了|提上去了|提报上去了|已经?帮您提了|已经?给您提了)"
)
SERVICE_SUBMIT_NEG_RE = re.compile(
    r"提不了|提交不了|反馈不了|无法(?:提|提交|反馈)|不能(?:提|提交|反馈)|暂不支持|"
    r"还没(?:帮您|给您|帮你|给你)?(?:提|提交|反馈)|没有(?:帮您|给您|帮你|给你)?(?:提|提交|反馈)|"
    r"暂时不(?:提|提交|反馈)|(?:稍后|晚点|回头|待会|明天|之后|改天)(?:再)?(?:帮您|给您|帮你|给你)?(?:提|提交|反馈)"
)


def is_service_submit_reply(text):
    """判断一句我司客服 / 顾问回复是否表达「已帮客户提需求 / 已提交 / 已反馈给产品」。"""
    t = (text or "").strip()
    if not t or SERVICE_SUBMIT_NEG_RE.search(t):
        return False
    if SERVICE_SUBMIT_RE.search(t):
        return True
    # 宽松兜底：明确的我司口吻（帮您/给您/已经/我这边）+ 提交类动作 + 需求/产品对象
    if re.search(r"帮您|给您|帮你|给你|已经|已帮|已给|我这边", t) and \
            re.search(r"提|提交|反馈|提单|提报", t) and re.search(r"需求|产品", t):
        return True
    return False


def _service_submit_context(cid, msgs):
    """收集客户群里的内部（领星）与外部成员名称，用于判断提需求回复是否来自我司人员。"""
    internal, external = set(), set()
    try:
        for r in db.q(
            "SELECT m.name, m.display, m.is_internal FROM member m "
            "JOIN conversation c ON c.conversation_id=m.conversation_id WHERE c.customer_id=?",
            (cid,),
        ):
            for val in ((r["name"] or "").strip(), (r["display"] or "").strip()):
                if not val:
                    continue
                if r["is_internal"]:
                    internal.add(val)
                else:
                    external.add(val)
    except Exception:
        pass
    for m in msgs:
        s = (m["sender"] or "").strip()
        if s and members.is_internal_member(s, s):
            internal.add(s)
    return {"internal": internal, "external": external - internal}


def _submit_reply_sender_ok(sender, text, ctx):
    s = (sender or "").strip()
    if not s:
        return False
    if s in ctx["internal"]:
        return True
    if s in ctx["external"]:
        return False
    if members.is_internal_member(s, s):
        return True
    # 成员表尚未同步出内部成员时：不把已知客户成员当客服，只接受明确「帮您 / 给您」口吻的未知发言人
    if not ctx["internal"]:
        return bool(re.search(r"帮您|给您|帮你|给你|这边帮|已帮您|已给您", text or ""))
    return False


def detect_service_submit(msgs, quote_msg, quote_time, ctx, ai_submitted=False, ai_reply_quote=""):
    """在客户提出需求的聊天之后，查找我司客服/顾问确认已帮提需求的回复。

    返回 {"submit_evidence", "submit_sender", "submit_time", "submit_evidence_message_id"} 或 None。
    规则识别优先（可解释、可测试）；AI 判断仅在规则未命中时作为兜底，且必须能对应到聊天中真实的我司消息。
    """
    quote_sender = (quote_msg["sender"] or "").strip() if quote_msg else ""
    quote_conv = quote_msg["conversation_id"] if quote_msg else None
    quote_mid = quote_msg["message_id"] if quote_msg else None
    base_ts = int(quote_msg["send_time"] or 0) if quote_msg else int(quote_time or 0)
    if not base_ts:
        return None

    def _valid(m, require_regex):
        if quote_mid and m["message_id"] == quote_mid:
            return False
        if m["is_revoke"]:
            return False
        txt = (m["text"] or "").strip()
        if not txt:
            return False
        sender = (m["sender"] or "").strip()
        if not sender or (quote_sender and sender == quote_sender):
            return False
        if quote_conv and m["conversation_id"] and m["conversation_id"] != quote_conv:
            return False
        t = int(m["send_time"] or 0)
        if t < base_ts - 60 or t > base_ts + SUBMIT_REPLY_WINDOW:
            return False
        if not _submit_reply_sender_ok(sender, txt, ctx):
            return False
        if require_regex:
            return is_service_submit_reply(txt)
        return bool(re.search(r"提|提交|反馈|提单|提报|需求|产品", txt)) and not SERVICE_SUBMIT_NEG_RE.search(txt)

    hit = None
    for m in msgs:
        if _valid(m, True):
            hit = m
            break
    if hit is None and ai_submitted and (ai_reply_quote or "").strip():
        am = _match_msg(ai_reply_quote, msgs)
        if am is not None and _valid(am, False):
            hit = am
    if hit is None:
        return None
    return {
        "submit_evidence": (hit["text"] or "").strip()[:200],
        "submit_sender": (hit["sender"] or "").strip()[:60],
        "submit_time": int(hit["send_time"] or 0),
        "submit_evidence_message_id": hit["message_id"],
    }


def _truthy(v):
    return v is True or str(v or "").strip().lower() in ("1", "true", "yes", "y", "是", "已提", "已提交")


# ---- 群内 Bug 工单 · 客户反馈 Bug + 客服是否已提工单 + 后续工单处理结果
TICKET_SUBMIT_WINDOW = 14 * 86400   # 客户反馈 Bug 后 14 天内我司确认提单才算对应工单
TICKET_RESULT_WINDOW = 60 * 86400   # 提单后 60 天内我司反馈的处理结果都算进展
BUG_ISSUE_RE = re.compile(
    r"报错|错误|异常|失败|无法|(?<!能)不能|打不开|用不了|没反应|不生效|不显示|丢失|对不上|不一致|"
    r"闪退|崩溃|卡死|乱码|白屏|不可用|登录不了|同步不了|上传不了|下载不了|导不出|下不了单|审核不通过|超时|故障|bug|缺陷",
    re.I,
)
TICKET_NOUN = r"(?:工单|bug单|缺陷单|问题单|故障单|技术支持单)"
TICKET_SUBMIT_NEG_RE = re.compile(
    r"(?:提|提交|创建|建|登记|报)(?:不了|不了工单)|"
    r"(?:帮我|帮忙|给我们|麻烦.{0,4}帮).{0,10}(?:提|提交|创建|建|登记|报).{0,6}(?:工单|bug单|缺陷单|问题单)|"
    r"(?:无法|不能|没办法|没法).{0,6}(?:提|提交|创建|建|登记|报).{0,6}(?:工单|bug单|缺陷单|问题单)|"
    r"(?:暂不|暂时不|先不|不用|不需要|没必要).{0,8}(?:提|提交|创建|建|登记|报).{0,6}(?:工单|bug单|缺陷单|问题单)|"
    r"(?:还没|没有|未|暂未|目前没).{0,6}(?:帮您|给您|帮你|给你)?(?:提|提交|创建|建|登记|报).{0,6}(?:工单|bug单|缺陷单|问题单)|"
    r"(?:稍后|晚点|回头|待会|明天|之后|改天).{0,6}(?:再)?(?:帮您|给您|帮你|给你)?(?:提|提交|创建|建|登记|报).{0,6}(?:工单|bug单|缺陷单|问题单)",
    re.I,
)
TICKET_SUBMIT_RE = re.compile(
    r"(?:帮|给|为)(?:您|你).{0,14}(?:提|提交|创建|建|提报|登记|报|开|转).{0,8}" + TICKET_NOUN + r"|"
    r"(?:已|已经).{0,10}(?:帮您|给您|帮你|给你)?(?:提|提交|创建|建|提报|登记|报|开|转)(?:了|个|一下|上|交)?.{0,8}" + TICKET_NOUN + r"|"
    r"(?:这边|我这边|已|已经)(?:帮您|给您|帮你|给你)?(?:提|提交|创建|建|提报|登记|报|开|转)(?:了|个|一下|上|交)?(?:.{0,6})" + TICKET_NOUN + r"|"
    r"(?:帮您|给您|帮你|给你).{0,8}(?:提|提交|创建|建|报|开)(?:了|个|一下|上)?.{0,4}" + TICKET_NOUN + r"|"
    + TICKET_NOUN + r".{0,8}(?:已|已经).{0,8}(?:提|提交|创建|建|登记|报|开|建好|提好|提上去)|"
    r"(?:已|已经).{0,6}(?:提|提交|创建|建|登记|报|开)(?:了|个|一下|上|交)?(?:.{0,6})" + TICKET_NOUN + r"|"
    r"(?:提|提交|创建|建|提报|登记|开)(?:了|个|一下)(?:.{0,4})" + TICKET_NOUN,
    re.I,
)
TICKET_RESULT_STRICT_RE = re.compile(
    r"修复|解决|排期|上线|版本|复现|暂不处理|无法处理|不予处理|需求池|处理中|跟进中|研发|测试|提测|"
    r"已回复|回复了|结果|进度|定位到|定位|不是\s*bug|非\s*bug|正常逻辑",
    re.I,
)
TICKET_RESULT_RE = re.compile(
    r"工单.{0,24}(?:回复|反馈|结果|进度|处理|跟进|已解决|已修复|修复|排期|上线|版本|复现|评估|处理中|无法|暂不|需求池)|"
    r"(?:产品|研发|技术|开发|测试|修复同学|开发同学).{0,14}(?:回复|反馈|确认|表示|说|定位到|查到|已修复|修复了|安排|处理)|"
    r"(?:已|已经|刚刚|这边)(?:帮您|给您|帮你|给你)?(?:修复|解决|处理)(?:好|完|了|掉)?|"
    r"(?:下个版本|下个迭代|新版本|后续版本).{0,14}(?:修复|解决|上线|处理|优化)|"
    r"预计.{0,12}(?:修复|解决|上线|处理)|"
    r"已排期|排期到|进排期|需求池|处理中|跟进中|研发中|已提测|测试中|"
    r"无法复现|复现不了|未能复现|暂时无法复现|暂不处理|不予处理|不是\s*bug|非\s*bug|正常逻辑",
    re.I,
)
TICKET_RESULT_NEG_RE = re.compile(
    r"还没.{0,10}(?:反馈|结果|回复)|暂未.{0,10}(?:反馈|结果|回复)|暂无.{0,10}(?:反馈|结果|回复)|"
    r"还没有.{0,6}(?:回复|反馈|结果)|还没结果|等待.{0,8}(?:反馈|回复|结果)",
    re.I,
)


def _looks_like_question(t):
    return bool(re.search(r"[?？]\s*$", t or "")) and bool(re.search(r"吗|么|没|是否|能不能|可不可以", t or ""))


def is_ticket_submit_reply(text):
    """判断我司客服/实施顾问是否明确回复「已帮客户提工单 / 已提交工单」。"""
    t = (text or "").strip()
    if not t or _looks_like_question(t) or TICKET_SUBMIT_NEG_RE.search(t):
        return False
    return bool(TICKET_SUBMIT_RE.search(t))


def _ticket_ai_reply_ok(text):
    """AI 判断已提工单时的兜底校验：必须明确涉及工单/提交研发/单号，且不是否定/稍后/问句。"""
    t = (text or "").strip()
    if not t or _looks_like_question(t) or TICKET_SUBMIT_NEG_RE.search(t):
        return False
    if is_ticket_submit_reply(t):
        return True
    if re.search(r"工单|bug单|缺陷单|问题单|单号", t, re.I):
        return True
    return bool(re.search(r"提交|反馈|转|报|建单|提单", t) and re.search(r"研发|技术|开发|测试", t))


def is_ticket_result_reply(text):
    """判断是否为我司人员反馈工单处理结果/进展（修复、排期、处理中、无法复现等）。"""
    t = (text or "").strip()
    if not t or _looks_like_question(t) or TICKET_RESULT_NEG_RE.search(t):
        return False
    if not TICKET_RESULT_STRICT_RE.search(t):
        return False
    return bool(TICKET_RESULT_RE.search(t))


def extract_ticket_no(text):
    """从聊天文本中提取工单号（要求含数字，避免误抓普通词语）。"""
    m = re.search(r"(?:工单号|工单编号|单号|编号|工单)\s*[：:＃#]?\s*([A-Za-z0-9][A-Za-z0-9_-]{2,31})", text or "", re.I)
    if m:
        val = m.group(1)
        if re.search(r"\d", val):
            return val
    return ""


def sanitize_ticket_no(value):
    s = str(value or "").strip().lstrip("#＃")
    if not s:
        return ""
    if re.search(r"[\u4e00-\u9fff]", s):
        return ""
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{2,31}", s) and re.search(r"\d", s):
        return s
    return ""


def normalize_ticket_severity(value, text=""):
    """把模型输出的严重程度归一为 高/中/低；缺失或非法时按问题文本规则兜底。"""
    s = str(value or "").strip().lower()
    if s:
        if re.search(r"高|严重|紧急|critical|high|p0", s):
            return "高"
        if re.search(r"低|轻微|minor|low|p2", s):
            return "低"
        if re.search(r"中|一般|普通|medium|p1", s):
            return "中"
    t = text or ""
    if re.search(r"全部|整个|所有|无法下单|无法发货|无法出库|无法登录|登录不了|打不开|数据丢失|丢失|错乱|重复|乱账|金额|财务|对账不平|库存对不上|同步失败|崩溃|宕机|阻塞|紧急|严重影响|完全用不了|全部报错", t):
        return "高"
    if re.search(r"报错|失败|异常|无法|(?<!能)不能|不生效|没反应|错误|对不上|超时|审核不通过", t):
        return "中"
    return "低"


def _find_msg_by_id(msgs, mid):
    for m in msgs:
        if m["message_id"] == mid:
            return m
    return None


def detect_ticket_submit(msgs, quote_msg, quote_time, ctx, ai_submitted=False, ai_reply_quote=""):
    """在客户反馈 Bug 原话之后，查找我司客服/顾问确认已帮提工单的回复。

    规则识别优先；AI 判断仅在规则未命中时兜底，且证据必须能对应到聊天中真实的我司消息。
    返回 {"submit_evidence", "submit_sender", "submit_time", "submit_evidence_message_id",
          "submit_conversation_id", "ticket_no"} 或 None。
    """
    quote_sender = (quote_msg["sender"] or "").strip() if quote_msg else ""
    quote_conv = quote_msg["conversation_id"] if quote_msg else ""
    quote_mid = quote_msg["message_id"] if quote_msg else None
    base_ts = int(quote_msg["send_time"] or 0) if quote_msg else int(quote_time or 0)
    if not base_ts:
        return None

    def _valid(m, require_regex):
        if quote_mid and m["message_id"] == quote_mid:
            return False
        if m["is_revoke"]:
            return False
        txt = (m["text"] or "").strip()
        if not txt:
            return False
        sender = (m["sender"] or "").strip()
        if not sender or (quote_sender and sender == quote_sender):
            return False
        if quote_conv and m["conversation_id"] and m["conversation_id"] != quote_conv:
            return False
        t = int(m["send_time"] or 0)
        if t < base_ts - 60 or t > base_ts + TICKET_SUBMIT_WINDOW:
            return False
        if not _submit_reply_sender_ok(sender, txt, ctx):
            return False
        if require_regex:
            return is_ticket_submit_reply(txt)
        return _ticket_ai_reply_ok(txt)

    hit = None
    for m in msgs:
        if _valid(m, True):
            hit = m
            break
    if hit is None and ai_submitted and (ai_reply_quote or "").strip():
        am = _match_msg(ai_reply_quote, msgs)
        if am is not None and _valid(am, False):
            hit = am
    if hit is None:
        return None
    txt = (hit["text"] or "").strip()
    return {
        "submit_evidence": txt[:200],
        "submit_sender": (hit["sender"] or "").strip()[:60],
        "submit_time": int(hit["send_time"] or 0),
        "submit_evidence_message_id": hit["message_id"],
        "submit_conversation_id": hit["conversation_id"] or quote_conv or "",
        "ticket_no": extract_ticket_no(txt),
    }


def detect_ticket_result(msgs, submit_time, submit_mid, conv_id, ticket_no, ctx,
                         ai_feedback=False, ai_result_quote="", ai_result_detail=""):
    """在工单提出后查找我司客服/顾问反馈的工单处理结果/进展；规则优先，AI 证据需回溯真实消息。"""
    base_ts = int(submit_time or 0)
    if not base_ts:
        return None

    def _valid(m, require_regex):
        if m["is_revoke"]:
            return False
        txt = (m["text"] or "").strip()
        if not txt:
            return False
        sender = (m["sender"] or "").strip()
        if not sender:
            return False
        if conv_id and m["conversation_id"] and m["conversation_id"] != conv_id:
            return False
        t = int(m["send_time"] or 0)
        if t < base_ts - 60 or t > base_ts + TICKET_RESULT_WINDOW:
            return False
        if submit_mid and m["message_id"] == submit_mid and not is_ticket_result_reply(txt):
            return False
        if not _submit_reply_sender_ok(sender, txt, ctx):
            return False
        if require_regex:
            if is_ticket_result_reply(txt):
                return True
            if ticket_no and ticket_no.lower() in txt.lower() and re.search(
                    r"结果|处理|修复|解决|排期|版本|反馈|回复|进度|已|确认", txt):
                return True
            return False
        if is_ticket_result_reply(txt):
            return True
        if ticket_no and ticket_no.lower() in txt.lower():
            return True
        return bool(re.search(r"工单|单号|修复|解决|排期|版本|复现|处理|反馈|研发|技术|开发|定位|结果", txt))

    hit = None
    for m in msgs:
        if _valid(m, True):
            hit = m
            break
    result_detail = None
    if hit is not None:
        result_detail = (hit["text"] or "").strip()[:300]
    elif ai_feedback and (ai_result_quote or "").strip():
        am = _match_msg(ai_result_quote, msgs)
        if am is not None and _valid(am, False):
            hit = am
            result_detail = ((ai_result_detail or "").strip() or (am["text"] or "").strip())[:300]
    if hit is None:
        return None
    return {
        "result_detail": result_detail,
        "result_quote": (hit["text"] or "").strip()[:200],
        "result_sender": (hit["sender"] or "").strip()[:60],
        "result_time": int(hit["send_time"] or 0),
        "result_evidence_message_id": hit["message_id"],
    }


def _clean_tickets(raw_tickets, msgs, ctx, now_ts):
    """清洗模型抽出的 Bug 工单：只保留客户反馈 Bug 且能验证我司已提工单的条目。"""
    out = []
    if not isinstance(raw_tickets, list):
        return out
    for t in raw_tickets[:20]:
        if not isinstance(t, dict):
            continue
        title = str(t.get("title") or t.get("bug_title") or "").strip()[:40]
        detail = str(t.get("detail") or t.get("bug_detail") or "").strip()[:300]
        quote = str(t.get("quote") or "").strip()[:200]
        if not title and detail:
            title = detail[:18]
        if not title:
            continue
        text_all = " ".join([title, detail, quote])
        if not BUG_ISSUE_RE.search(text_all):
            continue
        mm = _match_msg(quote, msgs) if quote else None
        report_time = int(mm["send_time"] or 0) if mm else (_parse_ts(t.get("quote_time")) or now_ts)
        quote_sender = (t.get("quote_sender") or (mm["sender"] if mm else "") or "").strip()[:60]
        report_conv = mm["conversation_id"] if mm else ""
        report_mid = mm["message_id"] if mm else None
        try:
            conf = float(t.get("confidence") or 0.7)
        except Exception:
            conf = 0.7
        conf = max(0.0, min(1.0, conf))
        submit_hit = detect_ticket_submit(
            msgs, mm, report_time, ctx,
            ai_submitted=_truthy(t.get("ticket_submitted")),
            ai_reply_quote=str(t.get("ticket_reply_quote") or t.get("submit_reply_quote") or "").strip()[:200],
        )
        if not submit_hit:
            continue  # 只记录已提工单的 Bug，未提工单的不进入工单看板
        ticket_no = sanitize_ticket_no(t.get("ticket_no")) or submit_hit.get("ticket_no") or ""
        severity = normalize_ticket_severity(t.get("severity"), text_all)
        res_hit = detect_ticket_result(
            msgs, submit_hit["submit_time"], submit_hit["submit_evidence_message_id"],
            submit_hit.get("submit_conversation_id") or report_conv, ticket_no, ctx,
            ai_feedback=_truthy(t.get("result_feedback")),
            ai_result_quote=str(t.get("result_quote") or t.get("result_reply_quote") or "").strip()[:200],
            ai_result_detail=str(t.get("result_detail") or "").strip()[:300],
        )
        if not ticket_no and res_hit:
            ticket_no = extract_ticket_no(res_hit.get("result_quote") or "")
        out.append({
            "conversation_id": submit_hit.get("submit_conversation_id") or report_conv or "",
            "title": title,
            "detail": detail or (mm["text"][:300] if mm else ""),
            "severity": severity,
            "ticket_no": ticket_no,
            "quote": quote or ((mm["text"] or "")[:200] if mm else detail[:200]),
            "quote_sender": quote_sender,
            "report_time": report_time,
            "report_evidence_message_id": report_mid,
            "submit_evidence": submit_hit["submit_evidence"],
            "submit_sender": submit_hit["submit_sender"],
            "submit_time": submit_hit["submit_time"],
            "submit_evidence_message_id": submit_hit["submit_evidence_message_id"],
            "result_status": "已反馈" if res_hit else "待反馈",
            "result_detail": res_hit["result_detail"] if res_hit else "",
            "result_quote": res_hit["result_quote"] if res_hit else "",
            "result_sender": res_hit["result_sender"] if res_hit else "",
            "result_time": res_hit["result_time"] if res_hit else None,
            "result_evidence_message_id": res_hit["result_evidence_message_id"] if res_hit else None,
            "confidence": conf,
        })
    return out


def _ticket_norm(s):
    return re.sub(r"[\s\W_]+", "", (s or "").lower(), flags=re.UNICODE)


def _find_ticket_match(item, rows):
    """在同客户已有工单中查找可合并的记录（原话/消息/工单号/文本相似度）。"""
    if not rows:
        return None
    for r in rows:
        if item.get("report_evidence_message_id") and item["report_evidence_message_id"] == r.get("report_evidence_message_id"):
            return r
        if item.get("submit_evidence_message_id") and item["submit_evidence_message_id"] == r.get("submit_evidence_message_id"):
            return r
        if item.get("ticket_no") and r.get("ticket_no") and item["ticket_no"].lower() == str(r["ticket_no"]).lower():
            return r
    qn = _ticket_norm(item.get("quote"))
    if len(qn) >= 8:
        for r in rows:
            rn = _ticket_norm(r.get("quote"))
            if len(rn) >= 8 and (qn[:24] in rn or rn[:24] in qn):
                return r
    best, best_score = None, 0.0
    t1, d1 = _ticket_norm(item.get("title")), _ticket_norm(item.get("detail"))
    for r in rows:
        t2, d2 = _ticket_norm(r.get("title")), _ticket_norm(r.get("detail"))
        ts = difflib.SequenceMatcher(None, t1, t2).ratio() if t1 and t2 else 0.0
        ds = difflib.SequenceMatcher(None, d1, d2).ratio() if d1 and d2 else 0.0
        score = max(ts, 0.55 * ts + 0.45 * ds)
        if score > best_score:
            best, best_score = r, score
    return best if best_score >= 0.6 else None


def _merge_tickets(c, cid, items, msgs, ctx, now_ts):
    """把本次识别到的工单合并进 ticket 表（保留历史记录与已反馈结果），并用聊天继续更新处理结果。"""
    rows = [dict(r) for r in c.execute("SELECT * FROM ticket WHERE customer_id=? ORDER BY id", (cid,)).fetchall()]
    for item in items:
        match = _find_ticket_match(item, rows)
        if match is not None:
            m = dict(match)
            if item.get("title"):
                m["title"] = item["title"]
            if item.get("detail"):
                m["detail"] = item["detail"]
            if item.get("severity"):
                m["severity"] = item["severity"]
            if item.get("ticket_no"):
                m["ticket_no"] = item["ticket_no"]
            if item.get("conversation_id"):
                m["conversation_id"] = item["conversation_id"]
            for k in ("quote", "quote_sender", "submit_evidence", "submit_sender"):
                if item.get(k):
                    m[k] = item[k]
            for k in ("report_time", "report_evidence_message_id", "submit_time", "submit_evidence_message_id"):
                if item.get(k):
                    m[k] = item[k]
            if item.get("result_status") == "已反馈" and item.get("result_time") and (
                    not m.get("result_time") or int(item["result_time"]) >= int(m["result_time"])):
                for k in ("result_status", "result_detail", "result_quote", "result_sender",
                          "result_time", "result_evidence_message_id"):
                    m[k] = item.get(k)
            if item.get("confidence"):
                m["confidence"] = item["confidence"]
            m["updated_at"] = now_ts
            c.execute(
                """UPDATE ticket SET conversation_id=?, title=?, detail=?, severity=?, ticket_no=?, quote=?, quote_sender=?,
                          report_time=?, report_evidence_message_id=?, submit_evidence=?, submit_sender=?, submit_time=?,
                          submit_evidence_message_id=?, result_status=?, result_detail=?, result_quote=?, result_sender=?,
                          result_time=?, result_evidence_message_id=?, confidence=?, updated_at=? WHERE id=?""",
                (m.get("conversation_id") or "", m.get("title") or "", m.get("detail") or "", m.get("severity") or "中",
                 m.get("ticket_no") or "", m.get("quote") or "", m.get("quote_sender") or "", m.get("report_time"),
                 m.get("report_evidence_message_id"), m.get("submit_evidence") or "", m.get("submit_sender") or "",
                 m.get("submit_time"), m.get("submit_evidence_message_id"), m.get("result_status") or "待反馈",
                 m.get("result_detail") or "", m.get("result_quote") or "", m.get("result_sender") or "",
                 m.get("result_time"), m.get("result_evidence_message_id"), m.get("confidence") or 0.7, now_ts, m["id"]),
            )
            for i, r in enumerate(rows):
                if r["id"] == m["id"]:
                    rows[i] = m
                    break
        else:
            cur = c.execute(
                """INSERT INTO ticket(customer_id, conversation_id, title, detail, severity, ticket_no, quote, quote_sender,
                          report_time, report_evidence_message_id, submit_evidence, submit_sender, submit_time,
                          submit_evidence_message_id, result_status, result_detail, result_quote, result_sender,
                          result_time, result_evidence_message_id, confidence, created_at, updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (cid, item.get("conversation_id") or "", item.get("title") or "", item.get("detail") or "",
                 item.get("severity") or "中", item.get("ticket_no") or "", item.get("quote") or "",
                 item.get("quote_sender") or "", item.get("report_time"), item.get("report_evidence_message_id"),
                 item.get("submit_evidence") or "", item.get("submit_sender") or "", item.get("submit_time"),
                 item.get("submit_evidence_message_id"), item.get("result_status") or "待反馈",
                 item.get("result_detail") or "", item.get("result_quote") or "", item.get("result_sender") or "",
                 item.get("result_time"), item.get("result_evidence_message_id"), item.get("confidence") or 0.7,
                 now_ts, now_ts),
            )
            row = dict(item)
            row["id"] = cur.lastrowid
            row["customer_id"] = cid
            row["result_status"] = row.get("result_status") or "待反馈"
            row["confidence"] = row.get("confidence") or 0.7
            rows.append(row)
    # 后续分析：即使模型未再次抽出该工单，也从新同步的聊天记录里继续识别处理结果/进展
    cur_rows = [dict(r) for r in c.execute("SELECT * FROM ticket WHERE customer_id=?", (cid,)).fetchall()]
    for ex in cur_rows:
        if not ex.get("submit_time"):
            continue
        hit = detect_ticket_result(
            msgs, ex["submit_time"], ex.get("submit_evidence_message_id"),
            ex.get("conversation_id") or "", ex.get("ticket_no") or "", ctx,
        )
        if not hit:
            continue
        if ex.get("result_time") and int(ex["result_time"]) >= int(hit["result_time"]):
            continue
        c.execute(
            """UPDATE ticket SET result_status='已反馈', result_detail=?, result_quote=?, result_sender=?, result_time=?,
                      result_evidence_message_id=?, updated_at=? WHERE id=?""",
            (hit["result_detail"], hit["result_quote"], hit["result_sender"], hit["result_time"],
             hit["result_evidence_message_id"], now_ts, ex["id"]),
        )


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

    # 分析时刷新 KP：只用本地成员缓存 + 聊天发言人（不再逐群调 wecom-local 拉成员，避免分析被 2~3 秒/群的 attach 拖慢）
    try:
        members.refresh_members(cid, best_effort=True, api=False)
        cust = db.q1("SELECT * FROM customer WHERE id=?", (cid,)) or cust
    except Exception:
        traceback.print_exc()
    submit_ctx = _service_submit_context(cid, msgs)

    provider = (settings.get("provider") or "doubao").lower()
    if provider == "mock":
        data = mock_analyze(cust, msgs)
        model_tag = "mock（演示）"
    else:
        content = llm.chat(settings, build_prompt(cust, convs, msgs))
        data = parse_json_content(content["content"])
        model_tag = "%s / %s" % (provider, content.get("model") or settings.get("model") or "")
        # 模型根据上下文识别关键决策人角色（运营 / 供应链 / 财务 / 老板 / IT），合并进 KP 后再做需求反馈角色映射
        kp_items = data.get("key_people") or data.get("kp_roles") or []
        if isinstance(kp_items, list) and kp_items:
            try:
                members.apply_kp_roles(cid, kp_items, msgs=msgs)
                cust = db.q1("SELECT * FROM customer WHERE id=?", (cid,)) or cust
            except Exception:
                traceback.print_exc()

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
        title = (r.get("title") or "").strip()[:30] or (r.get("detail") or "")[:18]
        if not title:
            continue
        pri = str(r.get("priority") or "P2").upper()
        if pri not in ("P0", "P1", "P2"):
            pri = "P2"
        quote = (r.get("quote") or "").strip()[:200]
        mm = _match_msg(quote, msgs)
        quote_sender = (r.get("quote_sender") or (mm["sender"] if mm else "") or "").strip()
        quote_time = mm["send_time"] if mm else (_parse_ts(r.get("quote_time")) or now_ts)
        try:
            conf = float(r.get("confidence") or 0.7)
        except Exception:
            conf = 0.7
        conf = max(0.0, min(1.0, conf))
        detail = (r.get("detail") or "").strip()[:300]
        item = {
            "kind": kind, "category": cat, "title": title, "detail": detail,
            "priority": pri, "quote": quote, "quote_sender": quote_sender,
            "quote_time": quote_time,
            "evidence_message_id": mm["message_id"] if mm else None,
            "confidence": conf,
            "module_page": "", "region": "", "feedback_role": "", "platform": "",
            "competitor": "", "quick_type": "", "feedback_desc": "",
            "submit_status": "", "submit_evidence": "", "submit_sender": "", "submit_time": None,
            "submit_evidence_message_id": None,
        }
        if kind == "implementation":
            if cat not in IMPL_CATS:
                item["category"] = "基础配置"
            if item["category"] == "培训赋能" and not _training_need_ok(title, detail, quote, conf):
                continue
            reqs.append(item)
        else:
            # 产品功能需求：只用「产品功能需求」一个类别，严格过滤 Bug / 性能 / 吐槽 / 工单 / 纯修复
            item["category"] = "产品功能需求"
            if not _feature_need_ok(title, detail, quote, conf):
                continue
            text_for_page = " ".join([title, detail, quote])
            module_page = feishu_form.normalize_module_page(r.get("module_page"), text_for_page)
            raw_role = str(r.get("feedback_role") or "").strip()
            customer_dict = dict(cust)
            role_opt, role_desc = feishu_form._infer_role({"quote_sender": quote_sender}, customer_dict)
            if raw_role:
                feedback_role = feishu_form.normalize_role(raw_role)
                role_desc = feedback_role if feedback_role != "其他" else "客户方成员"
            else:
                feedback_role = feishu_form.normalize_role(role_opt)
                if feedback_role == "其他":
                    role_desc = "客户方成员"
            platform = feishu_form.normalize_platform(r.get("platform"))
            if not platform:
                platform = feishu_form._infer_platform(
                    {"title": title, "detail": detail, "quote": quote}, customer_dict)
            region = feishu_form.normalize_region(r.get("region")) if str(r.get("region") or "").strip() else feishu_form._infer_region(customer_dict)
            competitor = feishu_form.normalize_competitor(r.get("competitor") or "无")
            quick_type = feishu_form.normalize_quick_type(r.get("quick_type"))
            feedback_desc = feishu_form._build_description(
                {"title": title, "detail": detail, "category": "产品功能需求", "quote": quote},
                role_desc, module_page)[:1000]
            item.update({
                "module_page": module_page,
                "region": region,
                "feedback_role": feedback_role,
                "platform": platform,
                "competitor": competitor,
                "quick_type": quick_type,
                "feedback_desc": feedback_desc,
            })
            submit_hit = detect_service_submit(
                msgs, mm, quote_time, submit_ctx,
                ai_submitted=_truthy(r.get("service_submitted")),
                ai_reply_quote=str(r.get("service_reply_quote") or "").strip()[:200],
            )
            if submit_hit:
                item.update({
                    "submit_status": "客服已提需求",
                    "submit_evidence": submit_hit["submit_evidence"],
                    "submit_sender": submit_hit["submit_sender"],
                    "submit_time": submit_hit["submit_time"],
                    "submit_evidence_message_id": submit_hit["submit_evidence_message_id"],
                })
            else:
                item["submit_status"] = "待提需求"
            reqs.append(item)

    # ---- 清洗群内 Bug 工单（只保留客户反馈 Bug 且能验证我司已提工单的）
    ticket_items = _clean_tickets(data.get("tickets") or [], msgs, submit_ctx, now_ts)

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

    # ---- 落库（覆盖该客户上次分析结果；失败回滚，避免删掉旧结果却写不进去）
    c = db.conn()
    try:
        c.execute("DELETE FROM requirement WHERE customer_id=?", (cid,))
        c.execute("DELETE FROM competitor_signal WHERE customer_id=?", (cid,))
        for r in reqs:
            c.execute(
                """INSERT INTO requirement(customer_id, kind, category, title, detail, priority, status, quote, quote_sender, quote_time, evidence_message_id, confidence, created_at, module_page, region, feedback_role, platform, competitor, quick_type, feedback_desc, submit_status, submit_evidence, submit_sender, submit_time, submit_evidence_message_id)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (cid, r["kind"], r["category"], r["title"], r["detail"], r["priority"], "待确认", r["quote"],
                 r["quote_sender"], r["quote_time"], r["evidence_message_id"], r["confidence"], now_ts,
                 r.get("module_page", ""), r.get("region", ""), r.get("feedback_role", ""), r.get("platform", ""),
                 r.get("competitor", ""), r.get("quick_type", ""), r.get("feedback_desc", ""),
                 r.get("submit_status", ""), r.get("submit_evidence", ""), r.get("submit_sender", ""),
                 r.get("submit_time"), r.get("submit_evidence_message_id")),
            )
        for k in comps:
            c.execute(
                """INSERT INTO competitor_signal(customer_id, competitor, level, quote, quote_sender, occurred_at, evidence_message_id, confidence, suggestion, created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (cid, k["competitor"], k["level"], k["quote"], k["quote_sender"], k["occurred_at"], k["evidence_message_id"], k["confidence"], k["suggestion"], now_ts),
            )
        _merge_tickets(c, cid, ticket_items, msgs, submit_ctx, now_ts)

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
    except Exception:
        try:
            c.rollback()
        except Exception:
            pass
        raise
    kp_count = len(db.jload(dict(cust).get("kp"), []) or [])
    ticket_count = db.q1("SELECT COUNT(*) n FROM ticket WHERE customer_id=?", (cid,))["n"]
    return {"id": cid, "status": "ok", "needs": len(reqs), "comps": len(comps), "tickets": ticket_count,
            "health": health, "kp_count": kp_count}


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
    if failed and ok == 0:
        jobs.finish(jid, "failed", error=errs[0] if errs else "全部失败", result=result)
    else:
        jobs.finish(jid, "done", result=result)
