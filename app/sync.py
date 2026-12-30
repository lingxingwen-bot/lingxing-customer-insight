# -*- coding: utf-8 -*-
"""同步：① 会话列表 → 客户（群名解析 + 同 ID 合并）② 按时间窗拉取消息（串行，wecom-local 限制）。"""
import datetime
import time

import db
import jobs
import parser
import wecom


def _today_start():
    tz = datetime.timezone(datetime.timedelta(hours=8))
    d = datetime.datetime.now(tz).date()
    return int(datetime.datetime(d.year, d.month, d.day, tzinfo=tz).timestamp())


def sync_conversations():
    """刷新会话列表，解析群名 → 客户 + 群。返回统计。"""
    convs = wecom.conversations()
    now = db.now()
    scanned = 0
    matched = 0
    new_customers = 0
    pending = 0
    for c in convs:
        scanned += 1
        if c.get("conversation_type") != 2:
            continue
        name = c.get("conversation_name") or ""
        cid_conv = c.get("conversation_id") or ""
        p = parser.parse_group(name, cid_conv)
        if not p:
            continue
        matched += 1
        cid = p["customer_id"]
        row = db.q1("SELECT id, name FROM customer WHERE id=?", (cid,))
        if not row:
            db.ex(
                "INSERT INTO customer(id,name,alias,stage,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                (cid, p["company"], p["company"], "实施中", now, now),
            )
            new_customers += 1
            if not p["has_id"]:
                pending += 1
        elif p["has_id"] and parser.full_match_len(p["company"]) > parser.full_match_len(row["name"]):
            db.ex("UPDATE customer SET name=?, updated_at=? WHERE id=?", (p["company"], now, cid))

        db.ex(
            """INSERT INTO conversation(conversation_id, customer_id, name, kind, last_message_id, last_message_time, created_time, source, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT(conversation_id) DO UPDATE SET
                 customer_id=excluded.customer_id, name=excluded.name, kind=excluded.kind,
                 last_message_id=excluded.last_message_id, last_message_time=excluded.last_message_time,
                 created_time=excluded.created_time, updated_at=excluded.updated_at""",
            (
                cid_conv, cid, name, p["kind"], c.get("last_message_id"), c.get("modify_time"),
                c.get("create_time"), "群名解析", now,
            ),
        )
    return {"scanned": scanned, "matched": matched, "new_customers": new_customers, "pending": pending}


def _save_messages(customer_id, conv_id, msgs):
    n = 0
    latest = 0
    for m in msgs:
        mid = m.get("message_id")
        if mid is None:
            continue
        st = int(m.get("send_time") or 0)
        latest = max(latest, st)
        text = m.get("display_text") or m.get("text") or m.get("summary_content") or ""
        sender = m.get("sender_display") or m.get("normal_user_name") or m.get("sender_name") or m.get("name") or "未知"
        db.ex(
            """INSERT INTO message(message_id, conversation_id, customer_id, sender, sender_id, send_time, text, content_type, is_revoke)
               VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT(message_id) DO UPDATE SET text=excluded.text, is_revoke=excluded.is_revoke""",
            (mid, conv_id, customer_id, sender, m.get("sender_id"), st, text, m.get("content_type") or 1, 1 if m.get("is_revoke") else 0),
        )
        n += 1
    if latest:
        db.ex("UPDATE conversation SET last_message_time=MAX(COALESCE(last_message_time,0), ?) WHERE conversation_id=?", (latest, conv_id))
    return n


def fetch_messages(conv_id, since, max_pages=5):
    """拉取单个群 since 之后的消息（按时间倒序翻页，遇旧消息即停）。"""
    page = getattr(wecom, "PAGE_SIZE", 100)
    batch = []
    offset = 0
    while offset < max_pages * page:
        d = wecom.history(conv_id, limit=page, offset=offset)
        msgs = d.get("messages") or []
        if not msgs:
            break
        hit_old = False
        for m in msgs:
            if int(m.get("send_time") or 0) >= since:
                batch.append(m)
            else:
                hit_old = True
        if hit_old or len(msgs) < page:
            break
        offset += page
    return batch


def sync_messages(scope="today", job_id=None):
    """按时间窗拉消息。scope: today | 7d | 30d | all"""
    now = db.now()
    if scope == "today":
        since = _today_start()
    elif scope == "7d":
        since = now - 7 * 86400
    elif scope == "30d":
        since = now - 30 * 86400
    else:
        since = 0

    convs = db.q(
        """SELECT c.conversation_id, c.customer_id, c.name, c.last_message_time
           FROM conversation c WHERE c.customer_id IS NOT NULL
             AND (c.last_message_time IS NULL OR c.last_message_time >= ?)
           ORDER BY c.last_message_time DESC""",
        (since,),
    )
    total = len(convs)
    if job_id:
        jobs.update(job_id, total=total, done=0, failed=0, detail="同步消息 0/%d" % total)

    done = 0
    failed = 0
    saved = 0
    for row in convs:
        try:
            batch = fetch_messages(row["conversation_id"], since)
            saved += _save_messages(row["customer_id"], row["conversation_id"], batch)
        except Exception:
            failed += 1
        done += 1
        if job_id:
            jobs.update(job_id, done=done, failed=failed, detail="同步消息 %d/%d" % (done, total))
    return {"groups": total, "saved": saved, "failed": failed, "since": since}


def sync_customer(cid, days=14):
    """单独同步一个客户的群消息（近 days 天）。"""
    since = db.now() - days * 86400
    convs = db.q("SELECT conversation_id FROM conversation WHERE customer_id=?", (cid,))
    saved = 0
    for r in convs:
        try:
            saved += _save_messages(cid, r["conversation_id"], fetch_messages(r["conversation_id"], since))
        except Exception:
            pass
    return {"groups": len(convs), "saved": saved}


def run_sync_job(jid, scope="today"):
    """后台线程入口：先刷新会话（客户识别），再拉消息。"""
    started = db.now()
    try:
        jobs.update(jid, detail="扫描会话列表 · 群名识别客户…")
        conv_stat = sync_conversations()
        if scope == "scan":
            dur = db.now() - started
            detail = "扫描 %d 会话 · 命中 %d 个领星群 · 客户 %d 家 · 耗时 %ds" % (
                conv_stat["scanned"], conv_stat["matched"],
                db.q1("SELECT COUNT(*) c FROM customer")["c"], dur,
            )
            db.ex("INSERT INTO sync_log(kind,started_at,finished_at,status,detail) VALUES(?,?,?,?,?)", (scope, started, db.now(), "done", detail))
            jobs.update(jid, done=conv_stat["matched"], total=max(1, conv_stat["matched"]))
            jobs.finish(jid, "done", result={**conv_stat, "detail": detail})
            return
        jobs.update(jid, detail="会话扫描完成，开始拉取消息…", done=0)
        msg_stat = sync_messages(scope, jid)
        dur = db.now() - started
        detail = "扫描 %d 会话 · 命中 %d 个领星群 · 客户 %d 家 · 新增消息 %d 条 · 耗时 %ds" % (
            conv_stat["scanned"], conv_stat["matched"],
            db.q1("SELECT COUNT(*) c FROM customer")["c"], msg_stat["saved"], dur,
        )
        db.ex("INSERT INTO sync_log(kind,started_at,finished_at,status,detail) VALUES(?,?,?,?,?)", (scope, started, db.now(), "done", detail))
        jobs.finish(jid, "done", result={**conv_stat, **msg_stat, "detail": detail})
    except Exception as e:
        db.ex("INSERT INTO sync_log(kind,started_at,finished_at,status,detail) VALUES(?,?,?,?,?)", (scope, started, db.now(), "failed", str(e)[:400]))
        jobs.finish(jid, "failed", error=str(e))
