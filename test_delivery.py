"""发布验证仅使用教学库、公开展示快照与本地模拟。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import analytics
import annotation as a
import core
import demand
import holdout_eval
import lab
import predictions
import test_annotation
import test_preflight
import validation


class Release(unittest.TestCase):
    def test_static(self):
        files={p.name for p in Path("demo").iterdir()}
        self.assertTrue(files<={"index.html","demo.js","style.css","data.js","report.pdf","report.html","report.md",".nojekyll"})
        js=Path("demo/demo.js").read_text("utf8")
        self.assertNotIn("fetch(",js)
        self.assertIn("connect-src 'none'",Path("demo/index.html").read_text("utf8"))

    def test_public_whitelist(self):
        text=Path("demo/data.js").read_text("utf8")
        data=json.loads(text.split("=",1)[1].strip().rstrip(";"))
        self.assertEqual(len(data["items"]),12)
        for item in data["items"]:
            self.assertTrue(item["url"].startswith("https://github.com/"))
            self.assertLess(len(item["quote"]),150)
            self.assertFalse(set(item)&{"id","raw","text","summary","labels","original","run"})
        self.assertEqual(len(data["experiments"]),3)

    def test_fallback(self):
        with tempfile.TemporaryDirectory() as t,patch.object(validation,"CACHE",Path(t)/"missing"):
            self.assertIsNone(validation.lookup({}))
            validation.CACHE.write_text("invalid",encoding="utf8")
            self.assertIsNone(validation.lookup({}))
        for s in ["增长20%","提升三成","<script>","https://example.org"]:
            self.assertFalse(validation.valid(dict(interpretation="测试",suggestion=s)))

    def test_report_budget_and_scope(self):
        rows={1:dict(product="Dify",kind="使用咨询",module="数据管理",severity="信息不足")}
        notes={"interpretation":"导入流程值得核查","suggestion":"复查字段映射"}
        reply={"choices":[dict(message={"content":json.dumps(notes)},finish_reason="stop")]}
        with tempfile.TemporaryDirectory() as folder, patch.object(validation,"CACHE",Path(folder)/"base.json"), \
                patch.object(lab,"live",return_value=True), patch.dict("os.environ",DEEPSEEK_API_KEY="fixture"), \
                patch.object(validation.model,"completion",return_value=reply) as call:
            data=validation.facts(rows)
            with patch.object(validation.pf,"reserve",return_value=.11):
                validation.generate(data,scoped=True)
            call.assert_not_called()
            validation.generate(data,scoped=True)
            validation.generate(data,scoped=True)
            self.assertEqual(call.call_count,1)
            self.assertEqual(validation.lookup(rows),notes)
            self.assertIsNone(validation.lookup({}))
            self.assertFalse(validation.CACHE.exists())

    def test_release_fingerprints(self):
        import hashlib
        import deploy_pages
        config=json.loads(Path("pages.json").read_text("utf8"))
        self.assertEqual(set(config["files"]),deploy_pages.SITE)
        for name,digest in config["files"].items():
            self.assertEqual(hashlib.sha256(Path("demo",name).read_bytes()).hexdigest(),digest)

    def test_holdout_gate(self):
        with tempfile.TemporaryDirectory() as folder,core.connect(Path(folder)/"test") as db:
            core.initialize(db)
            test_annotation.exercise(db)
            with patch.object(a,"detail",side_effect=AssertionError):
                with self.assertRaises(ValueError):
                    holdout_eval.assess(db,[])
            for i in lab.dev(db):
                test_annotation.post(db,i)
            a.transition(db,"freeze")
            with self.assertRaises(ValueError):
                holdout_eval.assess(db,[])
            fixture=[]
            for r in a.roster(db):
                if r["team"]==a.TEST:
                    i=r["id"]
                    test_annotation.post(db,i)
                    v=test_annotation.example(db,i)
                    fixture.append(dict(id=i,reason="教学",**{k:v[k] for k in (*lab.DIMS,"quote","summary","expected","uncertain")}))
            with self.assertRaises(ValueError):
                holdout_eval.assess(db,fixture[:-1])
            result=holdout_eval.assess(db,fixture)
            self.assertEqual(result["n"],80)
            self.assertIn("matrix",result["dims"]["kind"])
            with self.assertRaises(ValueError):
                holdout_eval.assess(db,fixture)

    def test_teaching_not_in_production(self):
        self.assertEqual(set(validation.facts({})),{"product","kind","module","severity"})
        self.assertNotIn("text",validation.body({})["messages"][1]["content"])


class Forecast(unittest.TestCase):
    base_case=test_preflight.PlanTest
    setUpClass=classmethod(base_case.setUpClass.__func__)
    tearDownClass=classmethod(base_case.tearDownClass.__func__)
    setUp=base_case.setUp
    answer=base_case.answer
    action=base_case.action
    start=base_case.start
    run_one=base_case.run_one
    make_bulk=base_case.make_bulk

    def test_history_priority(self):
        self.run_one(prompt="V2")
        self.run_one(prompt="V3")
        with core.connect(self.file) as db:
            rows=analytics.scope(db,{})[1]
            self.assertEqual(rows[self.i]["source"],predictions.SOURCE)
            self.assertEqual(rows[self.i]["values"]["run"],1)
            test_annotation.post(db,self.i)
            self.assertEqual(analytics.scope(db,{})[1][self.i]["source"],"人工提交")
            self.assertEqual(len(lab.calls(db,1)),1)

    def test_invalidated_by_edit(self):
        self.run_one(prompt="V2")
        with core.connect(self.file) as db:
            db.execute("UPDATE feedback SET title='新标题' WHERE issue_id=?",(self.i,))
            self.assertNotEqual(analytics.scope(db,{})[1][self.i]["source"],predictions.SOURCE)

    def test_failure_review(self):
        self.make_bulk()
        self.provider.side_effect=TimeoutError()
        self.run_one(prompt="V2",scope="bulk",retries=0)
        with core.connect(self.file) as db:
            x,rows,needs=analytics.scope(db,{})
            self.assertEqual(rows[self.i]["source"],predictions.FAILED)
            self.assertFalse(rows[self.i]["values"])
            self.assertIn(self.i,analytics.subset(rows,needs,dict(key="quality",value="review")))

    def test_reuse_same_product(self):
        self.make_bulk()
        j=self.ids[3]
        with core.connect(self.file) as db:
            db.execute("DELETE FROM sample_candidate WHERE issue_id=?",(j,))
            db.execute("UPDATE feedback SET (product,title,summary,raw_text)=(SELECT product,title,summary,raw_text FROM feedback WHERE issue_id=?) WHERE issue_id=?",(self.i,j))
        self.run_one(prompt="V2",scope="bulk")
        with core.connect(self.file) as db:
            rows=analytics.scope(db,{})[1]
            self.assertEqual(rows[j]["source"],predictions.REUSED)
            self.assertEqual(rows[j]["values"]["reused_from"],self.i)
            self.provider.assert_called_once()
