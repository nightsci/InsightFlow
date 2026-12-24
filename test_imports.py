"""第二阶段离线验收。每个用例使用临时库，独立于工作台正式数据。"""
import csv
import datetime
import http.client
import io
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from openpyxl import Workbook, load_workbook

import app
import core
import demo_files
import feedback_files as files
import imports
import model


class ImportTests(unittest.TestCase):
    sample = "工单编号,反馈内容,来源,日期\n0007,按钮失效,模拟客服,2026/2/3"

    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.path = Path(box.name) / "isolated.db"
        self.cx = core.connect(self.path)
        self.db = self.cx.__enter__()
        self.addCleanup(self.cx.__exit__, None, None, None)
        core.initialize(self.db)
        self.db.commit()

    def call(self, action, text=None, filename="模拟.csv", **opts):
        data = self.sample if text is None else text
        if isinstance(data, str):
            data = data.encode()
        return imports.process(self.db, action, filename, data, opts, "测试环境")

    def run_import(self, *args, **opts):
        p = self.call("preview", *args, **opts)
        result = self.call("confirm", *args, **opts, ticket=p["ticket"])
        self.db.commit()
        return p, result["batch"]

    def business(self):
        return imports.manage(self.db, {"split":"业务","size":50})["rows"]

    def test_csv_chinese_fields(self):
        self.run_import()
        r, = self.business()
        self.assertEqual((r["external_id"],r["summary"],r["channel"],r["opened_date"]),
                         ("0007","按钮失效","模拟客服","2026-02-03"))
        self.assertTrue(r["created_at"])
        self.assertNotEqual(r["issue_id"],7)

    def test_encoding_and_english_names(self):
        for enc in ("utf-8","utf-8-sig","gb18030"):
            with self.subTest(enc=enc):
                text = "issue_id,summary,channel,opened_date\nA-001,模拟反馈,社区,2026-01-01"
                v = self.call("preview",text.encode(enc))["preview"][0]
                self.assertEqual((v["external_id"],v["feedback_text"],v["source"]),("A-001","模拟反馈","社区"))

    def test_xlsx_multi_sheet_number_format(self):
        wb = Workbook()
        sheet = wb.create_sheet("数据")
        sheet.append(["订单编号","用户反馈","创建日期"])
        sheet.append([7,"测试单元格",datetime.date(2026,1,2)])
        sheet["A2"].number_format = "00000"
        buf = io.BytesIO()
        wb.save(buf)
        with self.assertRaises(files.SheetError) as ctx:
            self.call("parse",buf.getvalue(),"模拟.xlsx")
        self.assertEqual(ctx.exception.sheets,["Sheet","数据"])
        self.run_import(buf.getvalue(),"模拟.xlsx",sheet=1)
        r, = self.business()
        self.assertEqual((r["external_id"],r["opened_date"]),("00007","2026-01-02"))

    def test_xlsx_formula_not_evaluated(self):
        wb = Workbook()
        wb.active.append(["text"])
        wb.active.append(["=2+2"])
        buf = io.BytesIO()
        wb.save(buf)
        p,_ = self.run_import(buf.getvalue(),"模拟.xlsx")
        self.assertEqual(p["counts"]["invalid"],1)
        self.assertIn("公式",p["issues"][0]["notes"][0])

    def test_templates(self):
        for kind in ("csv","xlsx"):
            content = files.template(kind)
            _, headers, rows = files.parse("标准."+kind,content)
            self.assertEqual(headers,list(files.LABELS.values()))
            self.assertEqual(rows,[])
            if kind=="xlsx":
                self.assertEqual(load_workbook(io.BytesIO(content)).active.column_dimensions["A"].number_format,"@")

    def test_empty_and_invalid_file(self):
        for data,name in [(b"","空.csv"),(b"bad","坏.xlsx"),(b"content\n","表头.csv"),(b'\x00',"坏.csv"),
                          (b'content\n"abc',"坏.csv"),(b"A\n1","模拟.xls"),(b"x"*(files.MAX_BYTES+1),"大.csv")]:
            with self.subTest(name=name),self.assertRaises(ValueError):
                self.call("preview",data,name)

    def test_manual_mapping_required(self):
        text = "说明,内部引用\n加载失败,0001"
        with self.assertRaisesRegex(ValueError,"反馈内容"):
            self.call("preview", text)
        for mapping in ({"feedback_text":-1},{"feedback_text":2},{"feedback_text":0,"source":0}):
            with self.assertRaises(ValueError):
                self.call("preview",text,mapping=mapping)
        self.run_import(text,mapping={"feedback_text":0,"external_id":1})
        r, = self.business()
        self.assertEqual((r["summary"],r["external_id"]),("加载失败","0001"))

    def test_raw_text_line_numbers(self):
        p,b = self.run_import('text,source\r\n"  导入失败\r\n    line 2\r\n\r\n结束 ",测试\r\n  ,客服\r\n')
        r, = self.business()
        self.assertEqual(r["raw_text"],"  导入失败\r\n    line 2\r\n\r\n结束 ")
        self.assertEqual(r["summary"],"导入失败\n    line 2\n\n结束")
        self.assertEqual(p["counts"]["invalid"],1)
        self.assertEqual(imports.report(self.db,b)["issues"][-1]["line"],6)

    def test_dates_and_abnormal_columns(self):
        p,_ = self.run_import("content,date,url\n错误,2026/2/29,\n未知,,javascript:void(0)\n短行,20261223\n正常,2024年2月29日,https://example.org/path\n缺失,,")
        self.assertEqual(p["counts"]["invalid"],3)
        self.assertEqual([r["opened_date"] for r in self.business()],["2024-02-29",""])
        self.assertEqual(self.business()[1]["channel"],"未知来源")
        self.assertEqual(self.business()[1]["product"],"")

    def test_same_batch_and_cross_batch(self):
        text = self.sample+"\n0007, 按钮失效 ,模拟客服,2026-02-03"
        p,_ = self.run_import(text)
        self.assertEqual(p["counts"]["skipped"],1)
        p,b = self.run_import(text)
        self.assertEqual(p["counts"]["skipped"],2)
        self.assertEqual(imports.manage(self.db,{})["batches"][0]["status"],"全部重复")
        self.assertEqual(len(self.business()),1)
        self.assertEqual(b,2)

    def test_conflict_no_overwrite(self):
        self.run_import()
        p,b = self.run_import(self.sample.replace("按钮失效","界面异常"))
        self.assertEqual(p["counts"]["conflicts"],1)
        self.assertIn("内容不同",imports.report(self.db,b)["issues"][0]["reason"])
        self.assertEqual(self.business()[0]["summary"],"按钮失效")

    def test_independent_sources_and_builtin_number(self):
        self.run_import("id,text,channel\n48132,模拟甲,甲\n48132,模拟乙,乙")
        self.assertEqual(len(self.business()),2)
        self.assertNotIn(48132,[r["issue_id"] for r in self.business()])
        self.assertEqual(core.rows(self.db)[0]["issue_id"],48132)

    def test_keep_same_content_distinct_tickets(self):
        p,_ = self.run_import("external_id,text\n0001,卡顿\n0002,卡顿")
        self.assertEqual((p["counts"]["success"],p["counts"]["candidates"]),(2,1))
        self.assertEqual([r["candidate"] for r in self.business()],[0,1])

    def test_no_id_disambiguation(self):
        self.run_import("text,date\n慢,2026-12-02\n慢,2026-12-03")
        p,_ = self.run_import("text,date\n慢,2026-12-02")
        self.assertEqual(p["counts"]["skipped"],1)
        p,_ = self.run_import("text\n没有编号\n没有编号")
        self.assertEqual(p["quality"]["uncertain"],1)
        self.assertEqual(p["counts"]["skipped"],1)
        p,_ = self.run_import("text\n没有编号",retain=True)
        self.assertEqual(p["counts"]["success"],1)
        self.assertEqual(len(self.business()),4)

    def test_anonymous_raw_difference_is_candidate(self):
        p,_ = self.run_import('text,date\n" 正文",2026-12-19\n正文,2026-12-19')
        self.assertEqual(p["counts"]["success"],2)
        self.assertEqual(p["counts"]["candidates"],1)
        self.assertEqual([r["raw_text"] for r in self.business()],[" 正文","正文"])

    def test_preview_cancel_writes_nothing(self):
        before = list(self.db.iterdump())
        self.call("parse")
        self.call("preview")
        self.assertEqual(list(self.db.iterdump()),before)

    def test_repeat_and_concurrent_confirm(self):
        ticket=self.call("preview")["ticket"]
        def confirm(_):
            with core.connect(self.path) as db:
                return imports.process(db,"confirm","模拟.csv",self.sample.encode(),{"ticket":ticket},"测试环境")
        with ThreadPoolExecutor(max_workers=2) as workers:
            results=list(workers.map(confirm,range(2)))
        self.assertEqual(sorted(r["repeated"] for r in results),[False,True])
        self.assertEqual([r["batch"] for r in results],[1,1])
        self.assertEqual(len(self.business()),1)

    def test_stale_and_changed_preview(self):
        p=self.call("preview")
        with self.assertRaisesRegex(ValueError,"重新预览"):
            self.call("confirm",self.sample+"2",ticket=p["ticket"])
        self.run_import()
        with self.assertRaisesRegex(ValueError,"重新预览"):
            self.call("confirm",ticket=p["ticket"])
        self.assertEqual(len(imports.manage(self.db,{})["batches"]),1)

    def test_failure_rolls_back_rows_batch_and_exceptions(self):
        self.db.execute("""CREATE TRIGGER interrupt_import BEFORE INSERT ON feedback
            WHEN NEW.summary='触发回滚' BEGIN SELECT RAISE(ABORT,'模拟失败'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.run_import("text\n第一行\n触发回滚")
        self.db.commit()
        for name in ("import_batch","import_exception"):
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM "+name).fetchone()[0],0)
        self.assertEqual(self.business(),[])

    def test_batch_balance_quality_and_fixtures(self):
        base=demo_files.generate(self.path.parent)
        for ext in (".csv",".xlsx"):
            with self.subTest(ext=ext):
                p=self.call("preview",base.with_suffix(ext).read_bytes(),base.name+ext)
                self.assertEqual(p["counts"],dict(total=26,success=20,skipped=2,conflicts=1,invalid=3,candidates=1))
                self.assertEqual(len(p["preview"]),20)
        _,b=self.run_import(base.with_suffix(".csv").read_bytes())
        q=imports.report(self.db,b)["quality"]
        self.assertEqual(q["missing"]["feedback_text"],1)
        self.assertEqual(sum(q["sources"].values()),20)
        batch=imports.manage(self.db,{})["batches"][0]
        self.assertEqual(sum(batch[key] for key in imports.OUTCOMES),batch["total"])

    def test_filters_and_literal_search(self):
        self.run_import("id,content,channel,date\n001,慢了 50%,客服,2026-01-01\n002,慢了,社区,2026-01-02")
        core.review(self.db,dict(issue_id=self.business()[0]["issue_id"],stage="其他",impact="待核实",reason="模拟"))
        opts=dict(q="%",split="业务",source="客服",status="已标注",batch=1,start="2026-01-01",end="2026-01-01")
        self.assertEqual(imports.manage(self.db,opts)["total"],1)
        for k,v in dict(q="找不到",split="演示",source="社区",status="待标注",batch=2,end="2025-12-31").items():
            if k=="end":
                with self.assertRaises(ValueError):
                    imports.manage(self.db,dict(opts,end=v))
            else:
                self.assertEqual(imports.manage(self.db,dict(opts,**{k:v}))["total"],0)
        self.assertEqual(imports.manage(self.db,{"q":"002","split":"业务"})["total"],1)

    def test_page_boundaries(self):
        for size,n in [(10,10),(20,10),(50,30)]:
            r=imports.manage(self.db,{"size":size,"page":2})
            self.assertEqual(len(r["rows"]),n)
            self.assertEqual(r["page"],2 if size<50 else 1)
        with self.assertRaises(ValueError):
            imports.manage(self.db,{"size":1000})

    def test_export_safe_and_annotation_restore(self):
        _,b=self.run_import("id,text,channel\n+0001,=2+2,@客服\n+0001,-异常,@客服")
        record=self.business()[0]
        core.review(self.db,dict(issue_id=record["issue_id"],stage="其他",impact="部分受损",reason="=3"))
        report=list(csv.DictReader(io.StringIO(imports.exceptions(self.db,b).decode("utf-8-sig"))))
        self.assertEqual(report[1]["原文件行号"],"3")
        self.assertEqual(report[1]["反馈内容"],"'-异常")
        self.assertEqual(report[1]["工单编号"],"'+0001")
        self.assertEqual(report[1]["来源"],"'@客服")
        raw=core.csv_output(self.db).decode("utf-8-sig")
        self.assertIn("'=2+2",raw)
        self.assertIn("'=3",raw)
        self.db.execute("DELETE FROM review WHERE issue_id=?",(record["issue_id"],))
        self.assertEqual(core.import_old(self.db,raw),1)

    def test_restart_state_evaluation_and_sql(self):
        original=core.rows(self.db)
        self.run_import()
        key=self.business()[0]["issue_id"]
        core.review(self.db,dict(issue_id=key,stage="其他",impact="任务受阻",reason="验收占位"))
        self.db.commit()
        for _ in range(2):
            with app.server(dbfile=self.path), core.connect(self.path) as db:
                state=core.state(db)
                self.assertEqual(state["rows"][:30],original)
                self.assertEqual(state["rows"][30]["issue_id"],key)
                self.assertEqual(state["counts"]["业务"][0]["blocked"],1)
                self.assertFalse(state["counts"]["试标"])
                self.assertEqual(state["results"],{"试标":{},"留出":{}})
                with self.assertRaises(ValueError):
                    model.pending(db,"业务","v1")
                with patch("pathlib.Path.open",side_effect=AssertionError("日常读取不应访问文件")):
                    self.assertEqual(len(core.rows(db)),31)

    def test_upgrade_legacy_reviews_predictions_decisions(self):
        with core.connect(self.path.parent/"legacy.db") as old:
            old.executescript(core.SCHEMA)
            initial=core.rows(self.db)
            old.executemany("INSERT INTO feedback VALUES(:issue_id,:opened_date,:split,:summary,:source)",initial)
            k=initial[3]["issue_id"]
            core.review(old,dict(issue_id=k,stage="其他",impact="部分受损",reason="旧标注"))
            core.save_choice(old,dict(issue_id=k,why="旧理由",plan="旧计划",check_result="旧条件"))
            old.execute("INSERT INTO prediction(issue_id,version,stage) VALUES(?,'v1','其他')",(k,))
            def snapshot():
                return [[tuple(r) for r in old.execute("SELECT * FROM "+t)] for t in ("review","prediction","decision")]
            expected=snapshot()
            for _ in range(2):
                core.initialize(old)
                self.assertEqual(snapshot(),expected)
                self.assertEqual(old.execute("PRAGMA user_version").fetchone()[0],2)
                self.assertEqual(old.execute("PRAGMA foreign_key_check").fetchall(),[])
                self.assertEqual(len(core.rows(old)),30)

    def test_http_upload_isolated_limits_and_token(self):
        with app.server(dbfile=self.path) as srv:
            thread=threading.Thread(target=srv.serve_forever,daemon=True)
            thread.start()
            try:
                def post(route,data,token=srv.token):
                    c=http.client.HTTPConnection(*srv.server_address,timeout=5)
                    mime="application/json" if route=="/import" else "application/octet-stream"
                    c.request("POST",route,data,{"X-Local-Token":token,"Content-Type":mime,"X-Filename":"test.csv"})
                    r=c.getresponse()
                    result=r.status,r.read()
                    c.close()
                    return result
                payload=b"content\n"+(b"x"*100+b"\n")*3100
                self.assertEqual(post("/feedback/parse",payload)[0],200)
                self.assertEqual(post("/feedback/parse",b"content\nx","bad")[0],403)
                self.assertEqual(post("/import",payload)[0],400)
                with patch.object(files,"MAX_BYTES",100):
                    self.assertEqual(post("/feedback/parse",b"x"*101)[0],413)
                self.assertEqual(self.business(),[])
            finally:
                srv.shutdown()
                thread.join()


if __name__=="__main__":
    unittest.main()
