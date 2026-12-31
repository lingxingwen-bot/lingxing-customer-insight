#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wecom-agent Windows 批量消息读取助手（由构建期补丁后的 run.ps1 `sync-batch` 分支调用）。

背景：run.ps1 每次调用都会重新扫描 WXWork 进程内存取数据库密钥，并把 300MB 级的
message.db 整库重新解密，单次固定开销约 30 秒。同步一个群调用一次 `chat` 会让每个群
都重复支付这笔开销（几十个群就需要几十分钟）。本脚本在同一个进程里只取一次密钥
（run.ps1 通过 stdin 传入）、只解密一次，然后按请求文件里的群逐个读取时间窗内的消息，
把结果写到响应 JSON 文件，供应用批量入库。

调用方式（只接受 stdin 第一行的 32 位 hex 密钥）：
    wecom_batch.py <request.json> <response.json>
请求：{"requests": [{"conversation_id": "...", "since": 0, "max_pages": null, "page_size": 500}]}
响应：{"results": {conversation_id: {"messages": [...]} | {"error": "..."}}}
"""
import json
import os
import sys

# 内置便携 Python 带有 ._pth（隔离模式），不会自动把脚本目录加进 sys.path；
# 与 vendor wecom_win.py 一样显式补上当前目录和 decrypt 目录。
_H = os.path.dirname(os.path.abspath(__file__))
for _p in (_H, os.path.dirname(_H)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_store(key):
    """解密 user.db / message.db 并构造 MessageStore（跳过 session.db 与全表会话名映射）。

    app 侧只需要按 conversation_id 取消息、用 sender 显示发送者；会话名不参与入库。
    """
    import wecom_win as ww
    from local_query import MessageStore

    users = {}
    u = ww.decrypt_db("user.db", key)
    if u:
        try:
            for r in u.execute("SELECT id, name FROM user_table"):
                if r[1]:
                    users[str(r[0])] = r[1]
            try:
                for r in u.execute("SELECT wxid, name FROM wechat_contactV1"):
                    if r[1] and r[1] != "-":
                        users.setdefault(str(r[0]), r[1])
            except Exception:
                pass
        finally:
            u.close()
    info = ww.decrypt_db("message.db", key)
    if info is None:
        sys.exit("缺 message.db")
    return MessageStore(info, users=users, conversations={}, platform="windows",
                        sender=lambda sid: ww.res_sender(sid, users))


def _compact(row):
    """只保留 app wecom_win._map_message 需要的字段，减小响应 JSON 体积。"""
    return {
        "local_id": row.get("local_id"),
        "send_time": row.get("send_time"),
        "content": row.get("content") or "",
        "sender": row.get("sender") or "",
        "sender_id": row.get("sender_id"),
        "type_code": row.get("type_code") or 0,
    }


def _fetch_one(store, cid, since, page_size=500, max_pages=2000):
    """按时间倒序读取一个群 since 之后的消息（与 app.sync.fetch_messages 的语义一致）。"""
    page = max(1, min(int(page_size or 500), 2000))
    cap = max(1, min(int(max_pages or 2000), 2000)) * page
    out = []
    offset = 0
    prev_first_id = None
    while offset < cap:
        rows = []
        for row in store.iter_messages(
            conversation=cid,
            since=(since if since and since > 0 else None),
            descending=True,
            limit=page,
            offset=offset,
        ):
            rows.append(_compact(row))
            if len(rows) >= page:
                break
        if not rows:
            break
        first_id = rows[0].get("local_id")
        if offset > 0 and first_id is not None and first_id == prev_first_id:
            break                       # 数据源忽略 offset 返回同一页 → 防止死循环
        prev_first_id = first_id
        out.extend(rows)
        if len(rows) < page:
            break
        offset += page
    return out


def _run_batch(key, req):
    store = _load_store(key)
    results = {}
    try:
        items = req.get("requests") if isinstance(req, dict) else None
        if not isinstance(items, list):
            raise ValueError("批处理请求格式错误：缺少 requests")
        for i, item in enumerate(items):
            item = item if isinstance(item, dict) else {}
            cid = str(item.get("conversation_id") or "").strip()
            if not cid:
                results["__invalid_%d__" % i] = {"error": "conversation_id 不能为空"}
                continue
            if cid in results:
                continue
            try:
                since = int(item.get("since") or 0)
                mp = item.get("max_pages")
                max_pages = int(mp) if mp is not None else 2000
                page_size = int(item.get("page_size") or 500)
                results[cid] = {"messages": _fetch_one(store, cid, since, page_size, max_pages)}
            except Exception as e:
                results[cid] = {"error": (str(e) or e.__class__.__name__)[:300]}
    finally:
        try:
            store.conn.close()
        except Exception:
            pass
    return results


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2:
        sys.stderr.write("usage: wecom_batch.py <request.json> <response.json>\n")
        return 2
    req_path, resp_path = argv[0], argv[1]
    try:
        line = sys.stdin.readline(128).strip().lstrip("\ufeff")
        key = bytes.fromhex(line)
    except Exception:
        sys.stderr.write("key 必须 16 字节(32 hex)")
        return 2
    if len(key) != 16:
        sys.stderr.write("key 必须 16 字节(32 hex)")
        return 2
    try:
        with open(req_path, "r", encoding="utf-8-sig") as f:
            req = json.load(f)
    except Exception as e:
        sys.stderr.write("读取批处理请求失败：%s" % e)
        return 2
    try:
        results = _run_batch(key, req)
    except SystemExit:
        raise
    except Exception as e:
        sys.stderr.write(str(e) or e.__class__.__name__)
        return 1
    tmp = resp_path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"results": results}, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, resp_path)
    except Exception as e:
        sys.stderr.write("写入批处理结果失败：%s" % e)
        return 1
    print(json.dumps({"ok": True, "groups": len(results)}, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
