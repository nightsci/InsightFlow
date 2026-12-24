"""教学库测试，所有外部模型请求均替换为协议响应。"""
from collections import Counter
import json
import unittest
from unittest.mock import patch

import annotation as a
import boundary
import core
import lab
import test_preflight


class ThirdVersion(unittest.TestCase):
    base_case=test_preflight.PlanTest
    setUpClass=classmethod(base_case.setUpClass.__func__)
    tearDownClass=classmethod(base_case.tearDownClass.__func__)
    setUp=base_case.setUp
    answer=base_case.answer
    action=base_case.action
    start=base_case.start
    run_one=base_case.run_one
    make_bulk=base_case.make_bulk

    def test_only_v3(self):
        earlier=[self.run_one(prompt=v) for v in ("V1","V2")]
        args=dict(scope="dev",mode="live",prompt="V3")
        x=self.action("plan",**args)
        self.assertEqual([j["prompt"] for j in x["jobs"]],["V3"])
        self.assertLess(x["jobs"][0]["estimate"],x["jobs"][0]["config"]["budget"])
        rid,=self.action("launch",approval=x["approval"],**args)["runs"]
        for _ in range(20):
            p=self.action("step",run=rid)
        self.assertEqual(p["ok"],20)
        self.assertEqual(self.provider.call_count,22)
        with core.connect(self.file) as db:
            self.assertEqual([len(lab.calls(db,r)) for r in earlier],[1,1])
        with self.assertRaises(ValueError):
            self.action("launch",approval=x["approval"],**args)

    def test_three_way(self):
        ids=[self.run_one(prompt=v) for v in ("V1","V2")]
        rid=self.start(prompt="V3",mode="live",budget=1.5)
        self.action("step",run=rid)
        rows=self.action("compare",runs=ids+[rid])
        self.assertEqual([p["versions"] for p in rows[0]["pairs"]],
                         [["V1","V2"],["V1","V3"],["V2","V3"]])
        for r in rows:
            self.assertEqual(r["verbatim"],1)
            self.assertEqual((r["usage"]["inputs"],r["usage"]["outputs"]),(20,10))
            self.assertIsNone(r["manual"])
        for pair in rows[0]["pairs"]:
            self.assertEqual(pair["overlap"],1)
        with self.assertRaises(ValueError):
            self.action("compare",runs=ids+[ids[1]])

    def test_third_must_match(self):
        ids=[self.run_one(prompt=v) for v in ("V1","V2")]
        rid=self.run_one(prompt="V3",temperature=.3)
        with self.assertRaises(ValueError):
            self.action("compare",runs=ids+[rid])

    def test_quote_guard(self):
        row=boundary.inputs()[-1]
        reply=lab.mock(lab.request(row,self.cfg,lab.prompt("V3")))
        msg=reply["choices"][0]["message"]
        v=json.loads(msg["content"])
        for mood,quote,valid in [("正向","我很满意",True),("负向","",False),
                                  ("中性","逐条",False),("负向","非常失望",False),
                                  ("无法判断","",True),("正向","人工构造教学案例",False)]:
            msg["content"]=a.encode(dict(v,mood=mood,mood_quote=quote))
            if valid:
                lab.parse(reply,row,"V3")
            else:
                with self.assertRaises(ValueError):
                    lab.parse(reply,row,"V3")
        msg["content"]=a.encode(dict(v,mood="正向",mood_quote="我很满意"))
        with self.assertRaises(ValueError):
            lab.parse(reply,dict(row,original="批量同步失败了，逐条点一下就能完成。"),"V3")

    def test_teaching_isolation(self):
        self.assertEqual(Counter(m for _,m,_ in boundary.CASES),dict(正向=3,负向=3,中性=3,无法判断=3))
        self.assertEqual(len(set(s for _,_,s in boundary.CASES)),5)
        with patch.object(core,"connect",side_effect=AssertionError),patch("builtins.print"):
            self.assertEqual(boundary.run()["ok"],12)
        self.provider.assert_not_called()
        for i,r in boundary.inputs().items():
            body=lab.request(r,self.cfg,lab.prompt("V3"))
            self.assertNotIn(r["text"],body["messages"][0]["content"])
            self.assertEqual(set(json.loads(body["messages"][1]["content"])),{"id","title","text"})
            with self.assertRaises(ValueError):
                self.start(prompt="V3",ids=[i])

    def test_bulk_choices(self):
        self.make_bulk()
        for v in ("V2","V3"):
            x=self.action("plan",scope="bulk",mode="mock",prompt=v)
            self.assertEqual([r["prompt"] for r in x["jobs"]],[v])
        with self.assertRaises(ValueError):
            self.start(prompt="V3",ids=[self.h])
        self.provider.assert_not_called()
