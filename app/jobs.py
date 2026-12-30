# -*- coding: utf-8 -*-
"""后台任务（同步 / 分析）的内存状态表，供前端轮询进度。"""
import threading
import time
import uuid

_LOCK = threading.Lock()
JOBS = {}


def create(jtype, total=0, detail=""):
    jid = "j-" + uuid.uuid4().hex[:10]
    with _LOCK:
        JOBS[jid] = {
            "id": jid,
            "type": jtype,          # sync | analyze
            "status": "running",    # running | done | failed
            "total": total,
            "done": 0,
            "failed": 0,
            "detail": detail,
            "started_at": int(time.time()),
            "finished_at": None,
            "result": None,
            "error": "",
        }
    return jid


def update(jid, **kw):
    with _LOCK:
        j = JOBS.get(jid)
        if j:
            j.update(kw)


def finish(jid, status="done", result=None, error=""):
    with _LOCK:
        j = JOBS.get(jid)
        if j:
            j["status"] = status
            j["finished_at"] = int(time.time())
            j["result"] = result
            j["error"] = error


def get(jid):
    with _LOCK:
        j = JOBS.get(jid)
        return dict(j) if j else None


def latest(jtype=None):
    with _LOCK:
        items = [dict(v) for v in JOBS.values() if (jtype is None or v["type"] == jtype)]
    items.sort(key=lambda x: x["started_at"] or 0, reverse=True)
    return items[0] if items else None
