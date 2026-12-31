# -*- coding: utf-8 -*-
"""核心回归测试（不依赖网络 / 企业微信 / 真实 API Key）。

运行：python3 -m unittest discover -s tests -v
"""
import base64
import csv
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import zipfile
import xml.etree.ElementTree as ET
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
sys.path.insert(0, APP)
os.environ["CI_DATA_DIR"] = tempfile.mkdtemp(prefix="ci_test_")
os.environ["CI_NO_BROWSER"] = "1"

import acceptance  # noqa: E402
import analyze  # noqa: E402
import db  # noqa: E402
import geocode  # noqa: E402
import llm  # noqa: E402
import members  # noqa: E402
import reqgroups  # noqa: E402
import sync  # noqa: E402
import tablefile  # noqa: E402
import wecom  # noqa: E402
import wecom_win  # noqa: E402
import server as srv  # noqa: E402


def seed():
    db.init()
    now = 1700000000
    db.ex("INSERT INTO customer(id,name,grade,stage,owner,health,status,needs) VALUES(?,?,?,?,?,?,?,?)",
          ("100", "甲客户", "S", "实施中", "张三", 80, "健康", 2))
    db.ex("INSERT INTO customer(id,name,grade,stage,owner,health,status,needs) VALUES(?,?,?,?,?,?,?,?)",
          ("200", "乙客户", "A", "实施中", "", 60, "需关注", 1))
    db.ex("INSERT INTO conversation(conversation_id,customer_id,name,last_message_id,last_message_time) VALUES(?,?,?,?,?)",
          ("conv1", "100", "甲客户-领星ERP服务群", 6, now + 6))
    db.ex("INSERT INTO conversation(conversation_id,customer_id,name,last_message_id,last_message_time) VALUES(?,?,?,?,?)",
          ("conv2", "100", "甲客户-领星ERP实施群", 7, now + 7))
    for i in range(1, 7):
        db.ex("INSERT INTO message(message_id,conversation_id,customer_id,sender,send_time,text) VALUES(?,?,?,?,?,?)",
              (1000 + i, "conv1", "100", "客户-张总", now + i, "消息%d" % i))
    db.ex("""INSERT INTO requirement(customer_id,kind,category,title,detail,priority,status,created_at)
             VALUES(?,?,?,?,?,?,?,?)""", ("100", "implementation", "订单", "新增批量导入", "d", "P0", "待确认", now))
    db.ex("""INSERT INTO requirement(customer_id,kind,category,title,detail,priority,status,created_at)
             VALUES(?,?,?,?,?,?,?,?)""", ("100", "implementation", "订单", "已解决需求", "d", "P0", "已解决", now))
    db.ex("""INSERT INTO requirement(customer_id,kind,category,title,detail,priority,status,created_at)
             VALUES(?,?,?,?,?,?,?,?)""", ("200", "optimization", "广告", "新增广告报表", "d", "P1", "待确认", now))
    db.ex("INSERT INTO sentiment_day(customer_id,date,idx) VALUES(?,?,?)", ("100", "2026-12-30", 90))
    db.ex("INSERT INTO sentiment_day(customer_id,date,idx) VALUES(?,?,?)", ("100", "2026-12-31", 70))
    db.ex("INSERT INTO sentiment_day(customer_id,date,idx) VALUES(?,?,?)", ("200", "2026-12-30", 50))


class ServerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        seed()
        cls.httpd = srv.ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = "http://127.0.0.1:%d" % cls.port

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def req(self, method, path, body=None, headers=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        h = {"Content-Type": "application/json"}
        h.update(headers or {})
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(r, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_messages_pagination_and_validation(self):
        code, d = self.req("GET", "/api/customers/100/messages?limit=2&offset=0")
        self.assertEqual(code, 200)
        self.assertEqual([m["text"] for m in d["items"]], ["消息5", "消息6"])
        self.assertTrue(d["has_more"])
        code, d = self.req("GET", "/api/customers/100/messages?limit=2&offset=2")
        self.assertEqual([m["text"] for m in d["items"]], ["消息3", "消息4"])
        code, d = self.req("GET", "/api/customers/100/messages?limit=-1")
        self.assertEqual(code, 200)
        self.assertEqual(len(d["items"]), 1)  # 负数不再变成 SQLite 的无上限
        code, _ = self.req("GET", "/api/customers/100/messages?limit=abc")
        self.assertEqual(code, 400)
        code, _ = self.req("GET", "/api/customers/100/messages?offset=x")
        self.assertEqual(code, 400)

    def test_messages_focus_around_evidence_message(self):
        # 从需求「查看原话」跳转：返回原话附近的消息窗口，且原话在窗口内
        code, d = self.req("GET", "/api/customers/100/messages?limit=2&focus=1003")
        self.assertEqual(code, 200)
        self.assertEqual(d["focus_id"], 1003)
        self.assertEqual([m["message_id"] for m in d["items"]], [1003, 1004])
        self.assertEqual(d["offset"], 2)
        self.assertTrue(d["has_more"])
        # 加载更早消息按 offset 连续往前，不重复不遗漏
        code, d2 = self.req("GET", "/api/customers/100/messages?limit=300&offset=%d" % (d["offset"] + len(d["items"])))
        self.assertEqual(code, 200)
        self.assertEqual([m["message_id"] for m in d2["items"]], [1001, 1002])
        # 非法/不存在的原话消息返回 400，而不是返回无关消息
        code, _ = self.req("GET", "/api/customers/100/messages?focus=999999")
        self.assertEqual(code, 400)
        code, _ = self.req("GET", "/api/customers/100/messages?focus=abc")
        self.assertEqual(code, 400)
        # 原话不属于该客户（或已被过滤）也返回 400
        code, _ = self.req("GET", "/api/customers/200/messages?focus=1003")
        self.assertEqual(code, 400)

    def test_import_owner_empty_keeps_and_clear_word_clears(self):
        code, _ = self.req("POST", "/api/customers/import", {"rows": [{"id": "100", "owner": "李四"}]})
        self.assertEqual(code, 200)
        self.req("POST", "/api/customers/import", {"rows": [{"id": "100", "owner": ""}]})
        _, d = self.req("GET", "/api/customers/100")
        self.assertEqual(d["customer"]["owner"], "李四")
        self.req("POST", "/api/customers/import", {"rows": [{"id": "100", "owner": "无"}]})
        _, d = self.req("GET", "/api/customers/100")
        self.assertEqual(d["customer"]["owner"], "")
        # 恢复，避免影响其他用例
        db.ex("UPDATE customer SET owner='张三' WHERE id='100'")

    def test_owner_filter_sort_export_and_patch(self):
        # 筛选：按实施负责人 / 未分配
        code, d = self.req("GET", "/api/customers?owner=" + urllib.parse.quote("张三"))
        self.assertEqual(code, 200)
        self.assertEqual([x["id"] for x in d["items"]], ["100"])
        self.assertIn("张三", d["owners"])
        code, d = self.req("GET", "/api/customers?owner=__none__")
        self.assertEqual(code, 200)
        self.assertEqual([x["id"] for x in d["items"]], ["200"])
        # 排序：owner 已加入可排序字段
        code, d = self.req("GET", "/api/customers?sort=owner&order=asc")
        self.assertEqual(code, 200)
        self.assertEqual(len(d["items"]), 2)
        # 导出表头为「实施负责人」，且筛选生效
        req = urllib.request.Request(self.base + "/api/customers/export?owner=" + urllib.parse.quote("张三"))
        with urllib.request.urlopen(req, timeout=10) as resp:
            text = resp.read().decode("utf-8-sig")
        self.assertTrue(text.splitlines()[0].startswith("客户ID,客户名称,客户等级,实施状态,实施负责人,"))
        self.assertIn("甲客户", text)
        self.assertNotIn("乙客户", text)
        # PATCH 修改实施负责人
        code, d = self.req("PATCH", "/api/customers/200", {"owner": " 李四 "})
        self.assertEqual(code, 200)
        self.assertEqual(d["owner"], "李四")
        self.req("PATCH", "/api/customers/200", {"owner": ""})

    def test_acceptance_report_download_fills_only_customer_fields(self):
        import urllib.request
        W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

        def cell_text(tc):
            return "".join(t.text or "" for t in tc.iter(W + "t"))

        req = urllib.request.Request(self.base + "/api/customers/100/acceptance-report")
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type", "")
            cd = resp.headers.get("Content-Disposition", "")
        self.assertEqual(ctype, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        self.assertIn("attachment;", cd)
        self.assertIn(urllib.parse.quote("领星ERP项目验收报告-100甲客户.docx"), cd)

        z = zipfile.ZipFile(io.BytesIO(raw))
        self.assertIsNone(z.testzip())
        root = ET.fromstring(z.read("word/document.xml"))
        body = root.find(W + "body")
        paragraphs = ["".join(t.text or "" for t in p.iter(W + "t")) for p in body.findall(W + "p")]
        self.assertEqual(paragraphs[0], "领星ERP项目验收报告-100 甲客户")
        self.assertIn("领星ERP项目验收报告", paragraphs)  # 封面大标题保持模板原文
        grp = [x for x in paragraphs if x.startswith("专属售后微信群：")]
        self.assertEqual(grp, ["专属售后微信群：【甲客户-领星ERP实施群】【甲客户-领星ERP服务群】"])
        party = [x for x in paragraphs if "甲方：" in x][0]
        self.assertIn("甲方：甲客户", party)
        self.assertIn("乙方：深圳市领星网络科技有限公司", party)

        tables = body.findall(W + "tbl")
        self.assertEqual(len(tables), 3)
        # 实施项目概览：完成时间全部留空
        for tr in tables[0].findall(W + "tr")[1:]:
            self.assertEqual(cell_text(tr.findall(W + "tc")[-1]).strip(), "")
        # 验收内容：是否解决全部留空
        for tr in tables[1].findall(W + "tr")[1:]:
            self.assertEqual(cell_text(tr.findall(W + "tc")[-1]).strip(), "")
        # 项目评价：评价结果与建议全部留空
        for tr in tables[2].findall(W + "tr")[1:]:
            cells = tr.findall(W + "tc")
            self.assertEqual(cell_text(cells[1]).strip(), "")
            self.assertEqual(cell_text(cells[2]).strip(), "")
        # 签字日期保留空白模板
        self.assertTrue(any("年" in x and "月" in x and "日" in x for x in paragraphs))

        # 不存在的客户返回 404
        code, _ = self.req("GET", "/api/customers/no-such-customer/acceptance-report")
        self.assertEqual(code, 404)

        # 没有同步到群信息时保留模板占位，不报错
        raw2 = acceptance.build_report("9009", "测试公司", [])
        root2 = ET.fromstring(zipfile.ZipFile(io.BytesIO(raw2)).read("word/document.xml"))
        p2 = ["".join(t.text or "" for t in p.iter(W + "t")) for p in root2.find(W + "body").findall(W + "p")]
        self.assertIn("专属售后微信群：【         领星ERP售后服务群】", p2)
        self.assertEqual(p2[0], "领星ERP项目验收报告-9009 测试公司")

    def test_requirements_time_filter_and_stats(self):
        # 产生时间优先取原话时间 quote_time；按日期区间、类别、优先级筛选，并返回按日统计
        import datetime
        tz = datetime.timezone(datetime.timedelta(hours=8))

        def ts(y, m, d, hh=12):
            return int(datetime.datetime(y, m, d, hh, tzinfo=tz).timestamp())

        rows = [
            (91001, "100", "implementation", "时间筛选-实施-早", "P1", "待确认", ts(2026, 12, 10), ts(2026, 12, 10), None),
            (91002, "100", "implementation", "时间筛选-实施-晚", "P0", "已解决", ts(2026, 12, 20), ts(2026, 12, 20), None),
            (91003, "200", "optimization", "时间筛选-功能-晚", "P2", "待确认", ts(2026, 12, 20), ts(2026, 12, 20), None),
            # quote_time 为空时回退 created_at
            (91004, "200", "optimization", "时间筛选-功能-回退识别时间", "P1", "已确认", ts(2026, 12, 12), None, None),
        ]
        try:
            for rid, cid, kind, title, pri, st, created, quote_time, _ in rows:
                db.ex(
                    "INSERT INTO requirement(id,customer_id,kind,title,priority,status,created_at,quote_time) VALUES(?,?,?,?,?,?,?,?)",
                    (rid, cid, kind, title, pri, st, created, quote_time),
                )
            code, d = self.req("GET", "/api/requirements?kind=implementation&date_from=2026-12-15&date_to=2026-12-20")
            self.assertEqual(code, 200)
            self.assertEqual([x["id"] for x in d["items"]], [91002])
            self.assertEqual(d["stats"]["total"], 1)
            self.assertEqual(d["stats"]["open"], 0)  # 已解决不计入待处理
            self.assertEqual(d["stats"]["p0"], 1)
            self.assertEqual(d["stats"]["customers"], 1)
            # 按日趋势不受产生时间筛选影响：只选 12-15~12-20 时，12-10 的柱子仍在，方便直接切换日期
            day_counts = {x["day"]: x["n"] for x in d["by_day"]}
            self.assertEqual(day_counts.get("2026-12-20"), 1)
            self.assertEqual(day_counts.get("2026-12-10"), 1)
            self.assertEqual(d["kind"], "implementation")

            code, d = self.req("GET", "/api/requirements?kind=optimization&date_from=2026-12-11&date_to=2026-12-20")
            self.assertEqual(code, 200)
            self.assertEqual(sorted(x["id"] for x in d["items"]), [91003, 91004])
            self.assertEqual(d["stats"]["total"], 2)
            self.assertEqual(d["stats"]["open"], 2)
            day_counts = {x["day"]: x["n"] for x in d["by_day"]}
            self.assertEqual(day_counts.get("2026-12-20"), 1)
            self.assertEqual(day_counts.get("2026-12-12"), 1)

            code, d = self.req("GET", "/api/requirements?kind=optimization&date_to=2026-12-12")
            self.assertEqual(code, 200)
            ids = {x["id"] for x in d["items"]}
            self.assertIn(91004, ids)  # 只按结束日期也生效（含当天，含回退 created_at）
            self.assertNotIn(91003, ids)  # 12-20 的需求不在截止日期内
            self.assertGreaterEqual(d["stats"]["total"], len(ids))

            # 点击某一天柱子（date_from=date_to）后，明细只保留当天，但柱状图仍返回其它日期
            code, d = self.req("GET", "/api/requirements?kind=implementation&date_from=2026-12-20&date_to=2026-12-20")
            self.assertEqual(code, 200)
            self.assertEqual([x["id"] for x in d["items"]], [91002])
            day_counts = {x["day"]: x["n"] for x in d["by_day"]}
            self.assertEqual(day_counts.get("2026-12-20"), 1)
            self.assertEqual(day_counts.get("2026-12-10"), 1)

            # 优先级筛选仍然作用于柱状图：P0 的趋势中不出现 P1 的 12-10
            code, d = self.req("GET", "/api/requirements?kind=implementation&priority=P0&date_from=2026-12-01&date_to=2026-12-31")
            self.assertEqual(code, 200)
            self.assertEqual([x["id"] for x in d["items"]], [91002])
            self.assertEqual(d["stats"]["total"], 1)
            day_counts = {x["day"]: x["n"] for x in d["by_day"]}
            self.assertEqual(day_counts.get("2026-12-20"), 1)
            self.assertNotIn("2026-12-10", day_counts)

            for q in ("date_from=2026-13-01", "date_to=2026-02-30", "date_from=2026-12-20&date_to=2026-12-10", "date_from=abc"):
                code, _ = self.req("GET", "/api/requirements?" + q)
                self.assertEqual(code, 400, q)
        finally:
            for rid, *_ in rows:
                db.ex("DELETE FROM requirement WHERE id=?", (rid,))

    def test_onboarding_and_models_api(self):
        orig = db.load_settings()
        try:
            st = db.load_settings()
            st["onboarding_seen"] = False
            st["api_key"] = ""
            db.save_settings(st)

            code, status = self.req("GET", "/api/status")
            self.assertEqual(code, 200)
            self.assertIs(status.get("onboarding_seen"), False)
            code, seen = self.req("POST", "/api/onboarding/seen", {})
            self.assertEqual(code, 200)
            self.assertTrue(seen.get("onboarding_seen"))
            code, status = self.req("GET", "/api/status")
            self.assertIs(status.get("onboarding_seen"), True)

            code, settings = self.req("GET", "/api/settings")
            self.assertEqual(code, 200)
            provs = {p["id"]: p for p in settings["providers"]}
            for pid in ("doubao", "deepseek", "openai", "qwen", "mock"):
                self.assertTrue(provs[pid].get("models"), pid)
                self.assertIn(provs[pid]["default_model"], provs[pid]["models"], pid)
            self.assertEqual(provs["custom"].get("models"), [])

            code, r = self.req("POST", "/api/settings/models", {"provider": "mock"})
            self.assertEqual(code, 200)
            self.assertTrue(r.get("ok"))
            self.assertEqual(r.get("models"), ["mock"])

            code, r = self.req("POST", "/api/settings/models", {"provider": "custom", "base_url": ""})
            self.assertEqual(code, 200)
            self.assertFalse(r.get("ok"))
            self.assertIn("Base URL", r.get("error", ""))

            code, r = self.req("POST", "/api/settings/models", {"provider": "deepseek", "base_url": "https://api.example.com/v1"})
            self.assertEqual(code, 200)
            self.assertFalse(r.get("ok"))
            self.assertIn("API Key", r.get("error", ""))
            self.assertEqual(r.get("models"), ["deepseek-chat", "deepseek-reasoner"])

            with mock.patch.object(llm, "list_models", return_value=["deepseek-chat", "deepseek-v3-new"]):
                code, r = self.req("POST", "/api/settings/models",
                                   {"provider": "deepseek", "base_url": "https://api.example.com/v1", "api_key": "sk-test"})
            self.assertEqual(code, 200)
            self.assertTrue(r.get("ok"))
            self.assertTrue(r.get("live"))
            self.assertEqual(r.get("live_count"), 2)
            self.assertEqual(r.get("models"), ["deepseek-chat", "deepseek-v3-new", "deepseek-reasoner"])
        finally:
            db.save_settings(orig)

    def test_region_import_filter_sort_export_dashboard_and_patch(self):
        created = []
        try:
            # 先只给 100 设置地区：200 应命中「未填写地区」
            code, r = self.req("POST", "/api/customers/import", {"rows": [{"id": "100", "region": " 深圳宝安 "}]})
            self.assertEqual(code, 200)
            self.assertEqual(r["updated"], 1)
            _, d = self.req("GET", "/api/customers/" + "100")
            self.assertEqual(d["customer"]["region"], "深圳宝安")
            # 空白单元格保持原值；明确填「无」才清空
            self.req("POST", "/api/customers/import", {"rows": [{"id": "100", "region": ""}]})
            _, d = self.req("GET", "/api/customers/100")
            self.assertEqual(d["customer"]["region"], "深圳宝安")
            # 第二个客户通过导入写入地区
            code, r = self.req("POST", "/api/customers/import", {"rows": [{"id": "200", "region": "深圳福田"}]})
            self.assertEqual(code, 200)
            self.assertEqual(r["updated"], 1)
            # 列表返回地区去重列表 + 地区多选筛选 + 全局搜索匹配地区
            code, d = self.req("GET", "/api/customers?region=" + urllib.parse.quote("深圳宝安"))
            self.assertEqual(code, 200)
            self.assertEqual([x["id"] for x in d["items"]], ["100"])
            self.assertIn("深圳宝安", d["regions"])
            self.assertIn("深圳福田", d["regions"])
            code, d = self.req("GET", "/api/customers?region=" + urllib.parse.quote("深圳宝安") + "&region=" + urllib.parse.quote("深圳福田"))
            self.assertEqual(sorted(x["id"] for x in d["items"]), ["100", "200"])
            code, d = self.req("GET", "/api/customers?region=__none__")
            self.assertNotIn("100", [x["id"] for x in d["items"]])
            self.assertNotIn("200", [x["id"] for x in d["items"]])
            code, d = self.req("GET", "/api/customers?q=" + urllib.parse.quote("宝安"))
            self.assertEqual([x["id"] for x in d["items"]], ["100"])
            # 地区可排序
            code, d = self.req("GET", "/api/customers?sort=region&order=asc")
            self.assertEqual(code, 200)
            pos = {x["id"]: i for i, x in enumerate(d["items"])}
            self.assertLess(pos["100"], pos["200"])
            # 导出表头包含地区，筛选生效
            req = urllib.request.Request(self.base + "/api/customers/export?region=" + urllib.parse.quote("深圳宝安"))
            with urllib.request.urlopen(req, timeout=10) as resp:
                text = resp.read().decode("utf-8-sig")
            self.assertTrue(text.splitlines()[0].startswith("客户ID,客户名称,客户等级,实施状态,实施负责人,地区,"))
            self.assertIn("甲客户", text)
            self.assertIn("深圳宝安", text)
            self.assertNotIn("乙客户", text)
            # 工作台按地区筛选并返回 regions 供筛选项使用
            code, d = self.req("GET", "/api/dashboard?region=" + urllib.parse.quote("深圳宝安"))
            self.assertEqual(code, 200)
            self.assertEqual(d["counts"]["customers"], 1)
            self.assertIn("深圳宝安", d["regions"])
            # 单个客户 PATCH 修改地区（首尾空白自动去除）
            code, d = self.req("PATCH", "/api/customers/200", {"region": " 深圳南山 "})
            self.assertEqual(code, 200)
            self.assertEqual(d["region"], "深圳南山")
            # 明确填「无」清空地区
            self.req("POST", "/api/customers/import", {"rows": [{"id": "100", "region": "无"}]})
            _, d = self.req("GET", "/api/customers/100")
            self.assertEqual(d["customer"]["region"], "")
        finally:
            db.ex("UPDATE customer SET region='' WHERE id IN ('100','200')")

    def test_training_plan_by_region_and_region_filter(self):
        import datetime
        tz = datetime.timezone(datetime.timedelta(hours=8))
        t = int(datetime.datetime(2026, 12, 30, 12, tzinfo=tz).timestamp())
        req_ids = list(range(94001, 94008))
        cust_ids = ["93011", "93012", "93013"]
        try:
            db.ex("UPDATE customer SET region='深圳宝安' WHERE id='100'")
            db.ex("UPDATE customer SET region='深圳宝安' WHERE id='200'")
            db.ex("INSERT INTO customer(id,name,grade,stage,owner,region) VALUES('93011','宝安丙客户','B','实施中','王五','深圳 宝安')")
            db.ex("INSERT INTO customer(id,name,grade,stage,owner,region) VALUES('93012','福田丁客户','C','实施中','','深圳福田')")
            db.ex("INSERT INTO customer(id,name,grade,stage,owner,region) VALUES('93013','无地区戊客户','D','实施中','','')")
            rows = [
                (94001, "100", "宝安-甲-P0", "P0", "待确认"),
                (94002, "200", "宝安-乙-P1", "P1", "待确认"),
                (94003, "93011", "宝安-丙-P1", "P1", "已确认"),
                (94004, "93011", "宝安-丙-已解决", "P0", "已解决"),
                (94005, "93012", "福田-丁-P2", "P2", "待确认"),
                (94006, "93013", "无地区-戊-P0", "P0", "待确认"),
                (94007, "100", "宝安-甲-P1", "P1", "待提单"),
            ]
            for rid, cid, title, pri, st in rows:
                db.ex(
                    "INSERT INTO requirement(id,customer_id,kind,title,priority,status,created_at,quote_time) VALUES(?,?,?,?,?,?,?,?)",
                    (rid, cid, "implementation", title, pri, st, t, t),
                )

            # 实施培训需求看板 · 地区多选筛选 + 未填写地区
            code, d = self.req("GET", "/api/requirements?kind=implementation&region=" + urllib.parse.quote("深圳宝安"))
            self.assertEqual(code, 200)
            ids = {x["id"] for x in d["items"]}
            # 93011 的地区是带空格的旧数据「深圳 宝安」，精确筛选不命中；地区排期会归并到「深圳宝安」
            self.assertTrue({94001, 94002, 94007}.issubset(ids))
            self.assertNotIn(94003, ids)
            self.assertNotIn(94005, ids)
            self.assertEqual({x["customer_region"] for x in d["items"]}, {"深圳宝安"})
            self.assertIn("深圳宝安", d["regions"])
            code, d = self.req("GET", "/api/requirements?kind=implementation&region=__none__")
            self.assertEqual(code, 200)
            self.assertEqual([x["id"] for x in d["items"]], [94006])
            self.assertEqual(d["items"][0]["customer_region"], "")

            # 智能按地区排期：默认按当前未解决需求生成，按地区归并并优先 P0
            code, d = self.req("GET", "/api/training-plan")
            self.assertEqual(code, 200)
            self.assertTrue(d["ok"])
            self.assertEqual(d["batch_size"], 4)
            groups = {g["region"]: g for g in d["groups"]}
            self.assertIn("深圳宝安", groups)
            self.assertIn("深圳福田", groups)
            self.assertNotIn("深圳 宝安", groups)  # 空白变体归并到同一地区
            g = groups["深圳宝安"]
            self.assertEqual(g["customer_count"], 3)
            # 宝安：本用例 4 条 + seed 里甲客户 1 条未解决实施需求
            self.assertEqual(g["need_count"], 5)
            self.assertEqual((g["p0"], g["p1"]), (2, 3))
            b = g["batches"][0]
            self.assertEqual(b["timing"], "本周优先")
            self.assertEqual([c["customer_id"] for c in b["customers"]], ["100", "200", "93011"])  # P0 -> P1 -> 等级
            self.assertEqual([c["need_count"] for c in b["customers"]], [3, 1, 1])
            cust100_need_ids = [n["id"] for n in b["customers"][0]["needs"]]
            self.assertIn(94001, cust100_need_ids)
            self.assertIn(94007, cust100_need_ids)
            self.assertLess(cust100_need_ids.index(94001), cust100_need_ids.index(94007))
            # 已解决需求不进入排期
            all_need_ids = {n["id"] for g2 in d["groups"] for bt in g2["batches"] for c in bt["customers"] for n in c["needs"]}
            self.assertNotIn(94004, all_need_ids)
            # 无地区客户单独汇总提醒
            self.assertIn("93013", [c["customer_id"] for c in d["missing"]["customers"]])
            self.assertEqual(d["missing"]["customers"][0]["needs"][0]["id"], 94006)
            self.assertGreaterEqual(d["summary"]["missing_customer_count"], 1)
            # 地区按 P0 数量优先排序：P0 的宝安和无地区不应排在纯 P2 的福田之后（无地区不参与地区排名）
            self.assertEqual(d["groups"][0]["region"], "深圳宝安")

            # 继承筛选：region 只看福田 → 无 P0，节奏为下周安排
            code, d = self.req("GET", "/api/training-plan?region=" + urllib.parse.quote("深圳福田"))
            self.assertEqual(code, 200)
            self.assertEqual([g["region"] for g in d["groups"]], ["深圳福田"])
            self.assertEqual(d["groups"][0]["batches"][0]["timing"], "下周安排")
            self.assertEqual(d["groups"][0]["need_count"], 1)
            self.assertEqual(d["missing"]["customer_count"], 0)
            # 继承筛选：priority=P0 → 仅保留 P0 未解决需求
            code, d = self.req("GET", "/api/training-plan?priority=P0")
            p0_ids = {n["id"] for g2 in d["groups"] for bt in g2["batches"] for c in bt["customers"] for n in c["needs"]}
            self.assertIn(94001, p0_ids)
            self.assertNotIn(94004, p0_ids)  # 已解决 P0 不进入排期
            p0_items = [n for g2 in d["groups"] for bt in g2["batches"] for c in bt["customers"] for n in c["needs"]]
            self.assertTrue(all(n["priority"] == "P0" for n in p0_items))
            self.assertIn("93013", [c["customer_id"] for c in d["missing"]["customers"]])
            # 继承筛选：grade=S → 宝安仅甲客户（S 级）
            code, d = self.req("GET", "/api/training-plan?grade=S")
            self.assertEqual([g["region"] for g in d["groups"]], ["深圳宝安"])
            self.assertEqual([c["customer_id"] for c in d["groups"][0]["batches"][0]["customers"]], ["100"])

            # 每场 4 家客户分批：5 家客户 → 第 1 场 4 家（含 P0，本周优先），第 2 场 1 家（P1，本周安排）
            fake = {}
            for i in range(5):
                fake[str(i)] = {"customer_id": str(i), "customer_name": "客户%d" % i, "grade": "S" if i == 4 else "B",
                                "stage": "实施中", "owner": "", "needs": [{"id": i, "title": "需求", "priority": "P0" if i == 4 else "P1", "status": "待确认"}]}
            g5 = srv._training_group_summary("深圳南山", fake)
            self.assertEqual(g5["batch_count"], 2)
            self.assertEqual(len(g5["batches"][0]["customers"]), 4)
            self.assertEqual(g5["batches"][0]["customers"][0]["customer_id"], "4")
            self.assertEqual(g5["batches"][0]["timing"], "本周优先")
            self.assertEqual(g5["batches"][1]["timing"], "本周安排")
        finally:
            for rid in req_ids:
                db.ex("DELETE FROM requirement WHERE id=?", (rid,))
            for cid in cust_ids:
                db.ex("DELETE FROM customer WHERE id=?", (cid,))
            db.ex("UPDATE customer SET region='' WHERE id IN ('100','200')")

    def test_requirement_customer_multi_filters(self):
        # 实施培训需求看板 · 客户等级 / 实施状态 / 实施负责人多选筛选，统计与按日趋势同步收窄
        import datetime
        tz = datetime.timezone(datetime.timedelta(hours=8))

        def ts(y, m, d, hh=12):
            return int(datetime.datetime(y, m, d, hh, tzinfo=tz).timestamp())

        rows = [
            (93001, "100", "实施筛选-甲-30", "P1", "待确认", ts(2026, 12, 30)),
            (93002, "200", "实施筛选-乙-29", "P2", "待确认", ts(2026, 12, 29)),
            (93003, "100", "实施筛选-甲-28", "P0", "已确认", ts(2026, 12, 28)),
        ]
        old_stage_200 = db.q1("SELECT stage FROM customer WHERE id='200'")["stage"]
        try:
            db.ex("UPDATE customer SET stage='已验收' WHERE id='200'")
            for rid, cid, title, pri, st, t in rows:
                db.ex(
                    "INSERT INTO requirement(id,customer_id,kind,title,priority,status,created_at,quote_time) VALUES(?,?,?,?,?,?,?,?)",
                    (rid, cid, "implementation", title, pri, st, t, t),
                )
            base = "/api/requirements?kind=implementation&date_from=2026-12-28&date_to=2026-12-30"

            # 等级多选（S + A）
            code, d = self.req("GET", base + "&grade=S&grade=A")
            self.assertEqual(code, 200)
            self.assertEqual(sorted(x["id"] for x in d["items"]), [93001, 93002, 93003])
            self.assertEqual(d["stats"]["total"], 3)
            self.assertEqual(d["stats"]["customers"], 2)
            day_counts = {x["day"]: x["n"] for x in d["by_day"]}
            for day in ("2026-12-30", "2026-12-29", "2026-12-28"):
                self.assertEqual(day_counts.get(day), 1)

            # 点击某一天柱子后，客户类别筛选仍保留，其它日期也仍留在趋势中
            code, d = self.req("GET", "/api/requirements?kind=implementation&date_from=2026-12-30&date_to=2026-12-30&grade=S&grade=A")
            self.assertEqual(code, 200)
            self.assertEqual([x["id"] for x in d["items"]], [93001])
            day_counts = {x["day"]: x["n"] for x in d["by_day"]}
            self.assertEqual(day_counts.get("2026-12-29"), 1)
            self.assertEqual(day_counts.get("2026-12-28"), 1)

            # 等级 + 实施状态组合（A 级已验收 -> 仅乙客户）
            code, d = self.req("GET", base + "&grade=A&stage=" + urllib.parse.quote("已验收"))
            self.assertEqual(code, 200)
            self.assertEqual([x["id"] for x in d["items"]], [93002])
            self.assertEqual(d["stats"]["total"], 1)
            day_counts = {x["day"]: x["n"] for x in d["by_day"]}
            self.assertEqual(day_counts.get("2026-12-29"), 1)
            self.assertEqual(len(d["by_day"]), 1)

            # 实施负责人：指定人 / 未分配
            code, d = self.req("GET", base + "&owner=" + urllib.parse.quote("张三"))
            self.assertEqual(code, 200)
            self.assertEqual(sorted(x["id"] for x in d["items"]), [93001, 93003])
            self.assertEqual(d["stats"]["total"], 2)
            code, d = self.req("GET", "/api/requirements?kind=implementation&owner=__none__")
            self.assertEqual(code, 200)
            self.assertEqual([x["id"] for x in d["items"]], [93002])
            self.assertIn("张三", d["owners"])

            # 无匹配客户类别时统计和趋势同步为 0 / 空
            code, d = self.req("GET", base + "&grade=S&stage=" + urllib.parse.quote("已验收"))
            self.assertEqual(code, 200)
            self.assertEqual(d["items"], [])
            self.assertEqual(d["stats"]["total"], 0)
            self.assertEqual(d["by_day"], [])
        finally:
            for rid, *_ in rows:
                db.ex("DELETE FROM requirement WHERE id=?", (rid,))
            db.ex("UPDATE customer SET stage=? WHERE id='200'", (old_stage_200,))

    def test_optimization_requirements_group_similar(self):
        # 相同/相似产品功能需求汇总：相似标题合并、跨模块不合并、只对产品功能需求生效
        rows = [
            (92001, "100", "首页增加单SKU在途数量", "P1", "待确认", "全局-首页", 1700000100),
            (92002, "200", "首页支持查看在途SKU数量", "P2", "待确认", "全局-首页", 1700000200),
            (92003, "200", "预警规则增加同比预警", "P2", "已解决", "预警-预警", 1700000150),
            (92004, "100", "预警规则支持同比预警", "P1", "待确认", "预警-预警", 1700000050),
            (92005, "100", "批量导出订单", "P2", "待确认", "采购-采购单", 1700000100),
            (92006, "200", "批量导出采购单", "P2", "待确认", "财务-利润报表", 1700000100),
        ]
        try:
            for rid, cid, title, pri, st, page, ts in rows:
                db.ex(
                    "INSERT INTO requirement(id,customer_id,kind,title,priority,status,module_page,created_at,quote_time) VALUES(?,?,?,?,?,?,?,?,?)",
                    (rid, cid, "optimization", title, pri, st, page, ts, ts),
                )
            code, d = self.req("GET", "/api/requirements?kind=optimization&group=1")
            self.assertEqual(code, 200)
            self.assertGreaterEqual(len(d["groups"]), 3)
            by_id = {}
            for g in d["groups"]:
                for rid in g["ids"]:
                    by_id[rid] = g
            g1 = by_id[92001]
            self.assertEqual(set(g1["ids"]), {92001, 92002})
            self.assertEqual(g1["count"], 2)
            self.assertEqual(g1["customer_count"], 2)
            self.assertEqual(g1["priority"], "P1")
            g2 = by_id[92003]
            self.assertEqual(set(g2["ids"]), {92003, 92004})
            self.assertEqual(g2["priority"], "P1")
            self.assertNotEqual(by_id[92005]["ids"], by_id[92006]["ids"])  # 同通用能力但跨模块不合并
            st = d["stats"]
            self.assertGreaterEqual(st["merged_groups"], 2)
            self.assertGreaterEqual(st["merged_items"], 4)
            self.assertGreaterEqual(st["duplicate_items"], 2)
            self.assertEqual(st["group_count"], len(d["groups"]))
            self.assertEqual(sum(g["count"] for g in d["groups"]), len(d["items"]))
            # 明细模式不返回分组，统计保持为空
            _, d2 = self.req("GET", "/api/requirements?kind=optimization")
            self.assertEqual(d2["groups"], [])
            self.assertEqual(d2["stats"]["merged_groups"], 0)
            # 分组只基于筛选范围内的需求：只看 P1 时，92002(P2) 不参与，92001 成为单条组
            _, d3 = self.req("GET", "/api/requirements?kind=optimization&group=1&priority=P1")
            p1_by_id = {rid: g for g in d3["groups"] for rid in g["ids"]}
            self.assertEqual(p1_by_id[92001]["ids"], [92001])
            self.assertNotIn(92002, p1_by_id)
            # 实施需求即使传 group=1 也不分组
            _, d4 = self.req("GET", "/api/requirements?kind=implementation&group=1")
            self.assertEqual(d4["groups"], [])
            # 模块单元测试：不同说法可识别，同模块通用能力不跨模块
            self.assertGreaterEqual(reqgroups.similarity(
                {"title": "订单列表增加导出按钮", "module_page": "自发货-订单管理"},
                {"title": "订单列表支持导出", "module_page": "自发货-订单管理"}), 0.55)
            self.assertLess(reqgroups.similarity(
                {"title": "批量导出订单", "module_page": "采购-采购单"},
                {"title": "批量导出采购单", "module_page": "财务-利润报表"}), 0.55)
        finally:
            for rid, *_ in rows:
                db.ex("DELETE FROM requirement WHERE id=?", (rid,))

    def test_optimization_submit_status_and_customer_filters(self):
        # 产品功能需求 · 客服已提需求 / 待提需求 + 客户ID / 客户名称 / 客户类别多选筛选
        import datetime
        tz = datetime.timezone(datetime.timedelta(hours=8))

        def ts(y, m, d, hh=12):
            return int(datetime.datetime(y, m, d, hh, tzinfo=tz).timestamp())

        t30, t29, t28 = ts(2026, 12, 30), ts(2026, 12, 29), ts(2026, 12, 28)
        rows = [
            (94001, "100", "订单列表增加导出按钮", "P1", "待确认", "自发货-订单管理", t30, "客服已提需求", "收到，这边帮您提个需求哈", "领星-小美", t30 + 60, 77001),
            (94002, "100", "订单列表支持导出", "P2", "待确认", "自发货-订单管理", t29, "待提需求", "", "", None, None),
            (94003, "200", "预警规则增加同比预警", "P1", "待确认", "预警-预警", t28, "客服已提需求", "已反馈给产品同学", "领星-阿明", t28 + 60, 77003),
            (94004, "200", "利润报表新增毛利率字段", "P2", "待确认", "财务-利润报表", t28, "", "", "", None, None),
        ]
        try:
            for rid, cid, title, pri, st, page, t, sst, sev, ssend, stime, smid in rows:
                db.ex(
                    "INSERT INTO requirement(id,customer_id,kind,title,priority,status,module_page,created_at,quote_time,submit_status,submit_evidence,submit_sender,submit_time,submit_evidence_message_id) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (rid, cid, "optimization", title, pri, st, page, t, t, sst, sev, ssend, stime, smid),
                )
            code, d = self.req("GET", "/api/requirements?kind=optimization&date_from=2026-12-28&date_to=2026-12-30")
            self.assertEqual(code, 200)
            self.assertEqual(sorted(x["id"] for x in d["items"]), [94001, 94002, 94003, 94004])
            self.assertEqual(d["stats"]["submitted"], 2)
            self.assertEqual(d["stats"]["pending"], 2)  # 旧数据空字符串按待提需求统计
            first = [x for x in d["items"] if x["id"] == 94001][0]
            self.assertEqual(first["submit_status"], "客服已提需求")
            self.assertEqual(first["submit_evidence"], "收到，这边帮您提个需求哈")
            self.assertEqual(first["submit_evidence_message_id"], 77001)

            # 客服提单状态筛选：明细、KPI 与趋势同步收窄
            code, d = self.req("GET", "/api/requirements?kind=optimization&date_from=2026-12-28&date_to=2026-12-30&submit_status=" + urllib.parse.quote("客服已提需求"))
            self.assertEqual(code, 200)
            self.assertEqual(sorted(x["id"] for x in d["items"]), [94001, 94003])
            self.assertEqual(d["stats"]["submitted"], 2)
            self.assertEqual(d["stats"]["pending"], 0)
            day_counts = {x["day"]: x["n"] for x in d["by_day"]}
            self.assertEqual(day_counts.get("2026-12-30"), 1)
            self.assertEqual(day_counts.get("2026-12-28"), 1)

            code, d = self.req("GET", "/api/requirements?kind=optimization&date_from=2026-12-28&date_to=2026-12-30&submit_status=" + urllib.parse.quote("待提需求"))
            self.assertEqual(code, 200)
            self.assertEqual(sorted(x["id"] for x in d["items"]), [94002, 94004])
            self.assertEqual(d["stats"]["submitted"], 0)
            self.assertEqual(d["stats"]["pending"], 2)

            # 客户ID / 客户名称搜索
            code, d = self.req("GET", "/api/requirements?kind=optimization&date_from=2026-12-28&date_to=2026-12-30&q=100")
            self.assertEqual(code, 200)
            self.assertEqual(sorted(x["id"] for x in d["items"]), [94001, 94002])
            code, d = self.req("GET", "/api/requirements?kind=optimization&date_from=2026-12-28&date_to=2026-12-30&q=" + urllib.parse.quote("乙客户"))
            self.assertEqual(code, 200)
            self.assertEqual(sorted(x["id"] for x in d["items"]), [94003, 94004])
            code, d = self.req("GET", "/api/requirements?kind=optimization&date_from=2026-12-28&date_to=2026-12-30&q=no-such-customer")
            self.assertEqual(code, 200)
            self.assertEqual(d["items"], [])
            self.assertEqual(d["stats"]["total"], 0)
            self.assertEqual(d["by_day"], [])

            # 客户等级多选 + 实施负责人 + 客服提单组合筛选
            code, d = self.req("GET", "/api/requirements?kind=optimization&date_from=2026-12-28&date_to=2026-12-30&grade=S&grade=A")
            self.assertEqual(code, 200)
            self.assertEqual(len(d["items"]), 4)
            code, d = self.req("GET", "/api/requirements?kind=optimization&date_from=2026-12-28&date_to=2026-12-30&grade=A&q=200&submit_status=" + urllib.parse.quote("待提需求"))
            self.assertEqual(code, 200)
            self.assertEqual([x["id"] for x in d["items"]], [94004])
            code, d = self.req("GET", "/api/requirements?kind=optimization&date_from=2026-12-28&date_to=2026-12-30&owner=" + urllib.parse.quote("张三") + "&submit_status=" + urllib.parse.quote("客服已提需求"))
            self.assertEqual(code, 200)
            self.assertEqual([x["id"] for x in d["items"]], [94001])

            # 相似汇总只汇总筛选后的条目，并保留客服提单字段
            code, d = self.req("GET", "/api/requirements?kind=optimization&date_from=2026-12-28&date_to=2026-12-30&group=1&submit_status=" + urllib.parse.quote("待提需求"))
            self.assertEqual(code, 200)
            self.assertEqual(sorted(x["id"] for x in d["items"]), [94002, 94004])
            gids = sorted(rid for g in d["groups"] for rid in g["ids"])
            self.assertEqual(gids, [94002, 94004])
            self.assertEqual(d["stats"]["submitted"], 0)
            self.assertEqual(d["stats"]["pending"], 2)

            # 非法客服提单状态返回 400
            code, _ = self.req("GET", "/api/requirements?kind=optimization&submit_status=bad")
            self.assertEqual(code, 400)
        finally:
            for rid, *_ in rows:
                db.ex("DELETE FROM requirement WHERE id=?", (rid,))

    def test_tickets_api_filters_sort_and_overdue(self):
        import datetime
        tz = datetime.timezone(datetime.timedelta(hours=8))
        now = int(time.time())

        def day(ts):
            return datetime.datetime.fromtimestamp(ts, tz).strftime("%Y-%m-%d")

        rows = [
            # id, cid, title, sev, ticket_no, submit_time, result_status, result_detail
            (95001, "100", "订单审核全部报错无法下单", "高", "TK-95001", now - 10 * 86400, "待反馈", ""),
            (95002, "100", "库存同步偶发报错", "中", "", now - 20 * 86400, "待反馈", ""),
            (95003, "200", "利润报表导出失败", "中", "", now - 3 * 86400, "待反馈", ""),
            (95004, "200", "采购单页面显示错乱", "低", "", now - 2 * 86400, "已反馈", "已修复，下个版本上线"),
            (95005, "200", "广告报表加载失败", "高", "", now - 9 * 86400, "已反馈", "研发已修复"),
            (95006, "100", "发货单打印报错", "高", "", now - 1 * 86400, "待反馈", ""),
        ]
        orig_cust = {r["id"]: dict(r) for r in db.q("SELECT id,owner,region FROM customer WHERE id IN ('100','200')")}
        db.ex("UPDATE customer SET region='深圳宝安', owner='张三' WHERE id='100'")
        db.ex("UPDATE customer SET region='深圳福田' WHERE id='200'")
        try:
            for tid, cid, title, sev, tno, stime, rst, rdetail in rows:
                db.ex(
                    "INSERT INTO ticket(id,customer_id,conversation_id,title,detail,severity,ticket_no,quote,quote_sender,"
                    "report_time,report_evidence_message_id,submit_evidence,submit_sender,submit_time,submit_evidence_message_id,"
                    "result_status,result_detail,result_sender,result_time,result_evidence_message_id,confidence,created_at,updated_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (tid, cid, "conv-" + cid, title, "客户反馈：" + title, sev, tno, title, "客户-张",
                     stime - 3600, 88000 + tid, "这边帮您提个工单哈", "领星-小美", stime, 77000 + tid,
                     rst, rdetail, "领星-小美" if rst == "已反馈" else "", stime + 3600 if rst == "已反馈" else None,
                     66000 + tid if rst == "已反馈" else None, 0.9, stime, stime),
                )
            code, d = self.req("GET", "/api/tickets")
            self.assertEqual(code, 200)
            # 默认按严重程度 高→中→低；同等级内超时未反馈优先，再按提出时间倒序
            self.assertEqual([x["id"] for x in d["items"]], [95001, 95006, 95005, 95002, 95003, 95004])
            self.assertEqual(d["stats"]["total"], 6)
            self.assertEqual(d["stats"]["high"], 3)
            self.assertEqual(d["stats"]["medium"], 2)
            self.assertEqual(d["stats"]["low"], 1)
            self.assertEqual(d["stats"]["pending"], 4)
            self.assertEqual(d["stats"]["feedback"], 2)
            self.assertEqual(d["stats"]["overdue"], 2)
            self.assertEqual(d["stats"]["overdue_high"], 1)
            self.assertEqual(d["stats"]["overdue_medium"], 1)
            self.assertEqual(d["stats"]["customers"], 2)
            by_id = {x["id"]: x for x in d["items"]}
            self.assertTrue(by_id[95001]["overdue"])
            self.assertFalse(by_id[95006]["overdue"])  # 高严重度仅 1 天，未超 7 天
            self.assertTrue(by_id[95002]["overdue"])   # 中严重度 20 天，超 14 天
            self.assertFalse(by_id[95003]["overdue"])  # 中严重度 3 天
            self.assertFalse(by_id[95005]["overdue"])  # 已反馈不算超时
            self.assertEqual(by_id[95004]["result_status"], "已反馈")

            # 严重程度多选、处理结果、超时未反馈
            _, d = self.req("GET", "/api/tickets?severity=" + urllib.parse.quote("高") + "&severity=" + urllib.parse.quote("中"))
            self.assertEqual([x["id"] for x in d["items"]], [95001, 95006, 95005, 95002, 95003])
            self.assertEqual(d["stats"]["low"], 0)
            _, d = self.req("GET", "/api/tickets?result_status=" + urllib.parse.quote("待反馈"))
            self.assertEqual([x["id"] for x in d["items"]], [95001, 95006, 95002, 95003])
            _, d = self.req("GET", "/api/tickets?result_status=" + urllib.parse.quote("已反馈"))
            self.assertEqual([x["id"] for x in d["items"]], [95005, 95004])
            _, d = self.req("GET", "/api/tickets?overdue=1")
            self.assertEqual([x["id"] for x in d["items"]], [95001, 95002])
            self.assertEqual(d["stats"]["overdue"], 2)

            # 客户ID / 名称 / Bug 关键词 / 工单号 / 处理结果关键词搜索
            _, d = self.req("GET", "/api/tickets?q=200")
            self.assertEqual([x["id"] for x in d["items"]], [95005, 95003, 95004])
            _, d = self.req("GET", "/api/tickets?q=" + urllib.parse.quote("乙客户"))
            self.assertEqual(sorted(x["id"] for x in d["items"]), [95003, 95004, 95005])
            _, d = self.req("GET", "/api/tickets?q=" + urllib.parse.quote("库存同步"))
            self.assertEqual([x["id"] for x in d["items"]], [95002])
            _, d = self.req("GET", "/api/tickets?q=TK-95001")
            self.assertEqual([x["id"] for x in d["items"]], [95001])
            _, d = self.req("GET", "/api/tickets?q=" + urllib.parse.quote("下个版本"))
            self.assertEqual([x["id"] for x in d["items"]], [95004])
            _, d = self.req("GET", "/api/tickets?q=no-such")
            self.assertEqual(d["items"], [])
            self.assertEqual(d["stats"]["total"], 0)
            self.assertEqual(d["by_day"], [])

            # 客户等级多选 / 实施负责人 / 地区 / 组合筛选
            _, d = self.req("GET", "/api/tickets?grade=S&grade=A")
            self.assertEqual(len(d["items"]), 6)
            _, d = self.req("GET", "/api/tickets?grade=A&result_status=" + urllib.parse.quote("待反馈") + "&severity=" + urllib.parse.quote("中"))
            self.assertEqual([x["id"] for x in d["items"]], [95003])
            _, d = self.req("GET", "/api/tickets?owner=" + urllib.parse.quote("张三"))
            self.assertEqual([x["id"] for x in d["items"]], [95001, 95006, 95002])
            _, d = self.req("GET", "/api/tickets?region=" + urllib.parse.quote("深圳福田"))
            self.assertEqual([x["id"] for x in d["items"]], [95005, 95003, 95004])
            _, d = self.req("GET", "/api/tickets?overdue=1&grade=" + urllib.parse.quote("A"))
            self.assertEqual(d["items"], [])

            # 提出时间筛选；柱状图仍展示所有日期（忽略时间筛选），点击柱子可切换
            date_from = day(now - 4 * 86400)
            date_to = day(now)
            qs = "date_from=%s&date_to=%s" % (date_from, date_to)
            _, d = self.req("GET", "/api/tickets?" + qs)
            self.assertEqual([x["id"] for x in d["items"]], [95006, 95003, 95004])
            self.assertEqual(sum(x["n"] for x in d["by_day"]), 6)

            # 非法参数返回 400
            for bad in ("severity=%E6%9E%81%E9%AB%98", "result_status=bad", "overdue=maybe",
                        "date_from=2026-13-01", "date_from=2026-12-31&date_to=2026-12-30"):
                code, _ = self.req("GET", "/api/tickets?" + bad)
                self.assertEqual(code, 400, bad)
        finally:
            for tid, *_ in rows:
                db.ex("DELETE FROM ticket WHERE id=?", (tid,))
            for cid, orig in orig_cust.items():
                db.ex("UPDATE customer SET owner=?, region=? WHERE id=?", (orig.get("owner") or "", orig.get("region") or "", cid))

    def test_requirement_patch_404_and_dashboard_semantics(self):
        code, _ = self.req("PATCH", "/api/requirements/999999", {"status": "已解决"})
        self.assertEqual(code, 404)
        code, _ = self.req("PATCH", "/api/requirements/999999", {"status": "bad"})
        self.assertEqual(code, 400)
        _, d = self.req("GET", "/api/dashboard")
        # 待跟进需求不包含「已解决/已忽略」；均值为每家公司最新一天的平均
        self.assertEqual(d["counts"]["impl_needs"], 1)
        self.assertEqual(d["counts"]["opt_needs"], 1)
        self.assertEqual(d["counts"]["p0_needs"], 1)
        self.assertEqual(d["avg_sentiment"], 60.0)
        _, st = self.req("GET", "/api/status")
        self.assertIn("last_sync_job", st)
        self.assertIn("last_analyze_job", st)

    def test_multi_select_filters_k_d_grades_and_dashboard_scope(self):
        extra = {"701", "702", "703"}
        try:
            for cid in extra:
                db.ex("DELETE FROM customer WHERE id=?", (cid,))
            db.ex("INSERT INTO customer(id,name,grade,stage,owner,health,status,platforms,logistics,modules,analyzed_at,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("701", "K级客户", "K", "实施中", "李四", 78, "健康", '["Amazon"]', '["FBA"]', '["订单"]', 1700000000, 1700000000))
            db.ex("INSERT INTO customer(id,name,grade,stage,owner,health,status,platforms,logistics,modules,analyzed_at,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("702", "D级客户", "D", "已验收", "张三", 42, "风险", '["Temu"]', '["海外仓"]', '["财务"]', 1700000000, 1700000000))
            db.ex("INSERT INTO customer(id,name,grade,stage,owner,health,status,platforms,logistics,modules,analyzed_at,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("703", "未赋级客户", "", "实施中", "", None, "", '[]', '[]', '[]', None, 1700000000))

            # 多选：等级 S + A；等级 K + D；未赋级
            code, d = self.req("GET", "/api/customers?grade=S&grade=A")
            self.assertEqual(code, 200)
            self.assertEqual(sorted(x["id"] for x in d["items"]), ["100", "200"])
            code, d = self.req("GET", "/api/customers?grade=K&grade=D")
            self.assertEqual(sorted(x["id"] for x in d["items"]), ["701", "702"])
            code, d = self.req("GET", "/api/customers?grade=S,K")
            self.assertEqual(sorted(x["id"] for x in d["items"]), ["100", "701"])
            code, d = self.req("GET", "/api/customers?grade=__none__")
            self.assertIn("703", [x["id"] for x in d["items"]])

            # 负责人多选（含未分配），与其它维度 AND
            code, d = self.req("GET", "/api/customers?owner=" + urllib.parse.quote("李四") + "&owner=__none__")
            ids = {x["id"] for x in d["items"]}
            self.assertIn("701", ids); self.assertIn("703", ids)
            self.assertNotIn("100", ids); self.assertNotIn("702", ids)
            code, d = self.req("GET", "/api/customers?grade=K&grade=D&stage=" + urllib.parse.quote("已验收"))
            self.assertEqual([x["id"] for x in d["items"]], ["702"])

            # 业务情况匹配平台或物流（FBA 在物流里也能筛到）
            code, d = self.req("GET", "/api/customers?biz=FBA")
            self.assertIn("701", [x["id"] for x in d["items"]])

            # 等级排序：S > A > B > C > K > D
            code, d = self.req("GET", "/api/customers?grade=S&grade=K&grade=D&sort=grade&order=desc")
            self.assertEqual([x["id"] for x in d["items"]], ["100", "701", "702"])

            # 导入 / 修改支持 K、D
            code, r = self.req("POST", "/api/customers/import", {"rows": [{"id": "701", "grade": "K"}, {"id": "702", "grade": "d级"}]})
            self.assertEqual(code, 200)
            self.assertEqual(r["invalid"], 0)
            code, d = self.req("PATCH", "/api/customers/703", {"grade": "K"})
            self.assertEqual(code, 200); self.assertEqual(d["grade"], "K")
            code, d = self.req("PATCH", "/api/customers/703", {"grade": "D"})
            self.assertEqual(code, 200); self.assertEqual(d["grade"], "D")
            code, _ = self.req("PATCH", "/api/customers/703", {"grade": "Z"})
            self.assertEqual(code, 400)
            db.ex("UPDATE customer SET grade='' WHERE id='703'")

            # 工作台筛选：所有统计只算筛选范围内客户
            code, d = self.req("GET", "/api/dashboard?grade=K&grade=D")
            self.assertEqual(code, 200)
            self.assertTrue(d["filters_active"])
            c = d["counts"]
            self.assertEqual(c["customers"], 2)
            self.assertEqual(c["analyzed"], 2)
            self.assertEqual(c["verified"], 1)
            self.assertEqual(c["risk"], 1)
            self.assertEqual(c["impl_needs"], 0)
            self.assertEqual(c["opt_needs"], 0)
            self.assertGreater(c["all_customers"], 2)
            self.assertTrue(all(x["id"] in ("701", "702") for x in d["risk_list"]))
            sd = {x["status"]: x["n"] for x in d["status_dist"]}
            self.assertEqual(sd.get("健康"), 1); self.assertEqual(sd.get("风险"), 1)

            code, d = self.req("GET", "/api/dashboard?grade=S")
            self.assertEqual(d["counts"]["customers"], 1)
            self.assertEqual(d["counts"]["messages"], 6)
            self.assertEqual(d["counts"]["impl_needs"], 1)
            self.assertEqual(d["counts"]["opt_needs"], 0)
            self.assertEqual(d["avg_sentiment"], 70)
            self.assertTrue(d["recent_needs"] and all(x["customer_id"] == "100" for x in d["recent_needs"]))

            code, d = self.req("GET", "/api/dashboard?q=" + urllib.parse.quote("甲客户"))
            self.assertEqual(d["counts"]["customers"], 1)
            self.assertTrue(d["filters_active"])
            code, d = self.req("GET", "/api/dashboard?grade=Z")
            self.assertEqual(d["counts"]["customers"], 0)
            self.assertEqual(d["counts"]["all_customers"], 5)
        finally:
            for cid in extra:
                db.ex("DELETE FROM customer WHERE id=?", (cid,))
            db.ex("UPDATE customer SET grade='S' WHERE id='100'")
            db.ex("UPDATE customer SET grade='A' WHERE id='200'")

    def test_xlsx_xml_and_template_table_parsing(self):
        # 用标准库构造带 sharedStrings 的典型 .xlsx（模拟 Excel 保存的文件）
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>')
            z.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
            z.writestr("xl/workbook.xml", '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="客户" sheetId="1" r:id="rId1"/></sheets></workbook>')
            z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
            z.writestr("xl/sharedStrings.xml", '<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>客户ID</t></si><si><t>客户名称</t></si><si><t>客户等级</t></si><si><t>实施状态</t></si><si><t>实施负责人</t></si><si><t>K级表格客户</t></si><si><t>K</t></si><si><t>实施中</t></si><si><t>李四</t></si></sst>')
            z.writestr("xl/worksheets/sheet1.xml", '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>3</v></c><c r="E1" t="s"><v>4</v></c></row><row r="2"><c r="A2"><v>7201</v></c><c r="B2" t="s"><v>5</v></c><c r="C2" t="s"><v>6</v></c><c r="D2" t="s"><v>7</v></c><c r="E2" t="s"><v>8</v></c></row></sheetData></worksheet>')
        xlsx_raw = buf.getvalue()
        rows = tablefile.parse_table("客户.xlsx", xlsx_raw)
        self.assertEqual(rows[0], ["客户ID", "客户名称", "客户等级", "实施状态", "实施负责人"])
        self.assertEqual(rows[1], ["7201", "K级表格客户", "K", "实施中", "李四"])

        # 接口解析 + 导入闭环（xlsx -> rows -> import）
        cid = "7201"
        try:
            db.ex("DELETE FROM customer WHERE id=?", (cid,))
            db.ex("INSERT INTO customer(id,name,grade,stage,owner) VALUES(?,?,?,?,?)", (cid, "旧名", "C", "实施中", ""))
            code, d = self.req("POST", "/api/customers/parse-table", {"filename": "客户.xlsx", "data_base64": base64.b64encode(xlsx_raw).decode("ascii")})
            self.assertEqual(code, 200)
            self.assertEqual(d["rows"][1][0], "7201")
            r2 = d["rows"][1]
            code, r = self.req("POST", "/api/customers/import", {"rows": [{"id": r2[0], "name": r2[1], "grade": r2[2], "stage": r2[3], "owner": r2[4]}]})
            self.assertEqual(code, 200); self.assertEqual(r["updated"], 1)
            code, cd = self.req("GET", "/api/customers/" + cid)
            self.assertEqual(cd["customer"]["grade"], "K")
            self.assertEqual(cd["customer"]["owner"], "李四")
        finally:
            db.ex("DELETE FROM customer WHERE id=?", (cid,))

        # WPS / 系统导出的 XML 表格（.xls 实为 SpreadsheetML）
        xml = ('<?xml version="1.0"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">'
               '<Worksheet ss:Name="Sheet1"><Table><Row><Cell><Data ss:Type="String">客户ID</Data></Cell><Cell><Data ss:Type="String">客户等级</Data></Cell></Row>'
               '<Row><Cell><Data ss:Type="String">7301</Data></Cell><Cell><Data ss:Type="String">D级</Data></Cell></Row></Table></Worksheet></Workbook>')
        rows2 = tablefile.parse_table("导出.xls", xml.encode("utf-8"))
        self.assertEqual(rows2, [["客户ID", "客户等级"], ["7301", "D级"]])

        # 老版二进制 .xls 给出明确提示而不是 500
        code, d = self.req("POST", "/api/customers/parse-table", {"filename": "老表格.xls", "data_base64": base64.b64encode(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest").decode("ascii")})
        self.assertEqual(code, 400)
        self.assertIn("另存为", d["error"])

        # 下载 Excel 模板，并验证模板本身能被解析
        with urllib.request.urlopen(self.base + "/api/customers/import-template.xlsx", timeout=10) as resp:
            raw = resp.read()
            self.assertIn("spreadsheetml.sheet", resp.headers.get("Content-Type", ""))
        trs = tablefile.parse_table("template.xlsx", raw)
        self.assertEqual(trs[0], ["客户ID", "客户名称", "客户等级", "实施状态", "实施负责人", "地区", "详细地址"])
        self.assertGreaterEqual(len(trs), 2)
        self.assertTrue(all(len(r) <= 7 for r in trs))
        self.assertTrue(any("详细地址" in r for r in trs))

    def test_address_import_filter_sort_export_and_patch(self):
        ids = ["8101", "8102", "8103"]
        names = ["地址测试甲", "地址测试乙", "地址测试丙"]
        try:
            for cid in ids:
                db.ex("DELETE FROM customer WHERE id=?", (cid,))
            for cid, nm in zip(ids, names):
                db.ex("INSERT INTO customer(id,name,grade,stage,owner,region,address) VALUES(?,?,?,?,?,?,?)",
                      (cid, nm, "A", "实施中", "王五", "", ""))
            # 导入详细地址与地区；清空标记「无」清空详细地址
            payload = {"rows": [
                {"id": "8101", "name": "地址测试甲", "grade": "S", "stage": "实施中", "owner": "王五",
                 "region": "深圳宝安", "address": "广东省深圳市宝安区新安街道兴东社区 68 号"},
                {"id": "8102", "name": "地址测试乙", "grade": "A", "stage": "实施中", "owner": "赵六",
                 "region": "深圳福田", "address": "广东省深圳市福田区福田街道福华三路"},
                {"id": "8103", "name": "地址测试丙", "grade": "B", "stage": "已验收", "owner": "王五",
                 "region": "深圳市南山区", "address": "无"},
            ]}
            code, r = self.req("POST", "/api/customers/import", payload)
            self.assertEqual(code, 200)
            self.assertEqual(r["updated"], 3)
            code, d = self.req("GET", "/api/customers/8101")
            self.assertEqual(d["customer"]["address"], "广东省深圳市宝安区新安街道兴东社区 68 号")
            self.assertEqual(d["customer"]["region"], "深圳宝安")
            # 空白地址不清空；已填地址后再次导入空字符串保持原值
            code, r = self.req("POST", "/api/customers/import", {"rows": [{"id": "8101", "address": ""}]})
            self.assertEqual(code, 200); self.assertEqual(r["updated"], 0)
            code, d = self.req("GET", "/api/customers/8101")
            self.assertEqual(d["customer"]["address"], "广东省深圳市宝安区新安街道兴东社区 68 号")
            # 地址搜索与排序（先给 8103 填一个非空地址，使三行地址可比较）
            self.assertEqual(self.req("POST", "/api/customers/import", {"rows": [{"id": "8103", "address": "四川省成都市武侯区人民南路 1 号"}]})[0], 200)
            qname = urllib.parse.quote("地址测试")
            code, d = self.req("GET", "/api/customers?q=" + urllib.parse.quote("兴东社区"))
            self.assertEqual([x["id"] for x in d["items"]], ["8101"])
            code, d = self.req("GET", "/api/customers?q=" + qname + "&sort=address&order=asc")
            self.assertEqual(code, 200)
            self.assertEqual([x["id"] for x in d["items"]], ["8103", "8101", "8102"])  # 四川 < 广东（宝安 < 福田）
            # 导出 CSV 含详细地址列与值
            with urllib.request.urlopen(self.base + "/api/customers/export?q=" + qname, timeout=10) as resp:
                csv_text = resp.read().decode("utf-8-sig")
            rows = list(csv.reader(io.StringIO(csv_text)))
            self.assertEqual(rows[0][:7], ["客户ID", "客户名称", "客户等级", "实施状态", "实施负责人", "地区", "详细地址"])
            by_id = {r[0]: r for r in rows[1:]}
            self.assertEqual(by_id["8101"][6], "广东省深圳市宝安区新安街道兴东社区 68 号")
            # PATCH 修改地址：生效并重置该客户的定位缓存
            db.ex("UPDATE customer SET lat=22.5, lng=113.9, geo_level='amap', geo_src='旧地址', geo_label='旧' WHERE id=?", ("8101",))
            code, d = self.req("PATCH", "/api/customers/8101", {"address": "上海市浦东新区世纪大道 100 号"})
            self.assertEqual(code, 200)
            self.assertEqual(d["address"], "上海市浦东新区世纪大道 100 号")
            self.assertIsNone(d.get("lat"))
            self.assertEqual(d.get("geo_level"), "")
            # PATCH 修改地区：无详细地址的 8102? 8102 有地址不重置；8103 无地址应重置
            self.assertEqual(self.req("PATCH", "/api/customers/8103", {"address": "浙江省杭州市西湖区文三路 1 号"})[0], 200)
            db.ex("UPDATE customer SET lat=30.2, lng=120.1, geo_level='district', geo_src='浙江省杭州市西湖区文三路 1 号' WHERE id=?", ("8103",))
            code, d = self.req("PATCH", "/api/customers/8103", {"address": ""})
            self.assertEqual(code, 200)
            self.assertIsNone(d.get("lat"))
            # 有详细地址时，修改地区不清空按详细地址得到的定位缓存
            db.ex("UPDATE customer SET lat=22.1, lng=114.1, geo_level='city', geo_src='深圳宝安' WHERE id=?", ("8101",))
            code, d = self.req("PATCH", "/api/customers/8101", {"region": "深圳南山"})
            self.assertEqual(code, 200)
            self.assertEqual(d["address"], "上海市浦东新区世纪大道 100 号")
            self.assertEqual(d["lat"], 22.1)
            # 无详细地址的客户修改地区：定位缓存失效
            self.assertEqual(self.req("PATCH", "/api/customers/8102", {"address": ""})[0], 200)
            db.ex("UPDATE customer SET lat=22.2, lng=114.2, geo_level='district', geo_src='深圳福田' WHERE id=?", ("8102",))
            code, d = self.req("PATCH", "/api/customers/8102", {"region": "深圳罗湖"})
            self.assertEqual(code, 200)
            self.assertIsNone(d.get("lat"))
        finally:
            for cid in ids:
                db.ex("DELETE FROM customer WHERE id=?", (cid,))

    def test_map_customers_offline_geocode_and_amap_job(self):
        ids = ["8201", "8202", "8203", "8204"]
        old_settings = dict(db.load_settings())
        try:
            for cid in ids:
                db.ex("DELETE FROM customer WHERE id=?", (cid,))
            old_key = old_settings.get("amap_key") or ""
            s0 = dict(old_settings); s0["amap_key"] = ""; db.save_settings(s0)
            rows = [
                ("8201", "地图测试甲", "S", "实施中", "张三", "深圳宝安", "广东省深圳市宝安区新安街道兴东社区 68 号"),
                ("8202", "地图测试乙", "A", "实施中", "李四", "深圳福田", "广东省深圳市福田区福田街道福华三路"),
                ("8203", "地图测试丙", "B", "已验收", "", "", ""),
                ("8204", "地图测试丁", "C", "实施中", "张三", "", "朝阳区"),
            ]
            for row in rows:
                db.ex("INSERT INTO customer(id,name,grade,stage,owner,region,address) VALUES(?,?,?,?,?,?,?)", row)
            q = "q=" + urllib.parse.quote("地图测试")
            code, d = self.req("GET", "/api/map/customers?" + q)
            self.assertEqual(code, 200)
            self.assertEqual(d["total"], 4)
            self.assertEqual(d["located"], 2)
            self.assertEqual(d["exact"], 0)
            self.assertEqual(d["approx"], 2)
            self.assertEqual(d["unlocated"], 2)
            self.assertEqual(d["no_source"], 1)
            self.assertEqual(d["unresolved"], 1)
            self.assertEqual(d["pending_exact"], 3)  # 2 家近似定位 + 1 家地址未识别，都可由高德 Key 尝试解析
            self.assertFalse(d["has_key"])
            pts = {p["id"]: p for p in d["points"]}
            self.assertEqual(pts["8201"]["level"], "district")
            self.assertEqual(pts["8201"]["city"], "深圳市")
            self.assertEqual(pts["8201"]["district"], "宝安区")
            self.assertEqual(pts["8201"]["area"], "深圳市 · 宝安区")
            self.assertAlmostEqual(pts["8201"]["lat"], 22.755, places=2)
            self.assertAlmostEqual(pts["8201"]["lng"], 113.829, places=2)
            self.assertEqual(pts["8202"]["area"], "深圳市 · 福田区")
            unloc = {x["id"]: x["reason"] for x in d["unlocated_items"]}
            self.assertEqual(unloc["8203"], "缺少详细地址 / 地区")
            self.assertEqual(unloc["8204"], "地址暂未能识别")
            # 多选筛选与区域/负责人筛选；facets 始终返回全量选项
            code, d = self.req("GET", "/api/map/customers?" + q + "&grade=S&grade=A")
            self.assertEqual(d["total"], 2)
            self.assertEqual(sorted(p["id"] for p in d["points"]), ["8201", "8202"])
            self.assertIn("张三", d["owners"]); self.assertIn("李四", d["owners"])
            code, d = self.req("GET", "/api/map/customers?" + q + "&region=" + urllib.parse.quote("深圳福田"))
            self.assertEqual([p["id"] for p in d["points"]], ["8202"])
            code, d = self.req("GET", "/api/map/customers?" + q + "&owner=" + urllib.parse.quote("张三"))
            self.assertEqual([p["id"] for p in d["points"]], ["8201"])
            # 地图筛选支持详细地址搜索
            code, d = self.req("GET", "/api/map/customers?q=" + urllib.parse.quote("福华三路"))
            self.assertEqual([p["id"] for p in d["points"]], ["8202"])
            # 未配置 Key 时的提示与 400
            code, r = self.req("POST", "/api/map/geocode", {})
            self.assertEqual(code, 400); self.assertIn("高德", r["error"])
            code, r = self.req("POST", "/api/map/test", {})
            self.assertEqual(code, 200); self.assertFalse(r["ok"])
            # 保存高德 Key（脱敏返回），普通模型设置不覆盖 Key，清除接口生效
            code, st = self.req("POST", "/api/settings", {"amap_key": "amap_test_secret_123456"})
            self.assertEqual(code, 200)
            self.assertTrue(st["has_amap_key"]); self.assertTrue(st["amap_key_masked"])
            self.assertNotIn("amap_test_secret_123456", json.dumps(st, ensure_ascii=False))
            code, st = self.req("POST", "/api/settings", {"provider": st["provider"], "model": st["model"]})
            self.assertTrue(st["has_amap_key"])
            # 测试 Key / 后台精准解析（mock 高德接口，不联网）
            fake_geo = {"lng": 113.890123, "lat": 22.562345, "level": "amap", "label": "广东省深圳市宝安区新安街道兴东社区68号",
                        "city": "深圳市", "district": "宝安区", "province": "广东省", "adcode": "440306", "raw_level": "兴趣点"}
            with mock.patch.object(geocode, "amap_geocode", return_value=fake_geo) as mg, \
                 mock.patch.object(geocode, "GEOCODE_INTERVAL", 0.0):
                code, r = self.req("POST", "/api/map/test", {})
                self.assertEqual(code, 200); self.assertTrue(r["ok"]); self.assertEqual(r["level"], "兴趣点")
                code, r = self.req("POST", "/api/map/geocode", {"ids": ["8201", "8202"]})
                self.assertEqual(code, 200); self.assertTrue(r.get("job_id")); self.assertEqual(r["total"], 2)
                jid = r["job_id"]
                job = None
                for _ in range(100):
                    code, job = self.req("GET", "/api/jobs/" + jid)
                    if job["status"] != "running":
                        break
                    time.sleep(0.03)
                self.assertEqual(job["status"], "done")
                self.assertEqual(job["result"]["done"], 2)
                code, cd = self.req("GET", "/api/customers/8201")
                self.assertEqual(cd["customer"]["geo_level"], "amap")
                self.assertEqual(cd["customer"]["geo_src"], rows[0][6])
                self.assertAlmostEqual(cd["customer"]["lat"], 22.562345, places=5)
                code, d = self.req("GET", "/api/map/customers?" + q + "&grade=S")
                self.assertTrue(d["has_key"])
                self.assertEqual(d["exact"], 1); self.assertEqual(d["approx"], 0); self.assertEqual(d["pending_exact"], 0)
                self.assertEqual(d["points"][0]["area"], "深圳市 · 宝安区")
                # 已精准解析且地址未变：再次请求为 noop
                code, r = self.req("POST", "/api/map/geocode", {"ids": ["8201", "8202"]})
                self.assertEqual(code, 200); self.assertTrue(r.get("noop"))
                # 修改地址后缓存失效，重新需要精准解析
                self.req("PATCH", "/api/customers/8201", {"address": "广东省深圳市南山区科技园 1 号"})
                code, d = self.req("GET", "/api/map/customers?" + q + "&grade=S")
                self.assertEqual(d["points"][0]["address"], "广东省深圳市南山区科技园 1 号")
                self.assertEqual(d["pending_exact"], 1)
            code, st = self.req("POST", "/api/settings", {"clear_amap_key": True})
            self.assertFalse(st["has_amap_key"])
        finally:
            for cid in ids:
                db.ex("DELETE FROM customer WHERE id=?", (cid,))
            db.save_settings(old_settings)

    def test_long_silent_health_status(self):
        now = int(time.time())
        old = now - 32 * 86400
        recent = now - 2 * 86400
        ids = ["7401", "7402", "7403", "7404", "7405"]
        names = {cid: "静默测试-" + cid for cid in ids}
        try:
            for cid in ids:
                db.ex("DELETE FROM conversation WHERE conversation_id=?", ("cv_" + cid,))
                db.ex("DELETE FROM customer WHERE id=?", (cid,))
            rows = [
                ("7401", "健康", 88, now, old),
                ("7402", "流失预警", 20, now, old),
                ("7403", "", None, None, old),
                ("7404", "健康", 90, now, recent),
                ("7405", "健康", 85, now, now - 29 * 86400),
            ]
            for cid, st, health, ana, last in rows:
                db.ex("INSERT INTO customer(id,name,health,status,analyzed_at,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                      (cid, names[cid], health, st, ana, now, now))
                db.ex("INSERT INTO conversation(conversation_id,customer_id,name,last_message_time) VALUES(?,?,?,?)",
                      ("cv_" + cid, cid, names[cid] + "服务群", last))

            # 默认排序：最近有聊天记录的群 / 客户置顶（按最近消息时间从新到旧），同一时间再按风险优先
            code, d = self.req("GET", "/api/customers?q=" + urllib.parse.quote("静默测试"))
            self.assertEqual(code, 200)
            self.assertEqual([x["id"] for x in d["items"]], ["7404", "7405", "7402", "7401", "7403"])
            self.assertEqual(d["items"][0]["last_active"], recent)
            self.assertEqual(d["items"][1]["last_active"], now - 29 * 86400)
            by = {x["id"]: x for x in d["items"]}
            self.assertEqual(by["7401"]["status"], "长期未咨询")
            self.assertEqual(by["7401"]["ai_status"], "健康")
            self.assertGreaterEqual(by["7401"]["silent_days"], 32)
            self.assertEqual(by["7402"]["status"], "流失预警")  # 流失预警优先
            self.assertEqual(by["7403"]["status"], "长期未咨询")  # 未分析但长期静默
            self.assertEqual(by["7404"]["status"], "健康")
            self.assertEqual(by["7405"]["status"], "健康")  # 29 天未达到阈值
            # 按健康状态排序：流失预警 > 长期未咨询 > 健康
            code, d = self.req("GET", "/api/customers?q=" + urllib.parse.quote("静默测试") + "&sort=hstatus&order=desc")
            self.assertEqual(d["items"][0]["id"], "7402")
            self.assertEqual({x["id"] for x in d["items"][1:3]}, {"7401", "7403"})
            self.assertEqual({x["id"] for x in d["items"][3:5]}, {"7404", "7405"})

            # 健康状态筛选基于展示状态；多选可用
            q = urllib.parse.quote("静默测试")
            code, d = self.req("GET", "/api/customers?q=" + q + "&status=" + urllib.parse.quote("长期未咨询"))
            self.assertEqual(sorted(x["id"] for x in d["items"]), ["7401", "7403"])
            code, d = self.req("GET", "/api/customers?q=" + q + "&status=" + urllib.parse.quote("健康"))
            self.assertEqual(sorted(x["id"] for x in d["items"]), ["7404", "7405"])
            code, d = self.req("GET", "/api/customers?q=" + q + "&status=" + urllib.parse.quote("未分析"))
            self.assertEqual(d["items"], [])
            code, d = self.req("GET", "/api/customers?q=" + q + "&status=" + urllib.parse.quote("长期未咨询") + "&status=" + urllib.parse.quote("流失预警"))
            self.assertEqual(sorted(x["id"] for x in d["items"]), ["7401", "7402", "7403"])

            # 工作台分布 / 风险口径同步为展示状态
            code, d = self.req("GET", "/api/dashboard?q=" + q)
            self.assertEqual(code, 200)
            self.assertEqual(d["counts"]["customers"], 5)
            self.assertEqual(d["counts"]["analyzed"], 4)
            self.assertEqual(d["counts"]["risk"], 1)
            sd = {x["status"]: x["n"] for x in d["status_dist"]}
            self.assertEqual(sd.get("健康"), 2)
            self.assertEqual(sd.get("长期未咨询"), 2)
            self.assertEqual(sd.get("流失预警"), 1)
            self.assertEqual(sd.get("未分析"), 0)
            self.assertEqual(sum(sd.values()), 5)

            # 客户 360 详情与 PATCH 返回值同步
            code, d = self.req("GET", "/api/customers/7401")
            self.assertEqual(d["customer"]["status"], "长期未咨询")
            self.assertEqual(d["customer"]["ai_status"], "健康")
            code, d = self.req("PATCH", "/api/customers/7401", {"owner": "张三"})
            self.assertEqual(d["status"], "长期未咨询")

            # 导出健康状态列为展示状态
            with urllib.request.urlopen(self.base + "/api/customers/export?q=" + q, timeout=10) as resp:
                text = resp.read().decode("utf-8-sig")
            self.assertIn("7401,静默测试-7401", text)
            line = next(x for x in text.splitlines() if x.startswith("7401,"))
            self.assertIn("长期未咨询", line)
        finally:
            for cid in ids:
                db.ex("DELETE FROM conversation WHERE conversation_id=?", ("cv_" + cid,))
                db.ex("DELETE FROM customer WHERE id=?", (cid,))

    def test_bad_params_return_400(self):
        for path, body in [
            ("/api/customers/100/sync", {"days": "abc"}),
            ("/api/customers/100/sync", {"days": 0}),
            ("/api/analyze", {"limit": "abc"}),
            ("/api/analyze", {"limit": 0}),
        ]:
            code, _ = self.req("POST", path, body)
            self.assertEqual(code, 400, path)

    def test_csrf_and_host_protection(self):
        code, _ = self.req("POST", "/api/analyze", {"limit": 1}, headers={"Origin": "https://evil.example"})
        self.assertEqual(code, 403)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", "/api/health", headers={"Host": "evil.example"})
        resp = conn.getresponse()
        self.assertEqual(resp.status, 403)
        conn.close()

    def test_static_path_traversal(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", "/%2e%2e/app/data/settings.json")
        resp = conn.getresponse()
        self.assertIn(resp.status, (403, 404))
        conn.close()


class GeocodeCase(unittest.TestCase):
    def test_resolve_offline_addresses(self):
        g = geocode.resolve_offline("广东省深圳市宝安区新安街道兴东社区 68 号")
        self.assertEqual((g["level"], g["city"], g["district"]), ("district", "深圳市", "宝安区"))
        g = geocode.resolve_offline("深圳福田")
        self.assertEqual((g["level"], g["city"], g["district"]), ("district", "深圳市", "福田区"))
        g = geocode.resolve_offline("上海市浦东新区世纪大道100号")
        self.assertEqual((g["level"], g["district"]), ("district", "浦东新区"))
        g = geocode.resolve_offline("广东省深圳市")
        self.assertEqual((g["level"], g["city"]), ("city", "深圳市"))
        g = geocode.resolve_offline("广东省")
        self.assertEqual(g["level"], "province")
        self.assertIsNone(geocode.resolve_offline("朝阳区"))  # 同名区县不误判
        self.assertIsNone(geocode.resolve_offline(""))
        self.assertIsNone(geocode.resolve_offline("某某未知地址"))

    def test_map_columns_migrated(self):
        db.init()
        cols = {r["name"] for r in db.q("PRAGMA table_info(customer)")}
        for c in ("address", "lat", "lng", "geo_level", "geo_label", "geo_city", "geo_district", "geo_src", "geo_at"):
            self.assertIn(c, cols)


class SyncFailureCase(unittest.TestCase):
    def setUp(self):
        db.init()
        # 清掉可能残留的 pending 状态（本测试与 ServerCase 共用临时 DB）
        db.ex("UPDATE conversation SET synced_last_id=NULL, synced_since=NULL WHERE conversation_id IN ('conv1','conv2')")

    def test_fatal_error_aborts_immediately(self):
        calls = []

        def boom(*a, **k):
            calls.append(a)
            raise wecom.WecomError("Error: Operation not permitted (os error 1)")

        # Windows 默认有 fetch_histories（批量路径）；这里强制走逐群路径，验证原有的失败处理
        with mock.patch.object(sync.wecom, "fetch_histories", None, create=True), \
             mock.patch.object(sync, "fetch_messages", side_effect=boom):
            with self.assertRaises(wecom.WecomError):
                sync.sync_messages(scope="all")
        self.assertEqual(len(calls), 1)  # 遇到权限/数据源错误立即失败，不再空跑所有群

    def test_all_groups_failed_raises_instead_of_done(self):
        calls = []

        def boom(*a, **k):
            calls.append(a)
            raise wecom.WecomError("boom")

        with mock.patch.object(sync.wecom, "fetch_histories", None, create=True), \
             mock.patch.object(sync, "fetch_messages", side_effect=boom):
            with self.assertRaises(wecom.WecomError) as ctx:
                sync.sync_messages(scope="all")
        self.assertEqual(len(calls), 2)
        self.assertIn("全部 2 个群同步失败", str(ctx.exception))


class MacFetchMessagesCase(unittest.TestCase):
    """macOS 拉取优化：长时段单次 history -n 0，短时段按 500 条翻页。"""

    @staticmethod
    def _msg(mid, ts):
        return {"message_id": mid, "send_time": ts, "display_text": "m%d" % mid, "sender_display": "甲"}

    def test_long_window_uses_single_call_and_filters_since(self):
        now = db.now()
        since = now - 180 * 86400
        all_msgs = [self._msg(i, now - (1200 - i) * 3600) for i in range(1, 1201)]
        # 最早 10 条早于时间窗；验证单次返回整群后再按 since 过滤
        for i in range(10):
            all_msgs[i]["send_time"] = since - 3600
        calls = []

        def fake_history(cid, limit=100, offset=0):
            calls.append((cid, limit, offset))
            return {"messages": all_msgs}

        with mock.patch.object(wecom, "FULL_HISTORY_ONCE", True, create=True), \
             mock.patch.object(wecom, "PAGE_SIZE", 500, create=True), \
             mock.patch.object(sync.wecom, "history", side_effect=fake_history):
            out = sync.fetch_messages("conv_big", since)
        self.assertEqual(calls, [("conv_big", 0, 0)])
        self.assertEqual(len(out), 1190)
        self.assertTrue(all(int(m["send_time"]) >= since for m in out))

    def test_long_window_respects_max_pages_cap(self):
        now = db.now()
        since = now - 30 * 86400
        all_msgs = [self._msg(i, now - (600 - i)) for i in range(1, 601)]
        with mock.patch.object(wecom, "FULL_HISTORY_ONCE", True, create=True), \
             mock.patch.object(wecom, "PAGE_SIZE", 500, create=True), \
             mock.patch.object(sync.wecom, "history", return_value={"messages": all_msgs}):
            out = sync.fetch_messages("conv_cap", since, max_pages=1)
        self.assertEqual(len(out), 500)
        self.assertEqual(out[0]["message_id"], 101)
        self.assertEqual(out[-1]["message_id"], 600)

    def test_short_window_still_paginates_with_500(self):
        now = db.now()
        since = now - 3600
        page1 = [self._msg(10000 + i, now - 10) for i in range(500)]
        page2 = [self._msg(9000, now - 20), self._msg(8999, since - 100)]
        calls = []

        def fake_history(cid, limit=100, offset=0):
            calls.append((cid, limit, offset))
            return {"messages": page1 if offset == 0 else page2}

        with mock.patch.object(wecom, "FULL_HISTORY_ONCE", True, create=True), \
             mock.patch.object(wecom, "PAGE_SIZE", 500, create=True), \
             mock.patch.object(sync.wecom, "history", side_effect=fake_history):
            out = sync.fetch_messages("conv_today", since)
        self.assertEqual(calls, [("conv_today", 500, 0), ("conv_today", 500, 500)])
        self.assertEqual(len(out), 501)
        self.assertTrue(all(int(m["send_time"]) >= since for m in out))

    def test_long_window_no_single_call_when_capability_off(self):
        now = db.now()
        since = now - 180 * 86400
        calls = []

        def fake_history(cid, limit=100, offset=0):
            calls.append((limit, offset))
            return {"messages": []}

        with mock.patch.object(wecom, "FULL_HISTORY_ONCE", False, create=True), \
             mock.patch.object(sync.wecom, "history", side_effect=fake_history):
            out = sync.fetch_messages("conv_win", since)
        self.assertEqual(out, [])
        self.assertEqual(calls[0][1], 0)
        self.assertNotEqual(calls[0][0], 0)


class SyncBatchCase(unittest.TestCase):
    """Windows 批量同步：多个群合并为一次 fetch_histories 调用，共用一次取密钥/解密。"""

    CIDS = ("batch_conv_1", "batch_conv_2", "batch_conv_3")

    def setUp(self):
        db.init()
        self.now = db.now()
        self._cleanup()
        for i, cid in enumerate(self.CIDS):
            db.ex(
                "INSERT INTO conversation(conversation_id,customer_id,name,last_message_id,last_message_time) "
                "VALUES(?,?,?,?,?)",
                (cid, "100", "批量测试群%d" % i, 7000 + i, self.now - i),
            )

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        for cid in self.CIDS:
            db.ex("DELETE FROM message WHERE conversation_id=?", (cid,))
            db.ex("DELETE FROM conversation WHERE conversation_id=?", (cid,))

    @staticmethod
    def _msg(mid, ts):
        return {
            "message_id": mid, "send_time": ts, "display_text": "批量消息%d" % mid,
            "text": "批量消息%d" % mid, "sender_display": "客服小王", "sender_id": "u1",
            "content_type": 1, "is_revoke": 0,
        }

    def test_batch_sync_merges_groups_and_handles_single_group_error(self):
        calls = []

        def fake(reqs):
            calls.append(reqs)
            out = {}
            for i, r in enumerate(reqs):
                cid = r["conversation_id"]
                if cid == self.CIDS[1]:
                    out[cid] = {"messages": [], "error": "单个群读取失败"}
                else:
                    out[cid] = {"messages": [self._msg(9000 + i, self.now - 20)]}
            return out

        with mock.patch.object(sync, "scope_since", return_value=self.now - 10), \
             mock.patch.object(sync.wecom, "fetch_histories", new=fake, create=True):
            res = sync.sync_messages(scope="1d")
        self.assertEqual(len(calls), 1)
        self.assertEqual([r["conversation_id"] for r in calls[0]], list(self.CIDS))
        self.assertTrue(all(r["since"] == self.now - 10 for r in calls[0]))
        self.assertEqual(res["groups"], 3)
        self.assertEqual(res["saved"], 2)
        self.assertEqual(res["failed"], 1)
        self.assertIn("单个群读取失败", res["errors"][0])
        saved_ids = {r["message_id"] for r in db.q(
            "SELECT message_id FROM message WHERE conversation_id IN (?,?,?)", self.CIDS)}
        self.assertEqual(saved_ids, {9000, 9002})
        synced = {r["conversation_id"]: r["synced_last_id"] for r in db.q(
            "SELECT conversation_id, synced_last_id FROM conversation WHERE conversation_id IN (?,?,?)", self.CIDS)}
        self.assertIsNone(synced[self.CIDS[1]])
        self.assertIsNotNone(synced[self.CIDS[0]])
        self.assertIsNotNone(synced[self.CIDS[2]])

    def test_batch_sync_chunks_by_batch_max_convs(self):
        calls = []

        def fake(reqs):
            calls.append([r["conversation_id"] for r in reqs])
            return {r["conversation_id"]: {"messages": [self._msg(9100 + i, self.now - 20)]}
                    for i, r in enumerate(reqs)}

        with mock.patch.object(sync, "scope_since", return_value=self.now - 10), \
             mock.patch.object(sync.wecom, "fetch_histories", new=fake, create=True), \
             mock.patch.object(sync.wecom, "BATCH_MAX_CONVS", 2, create=True):
            res = sync.sync_messages(scope="1d")
        self.assertEqual(calls, [list(self.CIDS[:2]), list(self.CIDS[2:])])
        self.assertEqual(res["saved"], 3)
        self.assertEqual(res["failed"], 0)

    def test_batch_sync_fatal_error_aborts(self):
        def boom(reqs):
            raise wecom.WecomError("Error: Operation not permitted (os error 1)")

        with mock.patch.object(sync, "scope_since", return_value=self.now - 10), \
             mock.patch.object(sync.wecom, "fetch_histories", new=boom, create=True):
            with self.assertRaises(wecom.WecomError):
                sync.sync_messages(scope="1d")

    def test_sync_customer_uses_batch(self):
        calls = []

        def fake(reqs):
            calls.append([r["conversation_id"] for r in reqs])
            return {r["conversation_id"]: {"messages": [self._msg(9200 + i, self.now - 20)]}
                    for i, r in enumerate(reqs)}

        db.ex("INSERT INTO customer(id,name,grade,stage,owner,health,status,needs) VALUES(?,?,?,?,?,?,?,?)",
              ("9101", "批量测试客户", "A", "实施中", "", 70, "健康", 0))
        db.ex("UPDATE conversation SET customer_id='9101' WHERE conversation_id IN (?,?,?)", self.CIDS)
        try:
            with mock.patch.object(sync.wecom, "fetch_histories", new=fake, create=True):
                res = sync.sync_customer("9101", 1)
        finally:
            db.ex("DELETE FROM customer WHERE id='9101'")
        self.assertEqual(calls, [list(self.CIDS)])
        self.assertEqual(res["saved"], 3)
        self.assertEqual(res["failed"], 0)


class WindowsBatchFetchCase(unittest.TestCase):
    def test_fetch_histories_protocol_and_mapping(self):
        captured = {}

        def fake_run(args, timeout=600):
            captured["args"] = list(args)
            captured["timeout"] = timeout
            with open(args[1], encoding="utf-8") as f:
                captured["req"] = json.load(f)
            with open(args[2], "w", encoding="utf-8") as f:
                json.dump({"results": {
                    "c1": {"messages": [{
                        "local_id": 42, "send_time": 1700000000123, "content": "你好",
                        "sender": "张三", "sender_id": "u9", "type_code": 1,
                    }]},
                    "c2": {"error": "读取失败"},
                }}, f, ensure_ascii=False)
            return {"ok": True, "groups": 2}

        with mock.patch.object(wecom_win, "_run", side_effect=fake_run):
            out = wecom_win.fetch_histories([
                {"conversation_id": "c1", "since": 1700000000, "max_pages": 3, "page_size": 500},
                {"conversation_id": "c2", "since": 0, "max_pages": None, "page_size": 500},
                {"conversation_id": "c3", "since": 0, "max_pages": None, "page_size": 500},
            ])
        self.assertEqual(captured["args"][0], "sync-batch")
        self.assertGreaterEqual(captured["timeout"], 600)
        self.assertEqual([r["conversation_id"] for r in captured["req"]["requests"]], ["c1", "c2", "c3"])
        self.assertEqual(captured["req"]["requests"][0]["since"], 1700000000)
        self.assertEqual(out["c1"]["messages"][0]["message_id"], 42)
        self.assertEqual(out["c1"]["messages"][0]["send_time"], 1700000000)
        self.assertEqual(out["c1"]["messages"][0]["display_text"], "你好")
        self.assertEqual(out["c2"]["error"], "读取失败")
        self.assertIn("未返回", out["c3"]["error"])
        self.assertFalse(os.path.exists(captured["args"][1]))
        self.assertFalse(os.path.exists(captured["args"][2]))

    def test_batch_helper_compacts_and_paginates(self):
        import importlib.util
        p = os.path.join(ROOT, "launcher", "windows", "wecom_batch.py")
        spec = importlib.util.spec_from_file_location("wecom_batch_test", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        rows = [
            {"local_id": 1, "send_time": 1700000002, "content": "c", "sender": "丙", "sender_id": "u3",
             "type_code": 1, "_raw": b"x", "conversation": "g"},
            {"local_id": 2, "send_time": 1700000001, "content": "b", "sender": "乙", "sender_id": "u2",
             "type_code": 1},
            {"local_id": 3, "send_time": 1700000000, "content": "a", "sender": "甲", "sender_id": "u1",
             "type_code": 1},
        ]

        class FakeStore:
            def __init__(self):
                self.calls = []

            def iter_messages(self, **kw):
                self.calls.append(kw)
                off, lim = kw["offset"], kw["limit"]
                for r in rows[off:off + lim]:
                    yield r

        st = FakeStore()
        out = mod._fetch_one(st, "g1", 1700000000, page_size=2, max_pages=10)
        self.assertEqual([m["local_id"] for m in out], [1, 2, 3])
        self.assertEqual(len(st.calls), 2)
        self.assertEqual(st.calls[0]["conversation"], "g1")
        self.assertEqual(st.calls[0]["since"], 1700000000)
        self.assertTrue(st.calls[0]["descending"])
        self.assertEqual(st.calls[1]["limit"], 2)
        self.assertEqual(set(out[0].keys()),
                         {"local_id", "send_time", "content", "sender", "sender_id", "type_code"})
        self.assertNotIn("_raw", out[0])
        # since=0（全部历史）不传 since 过滤，交给数据源从最新一路翻到底
        self.assertEqual(mod._fetch_one(st, "g1", 0, page_size=10, max_pages=1)[0]["local_id"], 1)
        self.assertIsNone(st.calls[-1]["since"])


class KPRoleCase(unittest.TestCase):
    def tearDown(self):
        # 本类会临时插入 9001/9002 两个客户，清理掉避免影响共用临时 DB 的其它测试
        for cid in ("9001", "9002", "9003", "9004", "9005"):
            db.ex("DELETE FROM sentiment_day WHERE customer_id=?", (cid,))
            db.ex("DELETE FROM requirement WHERE customer_id=?", (cid,))
            db.ex("DELETE FROM ticket WHERE customer_id=?", (cid,))
            db.ex("DELETE FROM message WHERE customer_id=?", (cid,))
            db.ex("DELETE FROM member WHERE conversation_id IN (SELECT conversation_id FROM conversation WHERE customer_id=?)", (cid,))
            db.ex("DELETE FROM conversation WHERE customer_id=?", (cid,))
            db.ex("DELETE FROM customer WHERE id=?", (cid,))

    def test_name_role_inference(self):
        self.assertEqual(members.infer_role("11581699 夏总"), "老板")
        self.assertEqual(members.infer_role("10547028 kp 李 财务"), "财务负责人")
        self.assertEqual(members.infer_role("供应链-张"), "供应链负责人")
        self.assertEqual(members.infer_role("运营-王"), "运营负责人")
        self.assertEqual(members.infer_role("IT 小刘"), "IT 对接人")
        self.assertEqual(members.infer_role("Kitty"), "成员")  # 不再把含 it 的英文名误判为 IT
        self.assertEqual(members.normalize_role_label("运营"), "运营负责人")
        self.assertEqual(members.normalize_role_label("供应链同事"), "供应链负责人")
        self.assertEqual(members.normalize_role_label("财务"), "财务负责人")
        self.assertEqual(members.normalize_role_label("boss"), "老板")
        self.assertEqual(members.normalize_role_label("IT"), "IT 对接人")

    def test_content_role_inference(self):
        self.assertEqual(members.infer_role_from_texts(["我这边负责财务，对账和发票我来对接"]), "财务负责人")
        self.assertEqual(members.infer_role_from_texts(["我负责公司的采购和头程物流，供应商那边我对接"]), "供应链负责人")
        self.assertEqual(members.infer_role_from_texts(["我是做运营的，平时投放广告、看 ACOS 和 Listing"]), "运营负责人")
        self.assertEqual(members.infer_role_from_texts(["我是老板，公司这边我说了算"]), "老板")
        self.assertEqual(members.infer_role_from_texts(["今天天气不错，有人一起去吃饭吗"]), "成员")

    def test_refresh_infers_roles_from_chat_and_persists_llm_roles(self):
        db.init()
        cid = "9001"
        db.ex("INSERT OR REPLACE INTO customer(id,name,kp) VALUES(?,?,?)", (cid, "角色测试客户", "[]"))
        db.ex("INSERT OR REPLACE INTO conversation(conversation_id,customer_id,name) VALUES(?,?,?)", ("conv9001", cid, "9001 角色测试群"))
        db.ex("INSERT OR REPLACE INTO member(conversation_id,name,display,is_internal,role) VALUES(?,?,?,?,?)",
              ("conv9001", "小陈", "小陈", 0, "成员"))
        db.ex("INSERT OR REPLACE INTO member(conversation_id,name,display,is_internal,role) VALUES(?,?,?,?,?)",
              ("conv9001", "小王", "小王", 0, "成员"))
        db.ex("INSERT OR REPLACE INTO message(message_id,conversation_id,customer_id,sender,send_time,text) VALUES(?,?,?,?,?,?)",
              (90011, "conv9001", cid, "小陈", 1700000100, "我这边负责财务，对账、发票和报销都找我"))
        db.ex("INSERT OR REPLACE INTO message(message_id,conversation_id,customer_id,sender,send_time,text) VALUES(?,?,?,?,?,?)",
              (90012, "conv9001", cid, "小陈", 1700000101, "这个月的利润报表和成本核算我对接"))
        db.ex("INSERT OR REPLACE INTO message(message_id,conversation_id,customer_id,sender,send_time,text) VALUES(?,?,?,?,?,?)",
              (90013, "conv9001", cid, "小王", 1700000102, "今天发货了吗"))
        r = members.refresh_members(cid, api=False)
        roles = {p["name"]: p["role"] for p in r["kp"]}
        self.assertEqual(roles.get("小陈"), "财务负责人")
        # 模拟模型重新判断为运营，刷新同步后角色仍保留（member.role 已回写）
        msgs = db.q("SELECT * FROM message WHERE customer_id=?", (cid,))
        members.apply_kp_roles(cid, [{"name": "小陈", "role": "运营同事"}, {"name": "不存在的人", "role": "老板"}], msgs=msgs)
        kp = {p["name"]: p["role"] for p in db.jload(db.q1("SELECT kp FROM customer WHERE id=?", (cid,))["kp"], [])}
        self.assertEqual(kp.get("小陈"), "运营负责人")
        self.assertNotIn("不存在的人", kp)  # 模型编造的人名不写入
        r2 = members.refresh_members(cid, api=False)
        roles2 = {p["name"]: p["role"] for p in r2["kp"]}
        self.assertEqual(roles2.get("小陈"), "运营负责人")

    def test_backfill_kp_roles_preserves_kp_names(self):
        db.init()
        cid = "9003"
        db.ex("INSERT OR REPLACE INTO customer(id,name,kp) VALUES(?,?,?)",
              (cid, "回填测试客户", json.dumps([{"name": "夏总", "role": "成员"}, {"name": "小陈", "role": "成员"}], ensure_ascii=False)))
        db.ex("INSERT OR REPLACE INTO message(message_id,conversation_id,customer_id,sender,send_time,text) VALUES(?,?,?,?,?,?)",
              (90031, "conv9003", cid, "小陈", 1700000300, "我这边负责财务，对账、发票和报销都找我"))
        r = members.backfill_kp_roles(api=False)
        self.assertGreaterEqual(r["updated"], 1)
        kp = db.jload(db.q1("SELECT kp FROM customer WHERE id=?", (cid,))["kp"], [])
        self.assertEqual([p["name"] for p in kp], ["夏总", "小陈"])  # 不增删原 KP 名单
        roles = {p["name"]: p["role"] for p in kp}
        self.assertEqual(roles["夏总"], "老板")
        self.assertEqual(roles["小陈"], "财务负责人")

    def test_analyze_one_merges_llm_key_people_roles(self):
        db.init()
        cid = "9002"
        db.ex("INSERT OR REPLACE INTO customer(id,name,kp) VALUES(?,?,?)", (cid, "角色分析客户", "[]"))
        db.ex("INSERT OR REPLACE INTO conversation(conversation_id,customer_id,name) VALUES(?,?,?)", ("conv9002", cid, "9002 角色分析群"))
        db.ex("INSERT OR REPLACE INTO message(message_id,conversation_id,customer_id,sender,send_time,text) VALUES(?,?,?,?,?,?)",
              (90021, "conv9002", cid, "阿明", 1700000200, "广告投放和 Listing 优化这块我负责"))
        db.ex("INSERT OR REPLACE INTO message(message_id,conversation_id,customer_id,sender,send_time,text) VALUES(?,?,?,?,?,?)",
              (90022, "conv9002", cid, "阿明", 1700000201, "最近 ACOS 有点高，想调整一下关键词"))
        fake = {"content": json.dumps({
            "summary": "测试", "profile": {}, "requirements": [], "competitors": [],
            "sentiment": {"index": 80, "neg_ratio": 0, "neg_topic": "", "quote": ""},
            "key_people": [{"name": "阿明", "role": "运营负责人"}],
        }, ensure_ascii=False), "model": "mock"}
        settings = {"provider": "deepseek", "base_url": "https://api.example.com/v1", "api_key": "k", "model": "m", "temperature": 0}
        with mock.patch.object(llm, "chat", return_value=fake):
            res = analyze.analyze_one(cid, settings)
        self.assertEqual(res.get("status"), "ok")
        kp = {p["name"]: p["role"] for p in db.jload(db.q1("SELECT kp FROM customer WHERE id=?", (cid,))["kp"], [])}
        self.assertEqual(kp.get("阿明"), "运营负责人")


    def test_analyze_one_marks_service_submit_status(self):
        db.init()
        cid = "9004"
        db.ex("INSERT OR REPLACE INTO customer(id,name,kp) VALUES(?,?,?)", (cid, "提单测试客户", "[]"))
        db.ex("INSERT OR REPLACE INTO conversation(conversation_id,customer_id,name) VALUES(?,?,?)", ("conv9004", cid, "9004 提单测试群"))
        db.ex("INSERT OR REPLACE INTO member(conversation_id,name,display,is_internal,role) VALUES(?,?,?,?,?)",
              ("conv9004", "领星-小美", "领星-小美", 1, "领星"))
        db.ex("INSERT OR REPLACE INTO member(conversation_id,name,display,is_internal,role) VALUES(?,?,?,?,?)",
              ("conv9004", "客户-张总", "客户-张总", 0, "运营负责人"))
        msgs = [
            (90041, "客户-张总", 1700000100, "能不能在订单列表增加一个导出按钮？"),
            (90042, "领星-小美", 1700000200, "收到，这边帮您提个需求哈"),
            (90043, "客户-张总", 1700000300, "利润报表能不能新增毛利率字段？"),
            (90044, "领星-小美", 1700000400, "这个我看看，稍后回复您"),
            (90045, "客户-张总", 1700000500, "建议库存页面增加低库存预警筛选"),
            (90046, "领星-小美", 1700000600, "这个需求产品侧已经登记了"),
        ]
        for mid, sender, t, text in msgs:
            db.ex("INSERT OR REPLACE INTO message(message_id,conversation_id,customer_id,sender,send_time,text) VALUES(?,?,?,?,?,?)",
                  (mid, "conv9004", cid, sender, t, text))
        fake = {"content": json.dumps({
            "summary": "测试", "profile": {},
            "requirements": [
                {"kind": "optimization", "category": "产品功能需求", "title": "订单列表增加导出按钮",
                 "detail": "客户希望订单列表支持新增导出按钮", "priority": "P1", "module_page": "自发货-订单管理",
                 "feedback_role": "运营负责人", "platform": "", "region": "", "competitor": "无",
                 "quick_type": "", "quote": "能不能在订单列表增加一个导出按钮", "quote_sender": "客户-张总",
                 "quote_time": "2023-11-15 06:21", "confidence": 0.9, "service_submitted": False},
                {"kind": "optimization", "category": "产品功能需求", "title": "利润报表新增毛利率字段",
                 "detail": "客户希望利润报表新增毛利率字段", "priority": "P2", "module_page": "财务-利润报表",
                 "feedback_role": "运营负责人", "platform": "", "region": "", "competitor": "无",
                 "quick_type": "", "quote": "利润报表能不能新增毛利率字段", "quote_sender": "客户-张总",
                 "quote_time": "2023-11-15 06:25", "confidence": 0.9,
                 "service_submitted": True, "service_reply_quote": "这个我看看，稍后回复您"},
                {"kind": "optimization", "category": "产品功能需求", "title": "库存页面新增低库存预警筛选",
                 "detail": "客户建议库存页面新增低库存预警筛选", "priority": "P2", "module_page": "库存-库存列表",
                 "feedback_role": "运营负责人", "platform": "", "region": "", "competitor": "无",
                 "quick_type": "", "quote": "建议库存页面增加低库存预警筛选", "quote_sender": "客户-张总",
                 "quote_time": "2023-11-15 06:28", "confidence": 0.9,
                 "service_submitted": True, "service_reply_quote": "这个需求产品侧已经登记了"},
            ],
            "competitors": [],
            "sentiment": {"index": 80, "neg_ratio": 0, "neg_topic": "", "quote": ""},
            "key_people": [],
        }, ensure_ascii=False), "model": "mock"}
        settings = {"provider": "deepseek", "base_url": "https://api.example.com/v1", "api_key": "k", "model": "m", "temperature": 0}
        with mock.patch.object(llm, "chat", return_value=fake):
            res = analyze.analyze_one(cid, settings)
        self.assertEqual(res.get("status"), "ok")
        rows = db.q("SELECT * FROM requirement WHERE customer_id=? ORDER BY id", (cid,))
        by_title = {r["title"]: r for r in rows}
        self.assertEqual(len(rows), 3)
        r1 = by_title["订单列表增加导出按钮"]
        self.assertEqual(r1["submit_status"], "客服已提需求")
        self.assertEqual(r1["submit_evidence"], "收到，这边帮您提个需求哈")
        self.assertEqual(r1["submit_sender"], "领星-小美")
        self.assertEqual(r1["submit_evidence_message_id"], 90042)
        self.assertEqual(r1["submit_time"], 1700000200)
        r2 = by_title["利润报表新增毛利率字段"]
        self.assertEqual(r2["submit_status"], "待提需求")  # AI 误判但证据不是真实提交回复，不算
        self.assertEqual(r2["submit_evidence"], "")
        self.assertIsNone(r2["submit_evidence_message_id"])
        r3 = by_title["库存页面新增低库存预警筛选"]
        self.assertEqual(r3["submit_status"], "客服已提需求")  # 规则未命中时，AI 证据对应到真实我司消息
        self.assertEqual(r3["submit_evidence_message_id"], 90046)

    def test_analyze_one_tracks_tickets_and_updates_result(self):
        db.init()
        cid = "9005"
        db.ex("INSERT OR REPLACE INTO customer(id,name,grade,stage,owner,region,kp) VALUES(?,?,?,?,?,?,?)",
              (cid, "工单测试客户", "A", "实施中", "李四", "深圳南山", "[]"))
        db.ex("INSERT OR REPLACE INTO conversation(conversation_id,customer_id,name) VALUES(?,?,?)",
              ("conv9005", cid, "9005 工单测试群"))
        db.ex("INSERT OR REPLACE INTO member(conversation_id,name,display,is_internal,role) VALUES(?,?,?,?,?)",
              ("conv9005", "领星-小美", "领星-小美", 1, "领星"))
        db.ex("INSERT OR REPLACE INTO member(conversation_id,name,display,is_internal,role) VALUES(?,?,?,?,?)",
              ("conv9005", "客户-李工", "客户-李工", 0, "IT 对接人"))
        msgs = [
            (90051, "客户-李工", 1700000100, "订单审核一直报错，提示库存不足但实际有库存，现在完全无法下单"),
            (90052, "领星-小美", 1700000200, "收到，这边帮您提个工单哈，工单号 TK9005"),
            (90053, "客户-李工", 1700000300, "库存页面偶尔白屏，刷新后才恢复"),
            (90054, "领星-小美", 1700000400, "这个我看看，稍后回复您"),
        ]
        for mid, sender, t, text in msgs:
            db.ex("INSERT OR REPLACE INTO message(message_id,conversation_id,customer_id,sender,send_time,text) VALUES(?,?,?,?,?,?)",
                  (mid, "conv9005", cid, sender, t, text))

        def fake_result(tickets):
            return {"content": json.dumps({
                "summary": "工单测试", "profile": {}, "requirements": [], "competitors": [],
                "tickets": tickets,
                "sentiment": {"index": 70, "neg_ratio": 0.2, "neg_topic": "订单报错", "quote": ""},
                "key_people": [],
            }, ensure_ascii=False), "model": "mock"}

        settings = {"provider": "deepseek", "base_url": "https://api.example.com/v1", "api_key": "k", "model": "m", "temperature": 0}
        ticket1 = {
            "title": "订单审核报错无法下单", "detail": "订单审核提示库存不足，但实际有库存，客户无法下单",
            "severity": "严重", "quote": "订单审核一直报错，提示库存不足但实际有库存，现在完全无法下单",
            "quote_sender": "客户-李工", "quote_time": "2023-11-15 06:21",
            "ticket_submitted": True, "ticket_reply_quote": "收到，这边帮您提个工单哈，工单号 TK9005",
            "ticket_no": "TK9005",
            # AI 误把「稍后回复」当结果反馈，规则/证据校验不应采信
            "result_feedback": True, "result_quote": "这个我看看，稍后回复您", "result_detail": "AI 编造已修复",
            "confidence": 0.9,
        }
        ticket2 = {
            "title": "库存页面白屏", "detail": "库存页面偶尔白屏", "severity": "中",
            "quote": "库存页面偶尔白屏，刷新后才恢复", "quote_sender": "客户-李工", "quote_time": "2023-11-15 06:25",
            "ticket_submitted": True, "ticket_reply_quote": "这个我看看，稍后回复您", "ticket_no": "",
            "result_feedback": False, "confidence": 0.8,
        }
        with mock.patch.object(llm, "chat", return_value=fake_result([ticket1, ticket2])):
            res = analyze.analyze_one(cid, settings)
        self.assertEqual(res.get("status"), "ok")
        self.assertEqual(res.get("tickets"), 1)
        rows = db.q("SELECT * FROM ticket WHERE customer_id=? ORDER BY id", (cid,))
        self.assertEqual(len(rows), 1)
        row = dict(rows[0])
        first_id = row["id"]
        self.assertEqual(row["title"], "订单审核报错无法下单")
        self.assertEqual(row["severity"], "高")
        self.assertEqual(row["ticket_no"], "TK9005")
        self.assertEqual(row["report_evidence_message_id"], 90051)
        self.assertEqual(row["submit_evidence_message_id"], 90052)
        self.assertEqual(row["submit_time"], 1700000200)
        self.assertEqual(row["submit_sender"], "领星-小美")
        self.assertEqual(row["result_status"], "待反馈")
        self.assertEqual(row["result_detail"], "")
        self.assertIsNone(row["result_time"])

        # 后续聊天中客服反馈了工单结果：再次分析（即使模型没再抽这张工单）也要更新同一条记录
        db.ex("INSERT OR REPLACE INTO message(message_id,conversation_id,customer_id,sender,send_time,text) VALUES(?,?,?,?,?,?)",
              (90055, "conv9005", cid, "领星-小美", 1700000900, "工单已经反馈，研发确认是bug，下个版本修复"))
        with mock.patch.object(llm, "chat", return_value=fake_result([])):
            res2 = analyze.analyze_one(cid, settings)
        self.assertEqual(res2.get("status"), "ok")
        self.assertEqual(res2.get("tickets"), 1)
        rows = db.q("SELECT * FROM ticket WHERE customer_id=?", (cid,))
        self.assertEqual(len(rows), 1)
        row2 = dict(rows[0])
        self.assertEqual(row2["id"], first_id)
        self.assertEqual(row2["result_status"], "已反馈")
        self.assertIn("下个版本修复", row2["result_detail"])
        self.assertEqual(row2["result_sender"], "领星-小美")
        self.assertEqual(row2["result_time"], 1700000900)
        self.assertEqual(row2["result_evidence_message_id"], 90055)

        # 再次分析且聊天窗口里仍有结果消息：结果保持，不重复建单
        with mock.patch.object(llm, "chat", return_value=fake_result([])):
            analyze.analyze_one(cid, settings)
        rows = db.q("SELECT * FROM ticket WHERE customer_id=?", (cid,))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["result_status"], "已反馈")
        self.assertEqual(rows[0]["result_time"], 1700000900)


class LLMCase(unittest.TestCase):
    def test_provider_model_catalog(self):
        provs = {p["id"]: p for p in llm.PROVIDERS}
        for p in llm.PROVIDERS:
            self.assertIn("models", p)
            self.assertIsInstance(p["models"], list)
            self.assertIn("default_model", p)
        self.assertEqual(provs["mock"]["models"], ["mock"])
        self.assertEqual(provs["custom"]["models"], [])
        for pid in ("doubao", "deepseek", "openai", "qwen"):
            self.assertIn(provs[pid]["default_model"], provs[pid]["models"])

    def test_list_models_filters_and_errors(self):
        captured = {}

        class Resp:
            def __init__(self, body):
                self._body = body.encode("utf-8")

            def read(self):
                return self._body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout):
            captured["url"] = req.full_url
            captured["method"] = req.get_method()
            captured["auth"] = req.get_header("Authorization")
            return Resp(json.dumps({"data": [
                {"id": "gpt-4o-mini"},
                {"id": "text-embedding-3-small"},
                {"id": "gpt-4.1"},
                {"id": "whisper-1"},
                {"id": "gpt-4o-mini"},
            ]}))

        with mock.patch.object(llm.urllib.request, "urlopen", side_effect=fake_urlopen):
            models = llm.list_models("https://api.example.com/v1/", "sk-x")
        self.assertEqual(models, ["gpt-4o-mini", "gpt-4.1"])
        self.assertEqual(captured["url"], "https://api.example.com/v1/models")
        self.assertEqual(captured["method"], "GET")
        self.assertEqual(captured["auth"], "Bearer sk-x")

        with self.assertRaises(llm.LLMError) as ctx:
            llm.list_models("https://api.example.com/v1", "")
        self.assertIn("API Key", str(ctx.exception))

        with mock.patch.object(llm.urllib.request, "urlopen",
                               side_effect=urllib.error.HTTPError("https://api.example.com/v1/models", 404, "nf", {}, io.BytesIO(b""))):
            with self.assertRaises(llm.LLMError) as ctx:
                llm.list_models("https://api.example.com/v1", "sk-x")
        self.assertIn("模型列表接口", str(ctx.exception))

        with mock.patch.object(llm.urllib.request, "urlopen",
                               side_effect=urllib.error.HTTPError("https://api.example.com/v1/models", 401, "unauth", {}, io.BytesIO(b""))):
            with self.assertRaises(llm.LLMError) as ctx:
                llm.list_models("https://api.example.com/v1", "sk-x")
        self.assertIn("API Key 无效", str(ctx.exception))


        captured = []

        class Resp:
            def __init__(self, body):
                self._body = body.encode("utf-8")

            def read(self):
                return self._body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout):
            captured.append(json.loads(req.data.decode("utf-8")))
            if len(captured) == 1:
                raise urllib.error.HTTPError(req.full_url, 429, "rate", {}, io.BytesIO(b"{}"))
            return Resp(json.dumps({"choices": [{"message": {"content": "ok"}}]}))

        settings = {"provider": "deepseek", "base_url": "https://api.example.com/v1", "api_key": "k", "model": "m", "temperature": 0}
        with mock.patch.object(llm.urllib.request, "urlopen", side_effect=fake_urlopen), \
             mock.patch.object(llm.time, "sleep", return_value=None):
            out = llm.chat(settings, [{"role": "user", "content": "hi"}], max_tokens=10, timeout=1)
        self.assertEqual(out["content"], "ok")
        self.assertEqual(len(captured), 2)          # 429 自动重试一次后成功
        self.assertEqual(captured[0]["temperature"], 0.0)  # 温度 0 不再被 `or 0.1` 吞掉


class PureCase(unittest.TestCase):
    def test_scope_since_and_wecom_fatal(self):
        self.assertEqual(sync.scope_since("today"), sync._today_start())
        self.assertGreater(sync.scope_since("7d"), 0)
        self.assertTrue(wecom.is_fatal_error("failed to read runtime export: Operation not permitted (os error 1)"))
        self.assertTrue(wecom.is_fatal_error("Error: failed to read WeCom runtime"))
        self.assertFalse(wecom.is_fatal_error("decode json error"))

    def test_analyze_feature_strict_filter(self):
        self.assertTrue(analyze._feature_need_ok("需要支持多币种结算", "希望新增多币种结算", "能不能支持多币种", 0.8))
        self.assertFalse(analyze._feature_need_ok("订单报错", "又出 bug 了，订单下单报错", "订单报错", 0.95))

    def test_service_submit_reply_rules_and_detection(self):
        # 规则识别：我司客服 / 顾问确认已帮提需求才算
        for t in ("收到，这边帮您提个需求哈", "我这边帮您提一下需求", "已经帮您提交需求了",
                  "这边给您提个需求", "已反馈给产品同学", "这个需求已经提单了", "帮您反馈给产品经理了"):
            self.assertTrue(analyze.is_service_submit_reply(t), t)
        for t in ("好的，收到", "这个我看看", "稍后帮您提个需求", "还没提需求", "提不了需求",
                  "您这边提个需求，我们看看", "你们帮我提个需求吧"):
            self.assertFalse(analyze.is_service_submit_reply(t), t)

        ctx = {"internal": {"领星-小美"}, "external": {"客户-张总"}}

        def msg(mid, sender, ts, text, conv="c1"):
            return {"message_id": mid, "conversation_id": conv, "sender": sender, "send_time": ts, "text": text, "is_revoke": 0}

        quote = msg(1, "客户-张总", 1000, "能不能在订单列表增加一个导出按钮？")
        msgs = [
            quote,
            msg(2, "领星-小美", 1100, "稍后帮您提个需求"),           # 明确稍后 / 未完成，不算
            msg(3, "客户-张总", 1150, "你们这边帮您提个需求吧"),     # 客户侧发言，不算
            msg(4, "领星-小美", 1200, "好的，这边帮您提个需求哈"),   # 命中
            msg(5, "领星-小美", 1300, "已经帮您提交了"),             # 晚于命中，取最早的命中回复
        ]
        hit = analyze.detect_service_submit(msgs, quote, 1000, ctx)
        self.assertEqual(hit["submit_evidence_message_id"], 4)
        self.assertEqual(hit["submit_evidence"], "好的，这边帮您提个需求哈")
        self.assertEqual(hit["submit_sender"], "领星-小美")
        self.assertEqual(hit["submit_time"], 1200)

        # 没有我司明确回复 → None（默认待提需求）
        hit = analyze.detect_service_submit([quote, msg(2, "领星-小美", 1100, "这个我看看，稍后回复您")], quote, 1000, ctx)
        self.assertIsNone(hit)
        # 超出 14 天窗口 / 不同会话 → 不算
        hit = analyze.detect_service_submit([quote, msg(3, "领星-小美", 1000 + analyze.SUBMIT_REPLY_WINDOW + 10, "已帮您提需求")], quote, 1000, ctx)
        self.assertIsNone(hit)
        hit = analyze.detect_service_submit([quote, msg(3, "领星-小美", 1200, "已帮您提需求", conv="c2")], quote, 1000, ctx)
        self.assertIsNone(hit)
        # AI 兜底必须匹配聊天中真实的我司消息，不能编造或把「稍后回复」当已提
        msgs_ai = [quote, msg(2, "领星-小美", 1100, "这个需求产品侧已经登记了")]
        self.assertIsNone(analyze.detect_service_submit(msgs_ai, quote, 1000, ctx, ai_submitted=True, ai_reply_quote="编造的回复"))
        hit = analyze.detect_service_submit(msgs_ai, quote, 1000, ctx, ai_submitted=True, ai_reply_quote="这个需求产品侧已经登记了")
        self.assertEqual(hit["submit_evidence_message_id"], 2)
        # 成员表未同步内部成员时，也要求明确的「帮您」口吻且非已知客户成员
        ctx2 = {"internal": set(), "external": {"客户-张总"}}
        hit = analyze.detect_service_submit([quote, msg(2, "小美", 1200, "这边帮您提个需求")], quote, 1000, ctx2)
        self.assertEqual(hit["submit_evidence_message_id"], 2)
        self.assertIsNone(analyze.detect_service_submit([quote, msg(2, "客户-张总", 1200, "这边帮您提个需求")], quote, 1000, ctx2))

    def test_ticket_submit_result_rules_and_detection(self):
        # 已提工单话术：规则正反例
        for t in ("收到，这边帮您提个工单哈", "已经帮您提交工单了", "这边给您创建工单",
                  "已提工单，工单号 TK-20261231", "工单已提交", "已经提了工单", "我这边帮您提一下工单",
                  "已经帮您报了个工单，工单编号：A10086"):
            self.assertTrue(analyze.is_ticket_submit_reply(t), t)
        for t in ("好的，收到", "这个我看看", "稍后帮您提个工单", "还没提工单", "没有提工单",
                  "提不了工单", "暂不提工单", "这个不用提工单", "你们帮我提个工单吧",
                  "工单已经提交了吗？"):
            self.assertFalse(analyze.is_ticket_submit_reply(t), t)
        self.assertEqual(analyze.extract_ticket_no("已提工单，工单号：TK-20261231"), "TK-20261231")
        self.assertEqual(analyze.extract_ticket_no("这边帮您创建工单"), "")
        self.assertEqual(analyze.sanitize_ticket_no("#TK-88"), "TK-88")
        self.assertEqual(analyze.sanitize_ticket_no("不是单号"), "")

        # 工单处理结果话术：规则正反例
        for t in ("工单已经反馈了，研发确认是Bug，下个版本修复", "已经帮您修复好了，刷新一下试试",
                  "目前研发还在处理中", "产品回复这个暂时无法复现", "工单排期到下个迭代处理",
                  "工单号 TK1001 研发定位到了，已提测"):
            self.assertTrue(analyze.is_ticket_result_reply(t), t)
        for t in ("好的，收到", "这边帮您提个工单哈", "工单已提交", "还不清楚", "稍后回复您",
                  "还没结果，再等等", "工单已经提交了吗？", "这个问题我看看"):
            self.assertFalse(analyze.is_ticket_result_reply(t), t)

        # 严重程度归一与规则兜底
        self.assertEqual(analyze.normalize_ticket_severity("严重", ""), "高")
        self.assertEqual(analyze.normalize_ticket_severity("一般", ""), "中")
        self.assertEqual(analyze.normalize_ticket_severity("轻微", ""), "低")
        self.assertEqual(analyze.normalize_ticket_severity("", "订单全部报错，完全无法下单"), "高")
        self.assertEqual(analyze.normalize_ticket_severity("", "订单列表偶尔报错"), "中")
        self.assertEqual(analyze.normalize_ticket_severity("", "按钮颜色不太好看"), "低")

        ctx = {"internal": {"领星-小美"}, "external": {"客户-张总"}}

        def msg(mid, sender, ts, text, conv="c1"):
            return {"message_id": mid, "conversation_id": conv, "sender": sender, "send_time": ts, "text": text, "is_revoke": 0}

        quote = msg(1, "客户-张总", 1000, "订单审核一直报错，完全无法下单")
        msgs = [
            quote,
            msg(2, "领星-小美", 1100, "稍后帮您提个工单"),  # 明确稍后，不算
            msg(3, "客户-张总", 1150, "你们帮我提个工单吧"),  # 客户发言，不算
            msg(4, "领星-小美", 1200, "收到，这边帮您提个工单哈，工单号 TK1001"),  # 命中
            msg(5, "领星-小美", 1300, "已经提交工单了"),  # 晚于命中，取最早
        ]
        hit = analyze.detect_ticket_submit(msgs, quote, 1000, ctx)
        self.assertEqual(hit["submit_evidence_message_id"], 4)
        self.assertEqual(hit["submit_sender"], "领星-小美")
        self.assertEqual(hit["submit_time"], 1200)
        self.assertEqual(hit["ticket_no"], "TK1001")
        self.assertIsNone(analyze.detect_ticket_submit([quote, msg(2, "领星-小美", 1100, "这个我看看，稍后回复您")], quote, 1000, ctx))
        self.assertIsNone(analyze.detect_ticket_submit([quote, msg(3, "领星-小美", 1000 + analyze.TICKET_SUBMIT_WINDOW + 10, "已帮您提工单")], quote, 1000, ctx))
        self.assertIsNone(analyze.detect_ticket_submit([quote, msg(3, "领星-小美", 1200, "已帮您提工单", conv="c2")], quote, 1000, ctx))
        # AI 兜底必须对应真实我司消息，且不能把「稍后回复」当已提工单
        msgs_ai = [quote, msg(2, "领星-小美", 1100, "已经反馈给研发处理并建单")]
        self.assertIsNone(analyze.detect_ticket_submit(msgs_ai, quote, 1000, ctx, ai_submitted=True, ai_reply_quote="编造的工单回复"))
        hit_ai = analyze.detect_ticket_submit(msgs_ai, quote, 1000, ctx, ai_submitted=True, ai_reply_quote="已经反馈给研发处理并建单")
        self.assertEqual(hit_ai["submit_evidence_message_id"], 2)
        self.assertIsNone(analyze.detect_ticket_submit(
            [quote, msg(2, "领星-小美", 1100, "这个我看看，稍后回复您")], quote, 1000, ctx,
            ai_submitted=True, ai_reply_quote="这个我看看，稍后回复您"))
        # 成员表没有内部成员时，非已知客户成员也要有明确「帮您」口吻才算
        ctx2 = {"internal": set(), "external": {"客户-张总"}}
        hit2 = analyze.detect_ticket_submit([quote, msg(2, "小美", 1200, "这边帮您提个工单")], quote, 1000, ctx2)
        self.assertEqual(hit2["submit_evidence_message_id"], 2)
        self.assertIsNone(analyze.detect_ticket_submit([quote, msg(2, "客户-张总", 1200, "这边帮您提个工单")], quote, 1000, ctx2))

        # 工单结果识别：只取提单后同会话我司人员的结果反馈
        res_msgs = msgs + [
            msg(6, "领星-小美", 1250, "工单已提交"),  # 仍是提单动作，不是结果
            msg(7, "领星-小美", 1400, "收到，稍后回复您"),
            msg(8, "领星-小美", 1500, "工单已经反馈，研发确认是bug，下个版本修复"),
            msg(9, "领星-小美", 1600, "已经帮您修复好了，刷新试试"),
        ]
        rh = analyze.detect_ticket_result(res_msgs, 1200, 4, "c1", "TK1001", ctx)
        self.assertEqual(rh["result_evidence_message_id"], 8)
        self.assertEqual(rh["result_time"], 1500)
        self.assertIn("下个版本修复", rh["result_detail"])
        self.assertEqual(rh["result_sender"], "领星-小美")
        self.assertIsNone(analyze.detect_ticket_result(res_msgs[:2] + [msg(6, "领星-小美", 1250, "工单已提交"), msg(7, "领星-小美", 1400, "收到，稍后回复您")], 1200, 4, "c1", "TK1001", ctx))
        self.assertIsNone(analyze.detect_ticket_result(res_msgs, 1200, 4, "c2", "TK1001", ctx))
        self.assertIsNone(analyze.detect_ticket_result([msg(1, "领星-小美", 900, "已经帮您修复好了")], 1200, 4, "c1", "TK1001", ctx))
        # AI 结果兜底：证据能对应真实消息才采信；规则未命中时（如带工单号的简短同步）AI 仍需回溯原消息
        res_ai = [quote, msg(2, "领星-小美", 1200, "收到，这边帮您提个工单哈"),
                  msg(3, "领星-小美", 1500, "工单这边我确认一下情况")]
        self.assertIsNone(analyze.detect_ticket_result(res_ai, 1200, 2, "c1", "", ctx, ai_feedback=True, ai_result_quote="AI 编造的修复结果"))
        rh2 = analyze.detect_ticket_result(res_ai, 1200, 2, "c1", "", ctx, ai_feedback=True,
                                           ai_result_quote="工单这边我确认一下情况", ai_result_detail="预计下版本修复")
        self.assertEqual(rh2["result_evidence_message_id"], 3)
        self.assertEqual(rh2["result_detail"], "预计下版本修复")



class NativeFilePickerGuardCase(unittest.TestCase):
    """macOS 内置 WKWebView 的 <input type="file"> 回归守卫：缺少 runOpenPanelWith 会导致导入弹窗按钮点击无反应。"""

    def test_macos_wkwebview_implements_run_open_panel(self):
        swift_path = os.path.join(ROOT, "launcher", "mac", "AppMain.swift")
        if not os.path.exists(swift_path):
            self.skipTest("当前仓库无 macOS 启动器源码")
        src = open(swift_path, encoding="utf-8").read()
        self.assertIn("runOpenPanelWith parameters: WKOpenPanelParameters", src)
        self.assertIn("initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void", src)
        self.assertIn("NSOpenPanel()", src)
        self.assertIn("panel.canChooseFiles = true", src)
        self.assertIn("panel.canChooseDirectories = false", src)
        self.assertIn("completionHandler(response == .OK ? panel.urls : nil)", src)
        self.assertIn("panel.beginSheetModal(for: w, completionHandler: finish)", src)
        self.assertIn("webView.uiDelegate = self", src)
        build = open(os.path.join(ROOT, "launcher", "mac", "build.sh"), encoding="utf-8").read()
        self.assertIn("runOpenPanelWith parameters: WKOpenPanelParameters", build)

    def test_help_document_signature_at_end(self):
        js = open(os.path.join(APP, "static", "app.js"), encoding="utf-8").read()
        css = open(os.path.join(APP, "static", "style.css"), encoding="utf-8").read()
        self.assertIn('class="help-sign">—— 领星小文</div>', js)
        self.assertIn(".help-sign{", css)
        h = js.index("function helpModalHtml()")
        end = js.index("function openHelp()", h)
        body = js[h:end]
        self.assertLess(body.index('class="help-sign">—— 领星小文</div>'), body.index('class="help-foot"'))

    def test_import_modal_uses_explicit_picker_button_and_input(self):
        js = open(os.path.join(APP, "static", "app.js"), encoding="utf-8").read()
        css = open(os.path.join(APP, "static", "style.css"), encoding="utf-8").read()
        self.assertIn('onclick="pickImportFile()">选择表格文件</button>', js)
        self.assertIn('id="importFileInput" class="file-pick-input" type="file"', js)
        self.assertIn("function pickImportFile()", js)
        self.assertIn("el.click();", js)
        self.assertNotIn('display:none" onchange="importCustomerFile(this)"', js)
        self.assertIn(".file-pick-input{", css)


class WindowsAutoConfigCase(unittest.TestCase):
    """Windows 零配置数据源：自动识别 WXWork 根目录 / 历史账号 / 内置 wecom-agent，以及管理员兼容补丁。"""

    def _make_data(self, root, acct, ts, sub=("Data",)):
        d = os.path.join(root, acct, *sub)
        os.makedirs(d, exist_ok=True)
        mdb = os.path.join(d, "message.db")
        with open(mdb, "wb") as f:
            f.write(b"x")
        os.utime(mdb, (ts, ts))
        return d

    def test_data_dir_detects_relocated_root_and_newest_account(self):
        with tempfile.TemporaryDirectory() as td:
            root = os.path.join(td, "WXWork")
            old = self._make_data(root, "111", 1700000000)
            cur = self._make_data(root, "222", 1700000100)
            # Backup / Data.*.old 即使更新也不应被选中
            self._make_data(root, os.path.join("Backup", "999"), 1800000000)
            self._make_data(root, "333", 1800000000, sub=("Data.177.old",))
            env = {k: v for k, v in os.environ.items() if k not in ("WECOM_DATA_DIR", "WECOM_AGENT_DIR")}
            with mock.patch.dict(os.environ, env, clear=True), \
                 mock.patch.object(wecom_win, "_wxwork_roots", return_value=[root]):
                with mock.patch.object(wecom_win.db, "load_settings", return_value={"wecom_data_dir": "", "wecom_agent_dir": ""}):
                    self.assertEqual(os.path.normcase(wecom_win.data_dir()), os.path.normcase(cur))
                # 手动保存的是 WXWork 根目录（如 D:\企微文件\WXWork）时，自动展开到最近活跃账号的 Data
                with mock.patch.object(wecom_win.db, "load_settings", return_value={"wecom_data_dir": root, "wecom_agent_dir": ""}):
                    self.assertEqual(os.path.normcase(wecom_win.data_dir()), os.path.normcase(cur))
                # 手动保存的是账号目录 / Data 目录时也能正确定位
                for saved in (os.path.join(root, "111"), old):
                    with mock.patch.object(wecom_win.db, "load_settings", return_value={"wecom_data_dir": saved, "wecom_agent_dir": ""}):
                        self.assertEqual(os.path.normcase(wecom_win.data_dir()), os.path.normcase(old))
                # 自动识别写入的路径（wecom_data_dir_auto=True）下次仍重新扫描，跟随当前活跃账号
                with mock.patch.object(wecom_win.db, "load_settings", return_value={"wecom_data_dir": old, "wecom_data_dir_auto": True, "wecom_agent_dir": ""}):
                    self.assertEqual(os.path.normcase(wecom_win.data_dir()), os.path.normcase(cur))
                # 用户手动保存的路径默认被尊重；点「重新自动识别」(force=True) 则忽略旧值重新扫描
                with mock.patch.object(wecom_win.db, "load_settings", return_value={"wecom_data_dir": old, "wecom_data_dir_auto": False, "wecom_agent_dir": ""}):
                    self.assertEqual(os.path.normcase(wecom_win.data_dir()), os.path.normcase(old))
                    self.assertEqual(os.path.normcase(wecom_win.data_dir(force=True)), os.path.normcase(cur))
                # 空结果不抛异常
                with mock.patch.object(wecom_win, "_wxwork_roots", return_value=[]):
                    with mock.patch.object(wecom_win.db, "load_settings", return_value={"wecom_data_dir": "", "wecom_agent_dir": ""}):
                        self.assertIsNone(wecom_win.data_dir())

    def test_agent_dir_prefers_bundled_vendor(self):
        with tempfile.TemporaryDirectory() as td:
            pkg = os.path.join(td, "pkg")
            app_dir = os.path.join(pkg, "app")
            vendor = os.path.join(pkg, "vendor", "wecom-agent", "decrypt", "windows")
            other = os.path.join(td, "other-agent", "decrypt", "windows")
            for d in (app_dir, vendor, other):
                os.makedirs(d, exist_ok=True)
            for d in (vendor, other):
                for n in ("run.ps1", "wecom_win.py"):
                    open(os.path.join(d, n), "w").write("x")
            env = {k: v for k, v in os.environ.items() if k not in ("WECOM_DATA_DIR", "WECOM_AGENT_DIR")}
            with mock.patch.dict(os.environ, env, clear=True), \
                 mock.patch.object(wecom_win, "_HERE", app_dir), \
                 mock.patch.object(wecom_win.db, "load_settings", return_value={"wecom_agent_dir": os.path.join(td, "other-agent")}):
                self.assertEqual(os.path.normcase(wecom_win.agent_dir()), os.path.normcase(os.path.join(pkg, "vendor", "wecom-agent")))

    def test_auto_configure_persists_detected_paths(self):
        saved = {}
        settings = {"wecom_agent_dir": "", "wecom_data_dir": ""}
        with mock.patch.object(wecom_win, "agent_dir", return_value=r"D:\app\vendor\wecom-agent"), \
             mock.patch.object(wecom_win, "data_dir", return_value=r"D:\WXWork\222\Data"), \
             mock.patch.object(wecom_win.db, "load_settings", side_effect=lambda: dict(settings)), \
             mock.patch.object(wecom_win.db, "save_settings", side_effect=lambda s: (saved.update(s), settings.update(s))):
            info = wecom_win.auto_configure()
        self.assertEqual(info, {"agent_dir": r"D:\app\vendor\wecom-agent", "data_dir": r"D:\WXWork\222\Data"})
        self.assertEqual(saved.get("wecom_agent_dir"), r"D:\app\vendor\wecom-agent")
        self.assertEqual(saved.get("wecom_data_dir"), r"D:\WXWork\222\Data")
        self.assertTrue(saved.get("wecom_data_dir_auto"))

    def test_friendly_error_translation(self):
        self.assertIn("管理员", wecom_win._friendly_error("Elevated and service sessions are not permitted. At scope.ps1:19"))
        self.assertIn("所有者", wecom_win._friendly_error("Data owner does not match current Windows user."))
        self.assertIn("企业微信", wecom_win._friendly_error("Local authorization check failed."))

    def test_run_strips_polluted_psmodulepath(self):
        captured = {}

        class Done:
            returncode = 0
            stdout = b'{"conversations": []}'
            stderr = b""

        def fake_run(cmd, **kw):
            captured["env"] = kw.get("env") or {}
            return Done()

        env = dict(os.environ)
        env["PSModulePath"] = r"C:\Program Files\PowerShell\7\Modules"
        with tempfile.TemporaryDirectory() as td:
            fake_py = os.path.join(td, "python.exe")
            open(fake_py, "w").write("")
            with mock.patch.dict(os.environ, env, clear=False), \
                 mock.patch.object(wecom_win.sys, "executable", fake_py), \
                 mock.patch.object(wecom_win, "agent_dir", return_value=r"C:\agent"), \
                 mock.patch.object(wecom_win, "data_dir", return_value=r"D:\data"), \
                 mock.patch.object(wecom_win, "_ps_exe", return_value="powershell.exe"), \
                 mock.patch.object(wecom_win.subprocess, "run", side_effect=fake_run):
                out = wecom_win._run(["conversations", "--limit", "1", "--json"])
            self.assertTrue(captured["env"]["PATH"].lower().startswith(td.lower() + os.pathsep))
        self.assertEqual(out, {"conversations": []})
        self.assertTrue(captured["env"])
        self.assertFalse(any(k.lower() == "psmodulepath" for k in captured["env"]))
        self.assertEqual(captured["env"].get("WECOM_DATA_DIR"), r"D:\data")

    def test_wecom_agent_admin_patch_is_idempotent(self):
        import importlib.util
        p = os.path.join(ROOT, "launcher", "windows", "patch_wecom_agent.py")
        spec = importlib.util.spec_from_file_location("patch_wecom_agent_test", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory() as td:
            win = os.path.join(td, "decrypt", "windows")
            os.makedirs(win)
            files = {
                "scope.ps1": (
                    "$identity = [Security.Principal.WindowsIdentity]::GetCurrent()\n"
                    "$caller = $identity.User\n"
                    "if ($Live -or $SubjectId -ne 0) {\n"
                    "    $principal = [Security.Principal.WindowsPrincipal]::new($identity)\n"
                    "    $session = [Diagnostics.Process]::GetCurrentProcess().SessionId\n"
                    "    if ($session -le 0 -or $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {\n"
                    "        throw 'Elevated and service sessions are not permitted.'\n"
                    "    }\n"
                    "}\n"
                    "$owner = (Get-Acl -LiteralPath $path).GetOwner([Security.Principal.SecurityIdentifier])\n"
                    "if (-not $caller.Equals($owner)) { throw 'Data owner does not match current Windows user.' }\n"
                ),
                "scope.py": (
                    "        if win32ts.ProcessIdToSessionId(os.getpid()) <= 0 or shell.IsUserAnAdmin():\n"
                    "            raise PermissionError(\"An unelevated desktop session is required\")\n"
                    "        descriptor = security.GetFileSecurity(str(path), security.OWNER_SECURITY_INFORMATION)\n"
                    "        if descriptor.GetSecurityDescriptorOwner() != caller:\n"
                    "            raise PermissionError(\"File owner does not match current Windows user\")\n"
                ),
                "run.ps1": (
                    "\ufeff# header\nparam([string[]]$Rest)\n$ErrorActionPreference = 'Stop'\n"
                    "    $m.Groups[1].Value | python -X utf8 \"$here\\wecom_win.py\" @Rest\n"
                    "    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
                ),
                "wecom_win.py": "def main():\n    key = bytes.fromhex(sys.stdin.readline(128).strip())\n",
                "wecom_batch.py": "# batch helper\n",
            }
            for name, text in files.items():
                with open(os.path.join(win, name), "w", encoding="utf-8", newline="\n") as f:
                    f.write(text)
            self.assertEqual(mod.main([td]), 0)
            patched = {n: open(os.path.join(win, n), encoding="utf-8").read() for n in files}
            self.assertNotIn("Elevated and service sessions are not permitted", patched["scope.ps1"])
            self.assertIn("$isAdminMember", patched["scope.ps1"])
            self.assertIn("S-1-5-32-544", patched["scope.ps1"])
            self.assertIn("SessionId(os.getpid()) <= 0:", patched["scope.py"])
            self.assertNotIn("IsUserAnAdmin()", patched["scope.py"])
            self.assertIn("TokenGroups", patched["scope.py"])
            self.assertIn("$OutputEncoding", patched["run.ps1"])
            self.assertIn("sync-batch", patched["run.ps1"])
            self.assertIn("wecom_batch.py", patched["run.ps1"])
            self.assertIn('.lstrip("\\ufeff")', patched["wecom_win.py"])
            self.assertEqual(patched["wecom_batch.py"], files["wecom_batch.py"])
            # 旧版已打管理员补丁（含标记但没有 sync-batch）的 vendor 也能增量升级，且不重复加 OutputEncoding
            legacy = (
                "$ErrorActionPreference = 'Stop'\n"
                "$OutputEncoding = [System.Text.UTF8Encoding]::new($false)\n"
                "    $m.Groups[1].Value | python -X utf8 \"$here\\wecom_win.py\" @Rest\n"
                "    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
                "# CI-ADMIN-PATCH\n"
            )
            upgraded = mod.patch_run_ps1(legacy)
            self.assertIn("sync-batch", upgraded)
            self.assertEqual(upgraded.count("$OutputEncoding"), 1)
            self.assertEqual(mod.patch_run_ps1(upgraded), upgraded)
            # 第二次执行不重复改动（幂等）
            self.assertEqual(mod.main([td]), 0)
            again = {n: open(os.path.join(win, n), encoding="utf-8").read() for n in files}
            self.assertEqual(patched, again)
            # 上游代码变化 / 缺文件时显式失败，避免静默产出未打补丁的包
            with tempfile.TemporaryDirectory() as td2:
                os.makedirs(os.path.join(td2, "decrypt", "windows"))
                with self.assertRaises(mod.PatchError):
                    mod.patch_vendor(td2)


class WindowsInstallerGuardCase(unittest.TestCase):
    """Windows 免安装压缩包回归守卫：内置运行时、wecom-agent、不写系统目录（数据在解压目录 app\\data）。"""

    def test_windows_zip_package_sources(self):
        win_dir = os.path.join(ROOT, "launcher", "windows")
        launcher = open(os.path.join(win_dir, "Launcher.cs"), encoding="utf-8").read()
        self.assertIn(r"runtime\\python\\python.exe", launcher)
        self.assertIn(r'psi.EnvironmentVariables["PATH"]', launcher)
        with open(os.path.join(win_dir, "build_zip.ps1"), "rb") as f:
            self.assertEqual(f.read(3), b"\xef\xbb\xbf")  # Windows PowerShell 5.1 需 UTF-8 BOM 才能正确解析中文
        script = open(os.path.join(win_dir, "build_zip.ps1"), encoding="utf-8-sig").read()
        self.assertIn('客户洞察分析系统-$Version-Windows-x64.zip', script)
        self.assertIn('python-3.12.10-embed-amd64.zip', script)
        self.assertIn('pycryptodome', script)
        self.assertIn('pywin32', script)
        self.assertIn(r"vendor\wecom-agent", script)
        self.assertIn('python312._pth', script)
        self.assertIn('CreateFromDirectory', script)
        # 批量同步：构建时把 helper 放进 vendor，run.ps1 补丁加入 sync-batch 分发
        self.assertIn("wecom_batch.py", script)
        self.assertIn(r"decrypt\windows\wecom_batch.py", script)
        self.assertTrue(os.path.isfile(os.path.join(win_dir, "wecom_batch.py")))
        self.assertIn("def fetch_histories", open(os.path.join(ROOT, "app", "wecom_win.py"), encoding="utf-8").read())
        self.assertIn("fetch_histories = _win.fetch_histories", open(os.path.join(ROOT, "app", "wecom.py"), encoding="utf-8").read())
        self.assertIn('免安装压缩包', script)
        self.assertFalse(os.path.exists(os.path.join(win_dir, "Setup.cs")))
        self.assertFalse(os.path.exists(os.path.join(win_dir, "build_installer.ps1")))

    def test_macos_repair_command_script(self):
        path = os.path.join(ROOT, "launcher", "mac", "一键修复并打开.command")
        self.assertTrue(os.path.isfile(path))
        self.assertTrue(os.access(path, os.X_OK))
        src = open(path, encoding="utf-8").read()
        self.assertIn("xattr -dr com.apple.quarantine", src)
        self.assertIn("codesign --verify --deep --strict", src)
        self.assertIn("codesign --force --deep --sign -", src)

class UpdateCheckCase(unittest.TestCase):
    """GitHub Release 更新检测：版本比较、平台安装包选择、缓存、错误降级、接口与前端入口。"""

    def setUp(self):
        with srv._UPDATE_LOCK:
            srv._UPDATE_CACHE["at"] = 0.0
            srv._UPDATE_CACHE["val"] = None

    def tearDown(self):
        with srv._UPDATE_LOCK:
            srv._UPDATE_CACHE["at"] = 0.0
            srv._UPDATE_CACHE["val"] = None

    @staticmethod
    def _release(tag, url="https://github.com/lingxingwen-bot/lingxing-customer-insight/releases/tag/v9.9.9"):
        return {
            "tag_name": tag,
            "name": "客户洞察分析系统 " + tag,
            "html_url": url,
            "published_at": "2027-01-01T10:00:00Z",
            "body": "更新说明",
            "assets": [
                {"name": "客户洞察分析系统-%s-macOS-arm64.dmg" % tag.lstrip("v"), "browser_download_url": "https://example.com/mac.dmg"},
                {"name": "客户洞察分析系统-%s-Windows-x64.zip" % tag.lstrip("v"), "browser_download_url": "https://example.com/win.zip"},
            ],
        }

    def test_parse_version_and_asset_pick(self):
        self.assertEqual(srv._parse_version("v0.29.5"), (0, 29, 5))
        self.assertEqual(srv._parse_version(" 0.29.5-beta "), (0, 29, 5))
        self.assertEqual(srv._parse_version("1.0"), (1, 0, 0))
        self.assertIsNone(srv._parse_version("latest"))
        self.assertGreater(srv._parse_version("0.30.0"), srv._parse_version("0.29.5"))
        self.assertGreater(srv._parse_version("0.29.10"), srv._parse_version("0.29.9"))
        assets = self._release("v9.9.9")["assets"]
        self.assertEqual(srv._pick_release_asset(assets, "darwin"), "https://example.com/mac.dmg")
        self.assertEqual(srv._pick_release_asset(assets, "win32"), "https://example.com/win.zip")
        self.assertEqual(srv._pick_release_asset(assets, "linux"), "")
        self.assertEqual(srv._pick_release_asset([], "darwin"), "")

    def test_newer_release_flags_update_and_picks_platform_download(self):
        with mock.patch.object(srv, "_fetch_github_latest_release", return_value=self._release("v9.9.9")) as m:
            r = srv.api_update_check(force=True)
        self.assertEqual(m.call_count, 1)
        self.assertTrue(r["ok"])
        self.assertTrue(r["has_update"])
        self.assertEqual(r["latest_version"], "9.9.9")
        self.assertEqual(r["tag_name"], "v9.9.9")
        self.assertEqual(r["current_version"], srv.APP_VERSION)
        self.assertEqual(r["release_url"], "https://github.com/lingxingwen-bot/lingxing-customer-insight/releases/tag/v9.9.9")
        self.assertIn(r["download_url"], ("https://example.com/mac.dmg", "https://example.com/win.zip"))
        # 非强制检查命中缓存，不再打 GitHub API
        with mock.patch.object(srv, "_fetch_github_latest_release", return_value=self._release("v9.9.9")) as m2:
            r2 = srv.api_update_check(force=False)
        self.assertEqual(m2.call_count, 0)
        self.assertTrue(r2.get("cached"))
        self.assertTrue(r2["has_update"])
        # force=1 绕过缓存重新拉取
        with mock.patch.object(srv, "_fetch_github_latest_release", return_value=self._release("v" + srv.APP_VERSION)) as m3:
            r3 = srv.api_update_check(force=True)
        self.assertEqual(m3.call_count, 1)
        self.assertFalse(r3.get("cached"))
        self.assertFalse(r3["has_update"])

    def test_same_or_older_release_no_update_and_error_degrades(self):
        with mock.patch.object(srv, "_fetch_github_latest_release", return_value=self._release("v" + srv.APP_VERSION)):
            r = srv.api_update_check(force=True)
        self.assertTrue(r["ok"])
        self.assertFalse(r["has_update"])
        with mock.patch.object(srv, "_fetch_github_latest_release", return_value=self._release("v0.0.1")):
            r2 = srv.api_update_check(force=True)
        self.assertTrue(r2["ok"])
        self.assertFalse(r2["has_update"])
        with mock.patch.object(srv, "_fetch_github_latest_release", side_effect=urllib.error.URLError("network down")) as m:
            e = srv.api_update_check(force=True)
            self.assertFalse(e["ok"])
            self.assertFalse(e["has_update"])
            self.assertIn("无法连接 GitHub", e["error"])
            self.assertIn("/releases/latest", e["release_url"])
            self.assertEqual(m.call_count, 1)
            # 失败结果短缓存，避免每次启动/点击都卡在网络超时
            e2 = srv.api_update_check(force=False)
            self.assertTrue(e2.get("cached"))
            self.assertEqual(m.call_count, 1)

    def test_update_route_and_status_version(self):
        httpd = srv.ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            with mock.patch.object(srv, "_fetch_github_latest_release", return_value=self._release("v9.9.9")):
                with urllib.request.urlopen("http://127.0.0.1:%d/api/update/check?force=1" % port, timeout=10) as resp:
                    self.assertEqual(resp.status, 200)
                    d = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(d["ok"])
            self.assertTrue(d["has_update"])
            self.assertEqual(d["latest_version"], "9.9.9")
            with urllib.request.urlopen("http://127.0.0.1:%d/api/status" % port, timeout=10) as resp:
                st = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(st.get("version"), srv.APP_VERSION)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_frontend_update_button_banner_and_help_guards(self):
        html = open(os.path.join(APP, "static", "index.html"), encoding="utf-8").read()
        self.assertIn('id="btnUpdate"', html)
        self.assertIn('onclick="onUpdateClick()"', html)
        self.assertIn('id="updateBanner"', html)
        js = open(os.path.join(APP, "static", "app.js"), encoding="utf-8").read()
        self.assertIn("/api/update/check", js)
        self.assertIn("function onUpdateClick", js)
        self.assertIn("function openUpdateRelease", js)
        self.assertIn("openExternalUrl", js)
        self.assertIn("messageHandlers.openExternal", js)
        self.assertIn("releases/latest", js)
        self.assertIn("如何检查更新 / 升级", js)
        self.assertIn("checkUpdate(false, { startup: true })", js)
        css = open(os.path.join(APP, "static", "style.css"), encoding="utf-8").read()
        self.assertIn(".update-btn.has-update", css)
        self.assertIn("#updateBanner.show", css)
        self.assertIn("#updateBanner .ub-inner", css)


if __name__ == "__main__":
    unittest.main()
