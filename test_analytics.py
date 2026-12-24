"""v0.6 的独立教学库。只按准入编号构造统计与导出。"""
import sqlite3
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path

import analytics as an
import annotation as a
import clustering as cl
import core
import demand
import insight_report
import lab
import priority
from test_annotation import exercise, example, post


class DashboardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=TemporaryDirectory()
        cls.base=Path(cls.tmp.name)/"seed.db"
        with core.connect(cls.base) as db:
            core.initialize(db)
            exercise(db)
            cls.ids=list(lab.dev(db))
            cls.i=cls.ids[0]
            cls.h=next(r["id"] for r in a.roster(db) if r["team"]==a.TEST)
            lab.seed(db,{str(i):example(db,i) for i in cls.ids})
            demand.dispatch(db,dict(op="build",rev=0,threshold=.35,reason="教学"))
        cls.snapshot=cls.base.read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.path=self.base.with_name(self._testMethodName+".db")
        self.path.write_bytes(self.snapshot)

    def call(self,op="overview",filters=None,**extra):
        with core.connect(self.path) as db:
            return an.dispatch(db,dict(op=op,filters=filters or {},**extra))

    def test_denominators(self):
        x=self.call()
        self.assertEqual((x["public"],x["n"],x["eligible"],x["classified"]),(100,20,20,20))
        self.assertEqual(x["possible"],5*x["needCount"])
        self.assertEqual(x["fields"],3*x["needCount"])
        self.assertEqual(x["full"],0)
        for bars in x["charts"].values():
            self.assertEqual(sum(b["n"] for b in bars),20)
        self.assertEqual(sum(c["n"] for c in x["matrix"]),x["needCount"])

    def test_allowlist(self):
        with core.connect(self.path) as db:
            traces=[]
            db.set_trace_callback(traces.append)
            an.dispatch(db,{"op":"reports"})
            queries=[q for q in traces if "f.summary" in q]
            self.assertEqual(len(queries),20)
            self.assertTrue(all(int(q.split("f.issue_id=")[-1]) in self.ids for q in queries))
        with self.assertRaises(ValueError):
            self.call("raw",id=self.h)
        with self.assertRaises(ValueError):
            self.call("drill",query={"key":"pair","value":[self.i,self.h]})

    def test_filter(self):
        f=dict(product="Dify",start="2026-05-20",end="2026-05-20",language="英文",source="AI 辅助")
        x=self.call(filters=f)
        self.assertEqual((x["n"],x["classified"],x["public"]),(1,1,100))
        self.assertEqual(x["charts"]["product"][0]["label"],"Dify")
        r=self.call("drill",f,query=dict(key="product",value="Dify"))
        self.assertEqual(len(r["records"]),1)
        self.assertNotIn("raw",r["records"][0])
        with self.assertRaises(ValueError):
            self.call("raw",f,id=self.i)

    def test_empty(self):
        r=self.call("reports",dict(start="2027-01-01"))
        self.assertEqual((r["n"],r["needCount"],r["possible"]),(0,0,0))
        self.assertIn("证据不足",r["report"]["md"])
        self.assertNotIn("100.0%",r["report"]["md"])

    def test_bad_input(self):
        for f in [dict(product="虚构"),dict(start="昨天"),dict(end="2020-02-30"),
                  dict(start="2026-01-02",end="2026-01-01"),dict(language=1),dict(state="closed")]:
            with self.assertRaises(ValueError):
                self.call(filters=f)

    def test_no_draft_as_answer(self):
        with core.connect(self.path) as db:
            db.execute("DELETE FROM dev_advice WHERE issue=?",(self.i,))
            post(db,self.i,action="draft")
        self.assertEqual(self.call(filters={"source":"未分类"})["n"],1)
        self.assertEqual(self.call()["classified"],19)

    def test_manual_precedence(self):
        with core.connect(self.path) as db:
            post(db,self.i)
        self.assertEqual(self.call(filters={"source":"人工提交"})["n"],1)
        self.assertEqual(self.call(filters={"source":"AI 辅助"})["n"],19)
        self.assertEqual(self.call()["classified"],20)

    def test_assisted_confirmation(self):
        with core.connect(self.path) as db:
            lab.update(db,dict(op="view",id=self.i))
        with core.connect(self.path) as db:
            lab.update(db,dict(op="confirm",id=self.i,rev=1,values=example(db,self.i)))
        self.assertEqual(self.call(filters={"source":"人工确认辅助稿"})["n"],1)
        self.assertEqual(self.call(filters={"source":"人工确认"})["n"],0)

    def test_drill_confirmation(self):
        q=dict(key="kind",value="功能缺陷")
        p=self.call("drill",query=q)
        self.assertNotIn("records",p)
        with core.connect(self.path) as db:
            self.assertFalse(lab.access(db,self.i)["exposed"])
        out=self.call("drill",query=q,accept=p["consent"])
        self.assertEqual(len(out["records"]),20)
        with core.connect(self.path) as db:
            self.assertTrue(lab.access(db,self.i)["exposed"])
            self.assertFalse(a.current(db,self.i))

    def test_scoped_matrix(self):
        f=dict(product="Dify",language="英文")
        x=self.call(filters=f)
        c=x["matrix"][0]
        out=self.call("drill",f,query=dict(key="matrix",value=[c["level"],c["band"]]))
        self.assertEqual(len(out["records"]),1)
        self.assertEqual(out["records"][0]["language"],"英文")

    def test_report_safe_and_scoped(self):
        r=self.call("reports",dict(product="FastGPT"))["report"]
        self.assertEqual(r["md"].count("\n## "),8)
        self.assertEqual(r["html"].count("<section>"),8)
        self.assertNotIn("langgenius/dify/",r["md"])
        self.assertNotIn("infiniflow/ragflow/",r["md"])
        self.assertIn("labring/FastGPT/",r["md"])
        s=insight_report.render([("测试","口径",["<script>bad()</script>"])])
        self.assertNotIn("<script>",s["html"])

    def test_partial_preserves_identity_not_full_group_advice(self):
        with core.connect(self.path) as db:
            rows=cl.corpus(db)
            other,chosen=sorted(rows)[:2]
            rows[other]["day"]="2026-02-01"
            rows[chosen]["day"]="2026-02-02"
            record=dict(id=other,ids=[other,chosen],name="旧需求标题",plan="旧方案",
                        impact="S1",effort="小",quotes=["",""])
            snapshot=dict(items=[record],weights=priority.WEIGHTS)
            with patch.object(cl,"corpus",return_value=rows),patch.object(demand,"load",return_value=snapshot):
                f=dict(start="2026-02-02",end="2026-02-02")
                x=an.dispatch(db,dict(op="reports",filters=f))
                item=x["priorities"][0]
                self.assertEqual((item["id"],item["count"],item["impact"]),(other,1,"未知"))
                self.assertNotIn("旧方案",x["report"]["md"])
                self.assertIn("仅命中部分工单",x["report"]["md"])
                r=an.dispatch(db,dict(op="drill",filters=f,query=dict(key="demand",value=other)))
                self.assertEqual([v["id"] for v in r["records"]],[chosen])

    def test_cross_product(self):
        with core.connect(self.path) as db:
            rows=cl.corpus(db)
        x=self.call("insights")
        self.assertTrue(x["cross"])
        for r in x["cross"]:
            i,j=r["ids"]
            self.assertNotEqual(rows[i]["product"],rows[j]["product"])
        self.assertFalse(self.call("insights",dict(product="Dify"))["cross"])

    def test_stale_after_block(self):
        with core.connect(self.path) as db:
            db.execute("INSERT INTO annotation_block VALUES(?,?,?,?,?,?)",(self.i,a.DATA,None,"教学",a.ACTOR,a.now()))
        x=self.call()
        self.assertEqual(x["n"],19)
        self.assertEqual(x["needCount"],0)
        self.assertIsNone(x["rev"])
        with self.assertRaises(ValueError):
            self.call("raw",id=self.i)

    def test_same_dimensions_only(self):
        s=priority.signals(2,"S1",1,False,"2026-01-01","2026-01-01","小")
        rows=[dict(id=i,signals=dict(s,**v)) for i,v in enumerate([{},{"impact":None},{"ease":None},{"ease":None}])]
        results=priority.rank(rows,priority.WEIGHTS)
        self.assertEqual([demand.find(results,i)["within"] for i in range(4)],[1,1,1,2])
        self.assertEqual(sum(r["complete"] for r in results),1)
        self.assertEqual(priority.sensitivity(rows,priority.WEIGHTS,1)["ease"],[1,1])
        self.assertEqual(demand.find(results,2)["completeness"],80)
