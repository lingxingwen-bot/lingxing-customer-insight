# -*- coding: utf-8 -*-
"""群成员缓存 + 客户侧 KP 角色推断。"""
import re

import db
import wecom

ROLE_RULES = [
    ("老板", ["老板", "总经理", "创始人", "董事长", "法人", "总裁", "CEO", "ceo", "股东"]),
    ("财务负责人", ["财务", "会计", "出纳", "CFO", "cfo", "税务"]),
    ("供应链负责人", ["供应链", "采购", "物流", "仓储", "仓库", "仓管", "PMC", "pmc"]),
    ("运营负责人", ["运营", "店长", "电商", "亚马逊", "业务", "销售"]),
    ("IT 对接人", ["IT", "it", "信息", "技术", "系统管理员", "网管"]),
]
ROLE_ORDER = ["老板", "财务负责人", "供应链负责人", "运营负责人", "IT 对接人"]


def infer_role(text):
    t = text or ""
    for role, kws in ROLE_RULES:
        for kw in kws:
            if kw in t:
                return role
    return "成员"


def is_internal_member(name, display, real_name=""):
    t = (name or "") + (display or "") + (real_name or "")
    return "领星" in t or "ASINKING" in t.upper() or "asinking" in t.lower()


def refresh_members(cid, force=False, best_effort=False):
    """拉取客户所有群的成员（有缓存则直接读缓存），并更新 customer.kp。

    best_effort=True 时单个群拉取失败会跳过该群、继续处理其它群（用于分析流程自动刷新 KP）。
    """
    convs = db.q("SELECT conversation_id, name FROM conversation WHERE customer_id=?", (cid,))
    fetched = 0
    fail_convs = 0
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
            role = "领星" if internal else infer_role(name + " " + real_name)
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
    # 去重：同一个 display 只留一个角色
    by_display = {}
    for r in rows:
        disp = r["display"] or r["name"]
        if not disp or disp.startswith("*") or disp.startswith("＊"):
            continue  # 跳过被脱敏的群昵称（如 **光）
        role = r["role"] or "成员"
        if disp not in by_display or (by_display[disp]["role"] == "成员" and role != "成员"):
            by_display[disp] = {"name": disp, "role": role}
    people = list(by_display.values())
    people.sort(key=lambda p: (ROLE_ORDER.index(p["role"]) if p["role"] in ROLE_ORDER else 99, p["name"]))
    kp = [p for p in people if p["role"] != "成员"][:6]
    if not kp:
        kp = people[:3]
    db.ex("UPDATE customer SET kp=?, updated_at=? WHERE id=?", (db.jdump(kp), db.now(), cid))
    return {"kp": kp, "member_count": len(people), "fetched_convs": fetched, "failed_convs": fail_convs}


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
