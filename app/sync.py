# -*- coding: utf-8 -*-
"""同步：① 会话列表 → 客户（群名解析 + 同 ID 合并）② 按时间窗拉取消息（串行，wecom-local 限制）。"""
import datetime
import threading
import time

import analyze
import db
import jobs
import members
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
    rows = []
    latest = 0
    for m in msgs:
        mid = m.get("message_id")
        if mid is None:
            continue
        st = int(m.get("send_time") or 0)
        latest = max(latest, st)
        text = m.get("display_text") or m.get("text") or m.get("summary_content") or ""
        sender = m.get("sender_display") or m.get("normal_user_name") or m.get("sender_name") or m.get("name") or "未知"
        rows.append((mid, conv_id, customer_id, sender, m.get("sender_id"), st, text, m.get("content_type") or 1, 1 if m.get("is_revoke") else 0))
    n = len(rows)
    if rows:
        db.exmany(
            """INSERT INTO message(message_id, conversation_id, customer_id, sender, sender_id, send_time, text, content_type, is_revoke)
               VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT(message_id) DO UPDATE SET text=excluded.text, is_revoke=excluded.is_revoke""",
            rows,
        )
    if latest:
        db.ex("UPDATE conversation SET last_message_time=MAX(COALESCE(last_message_time,0), ?) WHERE conversation_id=?", (latest, conv_id))
    return n


def fetch_messages(conv_id, since, max_pages=None):
    """拉取单个群 since 之后的消息（按时间倒序翻页，遇旧消息即停）。

    max_pages=None 表示不设页数上限：一直翻到超出时间窗 / 没有更早消息为止
    （拉「全部历史」或自定义长时段时要用到）；仍保留 2000 页安全帽 + 翻页无进展保护。

    macOS 优化：wecom-local 每次调用都要重新 attach LLDB，固定开销约 2~3 秒。
    `history -n 0` 可一次返回该群全部本地可见消息，因此 7 天及更长的时间窗直接单次拉取后
    在本地按 since 过滤（180 天 / 全部历史不再每 100/500 条重复 attach）；今日等短时间窗
    仍按页拉取最新窗口，避免不必要地传输整群历史。
    """
    page = getattr(wecom, "PAGE_SIZE", 100)
    if getattr(wecom, "FULL_HISTORY_ONCE", False) and (since <= 0 or since <= db.now() - 2 * 86400):
        d = wecom.history(conv_id, limit=0, offset=0)
        msgs = d.get("messages") or []
        out = [m for m in msgs if int(m.get("send_time") or 0) >= since]
        if max_pages:
            out = out[-(int(max_pages) * page):]
        return out
    cap = (max_pages or 2000) * page
    batch = []
    offset = 0
    prev_first_id = None
    while offset < cap:
        d = wecom.history(conv_id, limit=page, offset=offset)
        msgs = d.get("messages") or []
        if not msgs:
            break
        first_id = msgs[0].get("message_id")
        if offset > 0 and first_id is not None and first_id == prev_first_id:
            break                       # 数据源忽略 offset，返回同一页 → 防止死循环
        prev_first_id = first_id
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


def _uptodate(synced_last_id, last_message_id, synced_since, since):
    """上次拉取后群的最新消息 ID 没变、且上次覆盖的窗口不短于本次 → 本次可以跳过这个群。"""
    if synced_last_id is None or last_message_id is None:
        return False
    if int(synced_last_id) != int(last_message_id):
        return False
    if synced_since is None or int(synced_since) > int(since):
        return False
    return True


def scope_since(scope):
    """sync scope → since 时间戳。

    scope: today（今日 0 点起）| all（全部历史，since=0）| "<N>d"（近 N 天，如 7d/30d/90d/365d）
    | "days:<N>"（自定义近 N 天，前端自定义时长用这个）。
    """
    now = db.now()
    s = (scope or "today").strip().lower()
    if s == "today":
        return _today_start()
    if s in ("all", "history", "full"):
        return 0
    if s.startswith("days:"):
        s = s[5:]
    elif s.endswith("d"):
        s = s[:-1]
    else:
        return now - 7 * 86400
    try:
        n = int(s)
    except Exception:
        return now - 7 * 86400
    n = max(1, min(n, 36500))           # 1 天 ~ 100 年
    return now - n * 86400


def scope_label(scope):
    """给进度/结果文案用的范围名称。"""
    s = (scope or "today").strip().lower()
    if s == "scan":
        return "仅扫描群名"
    if s == "today":
        return "今日"
    if s in ("all", "history", "full"):
        return "全部历史"
    if s.startswith("days:"):
        return "近 %s 天" % s[5:]
    if s.endswith("d") and s[:-1].isdigit():
        return "近 %s 天" % s[:-1]
    return s


def sync_messages(scope="today", job_id=None):
    """按时间窗拉消息。scope: today | all | <N>d | days:<N>

    增量：wecom-local 每次调用都要重新 attach 企微（约 2.5s，且只能串行），所以对
    「群最新消息 ID 自上次同步以来没变、且上次覆盖的时间窗不短于本次」的群直接跳过，
    只拉有新消息的群。首次升级后 synced_last_id 为空，会完整走一遍，之后就是增量的。
    拉「全部历史」时每群会一直翻页到最早一条消息（fetch_messages 不设页数上限）。
    """
    since = scope_since(scope)
    now = db.now()

    rows = db.q(
        """SELECT c.conversation_id, c.customer_id, c.name, c.last_message_id,
                  c.synced_last_id, c.synced_since, c.last_message_time
           FROM conversation c WHERE c.customer_id IS NOT NULL
             AND (c.last_message_time IS NULL OR c.last_message_time >= ?)
           ORDER BY c.last_message_time DESC""",
        (since,),
    )
    pending = [r for r in rows if not _uptodate(r["synced_last_id"], r["last_message_id"], r["synced_since"], since)]
    skipped = len(rows) - len(pending)
    total = len(pending)
    if job_id:
        if total:
            jobs.update(job_id, total=total, done=0, failed=0,
                        detail="同步消息 0/%d%s" % (total, ("（跳过 %d 个无新消息群）" % skipped) if skipped else ""))
        else:
            jobs.update(job_id, total=0, done=0, failed=0,
                        detail=("无新消息，跳过 %d 个群" % skipped) if skipped else "没有需要拉取消息的群")

    done = 0
    failed = 0
    saved = 0
    errors = []
    touched = []            # 本次拉到新消息的客户（供「同步并分析」自动触发分析）
    seen_cust = set()
    batch_fetch = getattr(wecom, "fetch_histories", None)
    if callable(batch_fetch) and pending:
        # Windows：wecom-agent 每次调用都要重新取密钥 + 解密整库（固定 ~30s），逐群调用会让
        # 每个群都付一次这笔开销；这里把多个群合并成一次调用，只取一次密钥、只解密一次。
        chunk_size = max(1, int(getattr(wecom, "BATCH_MAX_CONVS", 120) or 120))
        for start in range(0, total, chunk_size):
            chunk = pending[start:start + chunk_size]
            if job_id:
                jobs.update(job_id, total=total, done=done, failed=failed,
                            detail="批量读取聊天记录（%d-%d / %d 个群）…" % (start + 1, start + len(chunk), total))
            reqs = [{
                "conversation_id": row["conversation_id"],
                "since": since,
                "max_pages": None,
                "page_size": getattr(wecom, "PAGE_SIZE", 100),
            } for row in chunk]
            try:
                got = batch_fetch(reqs) or {}
            except Exception as e:
                msg = str(e) or e.__class__.__name__
                for row in chunk:
                    failed += 1
                    if len(errors) < 3:
                        errors.append(msg)
                    done += 1
                    if job_id:
                        jobs.update(job_id, done=done, failed=failed, detail="同步消息 %d/%d" % (done, total))
                if wecom.is_fatal_error(msg):
                    raise wecom.WecomError(msg)
                continue
            for row in chunk:
                cid = row["conversation_id"]
                item = got.get(cid)
                if item is None:
                    err = "批量读取未返回该群结果"
                elif item.get("error"):
                    err = str(item.get("error"))
                else:
                    try:
                        saved += _save_messages(row["customer_id"], cid, item.get("messages") or [])
                    except Exception as e:
                        err = str(e) or e.__class__.__name__
                    else:
                        db.ex(
                            "UPDATE conversation SET synced_last_id=?, synced_since=? WHERE conversation_id=?",
                            (row["last_message_id"], since, cid),
                        )
                        if row["customer_id"] not in seen_cust:
                            seen_cust.add(row["customer_id"])
                            touched.append(row["customer_id"])
                        done += 1
                        if job_id:
                            jobs.update(job_id, done=done, failed=failed, detail="同步消息 %d/%d" % (done, total))
                        continue
                failed += 1
                if len(errors) < 3:
                    errors.append(err)
                done += 1
                if job_id:
                    jobs.update(job_id, done=done, failed=failed, detail="同步消息 %d/%d" % (done, total))
                if wecom.is_fatal_error(err):
                    raise wecom.WecomError(err)
    else:
        for row in pending:
            try:
                batch = fetch_messages(row["conversation_id"], since)
                saved += _save_messages(row["customer_id"], row["conversation_id"], batch)
            except Exception as e:
                failed += 1
                msg = str(e) or e.__class__.__name__
                if len(errors) < 3:
                    errors.append(msg)
                done += 1
                if job_id:
                    jobs.update(job_id, done=done, failed=failed, detail="同步消息 %d/%d" % (done, total))
                # 权限不足 / 数据源不可用 / 企微没开等是全局性错误：立即中止，避免空跑数百个群还误报成功
                if wecom.is_fatal_error(msg):
                    raise wecom.WecomError(msg)
                continue
            # 只有拉取成功才标记「已同步到 last_message_id」；失败的群下次还会重试
            db.ex(
                "UPDATE conversation SET synced_last_id=?, synced_since=? WHERE conversation_id=?",
                (row["last_message_id"], since, row["conversation_id"]),
            )
            if row["customer_id"] not in seen_cust:
                seen_cust.add(row["customer_id"])
                touched.append(row["customer_id"])
            done += 1
            if job_id:
                jobs.update(job_id, done=done, failed=failed, detail="同步消息 %d/%d" % (done, total))
    if total and failed == total:
        raise wecom.WecomError("全部 %d 个群同步失败：%s" % (total, errors[0] if errors else "未知错误"))
    # 同步聊天记录后立即刷新客户侧 KP（纯本地：成员缓存 + 聊天发言人统计，不额外调企微接口）
    kp_updated = 0
    for cid in touched:
        try:
            r = members.refresh_members(cid, best_effort=True, api=False)
            if r.get("kp"):
                kp_updated += 1
        except Exception:
            continue
    try:
        bp = members.backfill_empty_kp(api=False)
        kp_updated += int(bp.get("updated") or 0)
    except Exception:
        pass
    return {"groups": total, "skipped": skipped, "saved": saved, "failed": failed, "errors": errors, "since": since,
            "customer_ids": touched, "kp_updated": kp_updated}


def sync_customer(cid, days=14):
    """单独同步一个客户的群消息（近 days 天）。"""
    try:
        days = int(days)
    except Exception:
        days = 14
    days = max(1, min(36500, days))
    since = db.now() - days * 86400
    convs = db.q("SELECT conversation_id, last_message_id FROM conversation WHERE customer_id=?", (cid,))
    saved = 0
    failed = 0
    errors = []
    batch_fetch = getattr(wecom, "fetch_histories", None)
    if callable(batch_fetch) and convs:
        chunk_size = max(1, int(getattr(wecom, "BATCH_MAX_CONVS", 120) or 120))
        for start in range(0, len(convs), chunk_size):
            chunk = convs[start:start + chunk_size]
            try:
                got = batch_fetch([{
                    "conversation_id": r["conversation_id"],
                    "since": since,
                    "max_pages": None,
                    "page_size": getattr(wecom, "PAGE_SIZE", 100),
                } for r in chunk]) or {}
            except Exception as e:
                msg = str(e) or e.__class__.__name__
                if wecom.is_fatal_error(msg):
                    raise wecom.WecomError(msg)
                failed += len(chunk)
                if len(errors) < 3:
                    errors.append(msg)
                continue
            for r in chunk:
                item = got.get(r["conversation_id"])
                if item is None:
                    err = "批量读取未返回该群结果"
                elif item.get("error"):
                    err = str(item.get("error"))
                else:
                    try:
                        saved += _save_messages(cid, r["conversation_id"], item.get("messages") or [])
                    except Exception as e:
                        err = str(e) or e.__class__.__name__
                    else:
                        db.ex(
                            "UPDATE conversation SET synced_last_id=?, synced_since=? WHERE conversation_id=?",
                            (r["last_message_id"], since, r["conversation_id"]),
                        )
                        continue
                failed += 1
                if len(errors) < 3:
                    errors.append(err)
                if wecom.is_fatal_error(err):
                    raise wecom.WecomError(err)
    else:
        for r in convs:
            try:
                batch = fetch_messages(r["conversation_id"], since)
                saved += _save_messages(cid, r["conversation_id"], batch)
            except Exception as e:
                failed += 1
                msg = str(e) or e.__class__.__name__
                if len(errors) < 3:
                    errors.append(msg)
                if wecom.is_fatal_error(msg):
                    raise wecom.WecomError(msg)
                continue
            db.ex(
                "UPDATE conversation SET synced_last_id=?, synced_since=? WHERE conversation_id=?",
                (r["last_message_id"], since, r["conversation_id"]),
            )
    if convs and failed == len(convs):
        raise wecom.WecomError("该客户的 %d 个群全部同步失败：%s" % (len(convs), errors[0] if errors else "未知错误"))
    try:
        members.refresh_members(cid, best_effort=True, api=False)
    except Exception:
        pass
    return {"groups": len(convs), "saved": saved, "failed": failed, "errors": errors}


def run_sync_job(jid, scope="today", analyze_after=False):
    """后台线程入口：先刷新会话（客户识别），再拉消息。

    analyze_after=True 时，同步结束后对「本次拉到新消息的客户」自动启动一个 AI 分析任务，
    job.result.analyze_job_id 返回该分析任务 id（前端接着轮询它）。
    """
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
        jobs.update(jid, detail="会话扫描完成，开始拉取消息（%s）…" % scope_label(scope), done=0)
        msg_stat = sync_messages(scope, jid)
        dur = db.now() - started
        skip_txt = (" · 跳过 %d 个无新消息群" % msg_stat["skipped"]) if msg_stat.get("skipped") else ""
        kp_txt = (" · 更新 KP %d 家" % msg_stat["kp_updated"]) if msg_stat.get("kp_updated") else ""
        fail_txt = ""
        if msg_stat.get("failed"):
            first_err = (msg_stat.get("errors") or [""])[0]
            fail_txt = " · 失败 %d 个群%s" % (msg_stat["failed"], ("（%s）" % first_err[:120]) if first_err else "")
        detail = "【%s】扫描 %d 会话 · 命中 %d 个领星群 · 客户 %d 家 · 新增消息 %d 条%s%s%s · 耗时 %ds" % (
            scope_label(scope), conv_stat["scanned"], conv_stat["matched"],
            db.q1("SELECT COUNT(*) c FROM customer")["c"], msg_stat["saved"], skip_txt, kp_txt, fail_txt, dur,
        )
        db.ex("INSERT INTO sync_log(kind,started_at,finished_at,status,detail) VALUES(?,?,?,?,?)", (scope, started, db.now(), "done", detail))
        res = {**conv_stat, **msg_stat, "detail": detail, "scope_label": scope_label(scope)}
        analyze_ids = (msg_stat.get("customer_ids") or []) if (analyze_after and scope != "scan") else []
        if analyze_after and not analyze_ids:
            res["analyze_note"] = "本次没有新消息，无需重新分析"
        if analyze_ids:
            running = jobs.latest("analyze")
            if running and running.get("status") == "running":
                res["analyze_note"] = "已有分析任务在进行中，本次未重复启动"
            else:
                jid2 = jobs.create("analyze", len(analyze_ids), "同步完成，准备分析 %d 家客户…" % len(analyze_ids))
                res["analyze_job_id"] = jid2
                res["analyze_total"] = len(analyze_ids)
                threading.Thread(target=analyze.run_analysis_job, args=(jid2, analyze_ids), daemon=True).start()
        jobs.finish(jid, "done", result=res)
    except Exception as e:
        db.ex("INSERT INTO sync_log(kind,started_at,finished_at,status,detail) VALUES(?,?,?,?,?)", (scope, started, db.now(), "failed", str(e)[:400]))
        jobs.finish(jid, "failed", error=str(e))
