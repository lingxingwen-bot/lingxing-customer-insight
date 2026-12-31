# -*- coding: utf-8 -*-
"""SQLite 存储 + 本地设置（data/app.db、data/settings.json）。"""
import json
import os
import sqlite3
import threading
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("CI_DATA_DIR") or os.path.join(ROOT, "data")
DB_PATH = os.path.join(DATA_DIR, "app.db")
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")

_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS customer (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  alias TEXT DEFAULT '',
  grade TEXT DEFAULT '',
  stage TEXT DEFAULT '实施中',
  owner TEXT DEFAULT '',
  region TEXT DEFAULT '',
  address TEXT DEFAULT '',
  lat REAL,
  lng REAL,
  geo_level TEXT DEFAULT '',
  geo_label TEXT DEFAULT '',
  geo_city TEXT DEFAULT '',
  geo_district TEXT DEFAULT '',
  geo_src TEXT DEFAULT '',
  geo_at INTEGER,
  platforms TEXT DEFAULT '[]',
  logistics TEXT DEFAULT '[]',
  modules TEXT DEFAULT '[]',
  category TEXT DEFAULT '',
  sites TEXT DEFAULT '',
  kp TEXT DEFAULT '[]',
  health INTEGER,
  status TEXT DEFAULT '',
  needs INTEGER DEFAULT 0,
  comp TEXT DEFAULT '',
  summary TEXT DEFAULT '',
  model TEXT DEFAULT '',
  analyzed_at INTEGER,
  created_at INTEGER,
  updated_at INTEGER
);

CREATE TABLE IF NOT EXISTS conversation (
  conversation_id TEXT PRIMARY KEY,
  customer_id TEXT,
  name TEXT,
  kind TEXT DEFAULT '服务群',
  members INTEGER DEFAULT 0,
  last_message_id INTEGER,
  last_message_time INTEGER,
  created_time INTEGER,
  source TEXT DEFAULT '群名解析',
  updated_at INTEGER,
  synced_last_id INTEGER,
  synced_since INTEGER
);
CREATE INDEX IF NOT EXISTS idx_conv_customer ON conversation(customer_id);

CREATE TABLE IF NOT EXISTS message (
  message_id INTEGER PRIMARY KEY,
  conversation_id TEXT,
  customer_id TEXT,
  sender TEXT,
  sender_id INTEGER,
  send_time INTEGER,
  text TEXT,
  content_type INTEGER DEFAULT 1,
  is_revoke INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_msg_customer_time ON message(customer_id, send_time);

CREATE TABLE IF NOT EXISTS member (
  conversation_id TEXT NOT NULL,
  name TEXT DEFAULT '',
  display TEXT DEFAULT '',
  is_internal INTEGER DEFAULT 0,
  role TEXT DEFAULT '',
  PRIMARY KEY (conversation_id, name, display)
);

CREATE TABLE IF NOT EXISTS requirement (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id TEXT,
  kind TEXT DEFAULT 'implementation',
  category TEXT DEFAULT '',
  title TEXT DEFAULT '',
  detail TEXT DEFAULT '',
  priority TEXT DEFAULT 'P2',
  status TEXT DEFAULT '待确认',
  quote TEXT DEFAULT '',
  quote_sender TEXT DEFAULT '',
  quote_time INTEGER,
  evidence_message_id INTEGER,
  confidence REAL DEFAULT 0.7,
  created_at INTEGER,
  module_page TEXT DEFAULT '',
  region TEXT DEFAULT '',
  feedback_role TEXT DEFAULT '',
  platform TEXT DEFAULT '',
  competitor TEXT DEFAULT '',
  quick_type TEXT DEFAULT '',
  feedback_desc TEXT DEFAULT '',
  submit_status TEXT DEFAULT '',
  submit_evidence TEXT DEFAULT '',
  submit_sender TEXT DEFAULT '',
  submit_time INTEGER,
  submit_evidence_message_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_req_customer ON requirement(customer_id);

CREATE TABLE IF NOT EXISTS ticket (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id TEXT,
  conversation_id TEXT DEFAULT '',
  title TEXT DEFAULT '',
  detail TEXT DEFAULT '',
  severity TEXT DEFAULT '中',
  ticket_no TEXT DEFAULT '',
  quote TEXT DEFAULT '',
  quote_sender TEXT DEFAULT '',
  report_time INTEGER,
  report_evidence_message_id INTEGER,
  submit_evidence TEXT DEFAULT '',
  submit_sender TEXT DEFAULT '',
  submit_time INTEGER,
  submit_evidence_message_id INTEGER,
  result_status TEXT DEFAULT '待反馈',
  result_detail TEXT DEFAULT '',
  result_quote TEXT DEFAULT '',
  result_sender TEXT DEFAULT '',
  result_time INTEGER,
  result_evidence_message_id INTEGER,
  confidence REAL DEFAULT 0.7,
  created_at INTEGER,
  updated_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_ticket_customer ON ticket(customer_id);
CREATE INDEX IF NOT EXISTS idx_ticket_submit_time ON ticket(submit_time);

CREATE TABLE IF NOT EXISTS competitor_signal (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id TEXT,
  competitor TEXT DEFAULT '',
  level INTEGER DEFAULT 1,
  quote TEXT DEFAULT '',
  quote_sender TEXT DEFAULT '',
  occurred_at INTEGER,
  evidence_message_id INTEGER,
  confidence REAL DEFAULT 0.7,
  suggestion TEXT DEFAULT '',
  created_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_comp_customer ON competitor_signal(customer_id);

CREATE TABLE IF NOT EXISTS sentiment_day (
  customer_id TEXT NOT NULL,
  date TEXT NOT NULL,
  idx INTEGER DEFAULT 70,
  pos REAL DEFAULT 0,
  neg REAL DEFAULT 0,
  neg_topic TEXT DEFAULT '',
  quote TEXT DEFAULT '',
  msg_count INTEGER DEFAULT 0,
  PRIMARY KEY (customer_id, date)
);

CREATE TABLE IF NOT EXISTS sync_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT,
  started_at INTEGER,
  finished_at INTEGER,
  status TEXT,
  detail TEXT DEFAULT ''
);
"""

DEFAULT_SETTINGS = {
    "provider": "doubao",
    "base_url": "https://ark.cn-beijing.volces.com/api/v3",
    "model": "",
    "api_key": "",
    "temperature": 0.1,
    "max_workers": 6,
    "sync_workers": 1,
    # 仅 Windows 数据源（wecom-agent）使用，macOS 忽略
    "wecom_agent_dir": "",
    "wecom_data_dir": "",
    # 首次启动引导是否已展示（v0.24.0）
    "onboarding_seen": False,
    # 客户地图：高德 Web 服务 Key（可选，用于详细地址精准地理编码；不填则用内置区县中心点近似定位）
    "amap_key": "",
}


def conn():
    c = getattr(_local, "conn", None)
    if c is None:
        os.makedirs(DATA_DIR, exist_ok=True)
        c = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=30000")
        _local.conn = c
    return c


def close_thread():
    """关闭当前线程的 SQLite 连接（HTTP 短连接线程结束前调用，避免连接堆积）。"""
    c = getattr(_local, "conn", None)
    if c is not None:
        try:
            c.close()
        except Exception:
            pass
        _local.conn = None


def init():
    c = conn()
    c.executescript(SCHEMA)
    # 轻量迁移：老库补列（synced_last_id / synced_since 用于增量同步，见 sync.py）
    cols = {r[1] for r in c.execute("PRAGMA table_info(conversation)").fetchall()}
    if "synced_last_id" not in cols:
        c.execute("ALTER TABLE conversation ADD COLUMN synced_last_id INTEGER")
    if "synced_since" not in cols:
        c.execute("ALTER TABLE conversation ADD COLUMN synced_since INTEGER")
    # 客户地区（手工表格导入 / 客户 360 编辑，用于同地区培训排期）
    # 以及客户详细地址 + 地图地理编码缓存（v0.26.0 客户地图）
    cust_cols = {r[1] for r in c.execute("PRAGMA table_info(customer)").fetchall()}
    for col, typ in (
        ("region", "TEXT DEFAULT ''"),
        ("address", "TEXT DEFAULT ''"),
        ("lat", "REAL"),
        ("lng", "REAL"),
        ("geo_level", "TEXT DEFAULT ''"),
        ("geo_label", "TEXT DEFAULT ''"),
        ("geo_city", "TEXT DEFAULT ''"),
        ("geo_district", "TEXT DEFAULT ''"),
        ("geo_src", "TEXT DEFAULT ''"),
        ("geo_at", "INTEGER"),
    ):
        if col not in cust_cols:
            c.execute("ALTER TABLE customer ADD COLUMN %s %s" % (col, typ))
    # 产品功能需求字段（与飞书需求收集表字段对齐）
    req_cols = {r[1] for r in c.execute("PRAGMA table_info(requirement)").fetchall()}
    for col, typ in (
        ("module_page", "TEXT DEFAULT ''"),
        ("region", "TEXT DEFAULT ''"),
        ("feedback_role", "TEXT DEFAULT ''"),
        ("platform", "TEXT DEFAULT ''"),
        ("competitor", "TEXT DEFAULT ''"),
        ("quick_type", "TEXT DEFAULT ''"),
        ("feedback_desc", "TEXT DEFAULT ''"),
        # 产品功能需求 · 客服是否已帮客户提需求（聊天自动识别）
        ("submit_status", "TEXT DEFAULT ''"),
        ("submit_evidence", "TEXT DEFAULT ''"),
        ("submit_sender", "TEXT DEFAULT ''"),
        ("submit_time", "INTEGER"),
        ("submit_evidence_message_id", "INTEGER"),
    ):
        if col not in req_cols:
            c.execute("ALTER TABLE requirement ADD COLUMN %s %s" % (col, typ))
    # 老库已有产品功能需求没有识别记录，统一按「待提需求」展示，等待下次分析更新
    c.execute("UPDATE requirement SET submit_status='待提需求' WHERE kind='optimization' AND (submit_status IS NULL OR TRIM(submit_status)='')")
    c.commit()


def q(sql, params=()):
    return conn().execute(sql, params).fetchall()


def q1(sql, params=()):
    return conn().execute(sql, params).fetchone()


def ex(sql, params=()):
    c = conn()
    cur = c.execute(sql, params)
    c.commit()
    return cur


def exmany(sql, seq):
    """批量写入（executemany）并提交一次：全量历史消息入库时提速用。"""
    c = conn()
    cur = c.executemany(sql, seq)
    c.commit()
    return cur


def jdump(v):
    try:
        return json.dumps(v, ensure_ascii=False)
    except Exception:
        return "[]"


def jload(s, default=None):
    if not s:
        return default if default is not None else []
    try:
        return json.loads(s)
    except Exception:
        return default if default is not None else []


def load_settings():
    s = dict(DEFAULT_SETTINGS)
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                s.update(json.load(f) or {})
        except Exception:
            pass
    return s


def save_settings(s):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)
    try:
        os.chmod(SETTINGS_PATH, 0o600)
    except Exception:
        pass


def mask_key(key):
    if not key:
        return ""
    if len(key) <= 8:
        return "••••"
    return key[:6] + "••••" + key[-4:]


def now():
    return int(time.time())
