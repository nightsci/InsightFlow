"""只使用临时教学样本，网络层全部替换为本地响应。"""
import json
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import core
import annotation as a
import evaluation as ev
import lab
import model
from test_annotation import exercise, example, post


class LabTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.base=Path(cls.tmp.name)/"base.db"
        with core.connect(cls.base) as db:
            core.initialize(db)
            exercise(db)
            lab.seed(db,{str(i):example(db,i) for i in lab.dev(db)})

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.file=self.base.with_name(self._testMethodName+".db")
        self.file.write_bytes(self.base.read_bytes())
        with core.connect(self.file) as db:
            self.ids=list(lab.dev(db))
            self.h=next(r["id"] for r in a.roster(db) if r["team"]==a.TEST)
            self.i=self.ids[0]
            self.v=example(db,self.i)
        self.cfg=dict(prompt="V1",mode="mock",model=model.MODEL,temperature=0,
                      max_tokens=768,retries=1,budget=5,ids=[self.i])
        for p in [patch.dict("os.environ",INSIGHTFLOW_LIVE="YES",DEEPSEEK_API_KEY=secrets.token_hex()),
                  patch("lab.time.sleep"),patch("urllib.request.urlopen",side_effect=AssertionError("禁止联网"))]:
            p.start()
            self.addCleanup(p.stop)
        provider=patch.object(model,"completion",side_effect=self.answer)
        self.provider=provider.start()
        self.addCleanup(provider.stop)

    def answer(self,body,key,timeout):
        self.assertEqual(timeout,45)
        r=lab.mock(body)
        r.update(model="test-model",usage=dict(prompt_tokens=20,completion_tokens=10,prompt_cache_hit_tokens=5))
        return r

    def action(self,op,**kwargs):
        with core.connect(self.file) as db:
            return ev.dispatch(db,dict(op=op,**kwargs))

    def start(self,**changes):
        b={**self.cfg,**changes}
        p=self.action("preview",**b)
        return self.action("start",approval=p["fingerprint"],**b)["run"]

    def run_one(self,**changes):
        rid=self.start(mode="live",**changes)
        self.action("step",run=rid)
        return rid

    def submit(self):
        with core.connect(self.file) as db:
            post(db,self.i)

    def test_blind_and_inputs(self):
        with core.connect(self.file) as db:
            home=ev.home(db)
            self.assertEqual(len(home["tasks"]),20)
            self.assertNotIn(self.v["summary"],str(home))
            self.assertNotIn(lab.SOURCE,str(a.overview(db)))
            r=lab.task(db,self.i)
            msg=lab.request(r,self.cfg,lab.prompt("V2"))["messages"]
            self.assertEqual(set(json.loads(msg[1]["content"])),{"id","title","text"})
            self.assertNotIn("hidden-label",str(msg))
            self.assertIn("教学示例",msg[0]["content"])

    def test_block_before_read(self):
        with patch.object(a,"detail",side_effect=AssertionError("不可读取正文")):
            for op in ["view","edit","confirm","certify"]:
                with self.assertRaises(ValueError):
                    self.action(op,id=self.h)
            with self.assertRaises(ValueError):
                self.start(ids=[self.h])

    def test_batch_and_revision(self):
        self.submit()
        batch=self.action("batch")
        self.assertEqual({r["issue"] for r in batch},set(self.ids))
        self.action("edit",id=self.i,rev=1,values=dict(self.v,summary="新建议"))
        with self.assertRaises(ValueError):
            self.action("confirm",id=self.i,rev=1,values=self.v)
        self.action("confirm",id=self.i,rev=2,values=dict(self.v,summary="新建议"))
        x=self.action("view",id=self.i)
        self.assertEqual(x["record"]["confirmed"],1)
        self.assertEqual(x["first"]["content"],self.v)
        with core.connect(self.file) as db:
            self.assertEqual(len(a.current(db,self.i)),1)
            self.assertEqual(json.loads(a.current(db,self.i)[0]["payload"]),self.v)

    def test_wrong_quote_enum_and_review(self):
        self.action("view",id=self.i)
        for change in [dict(quote="拼凑的证据"),dict(kind="异常"),dict(uncertain="是",notes="需确认")]:
            with self.assertRaises(ValueError):
                self.action("confirm",id=self.i,rev=1,values={**self.v,**change})

    def test_seed_immutable(self):
        with core.connect(self.file) as db:
            records={str(i):example(db,i) for i in self.ids}
            lab.seed(db,records)
            records[str(self.i)]["summary"]="覆盖"
            with self.assertRaises(ValueError):
                lab.seed(db,records)
            self.assertEqual(db.execute("SELECT count(*) FROM dev_advice").fetchone()[0],20)

    def test_exposure_permanent(self):
        self.action("view",id=self.i)
        self.submit()
        with self.assertRaises(ValueError):
            self.action("certify",id=self.i,rev=1,independent=True)

    def test_mock_restart(self):
        rid=self.start(ids=self.ids)
        for n in range(20):
            p=self.action("step",run=rid)
            self.assertEqual(p["ok"],n+1)
        self.assertEqual(self.action("step",run=rid)["attempts"],20)
        self.assertIsNone(p["tokens"])
        self.assertIsNone(p["avg_ms"])
        self.assertIsNone(p["cost"])
        self.provider.assert_not_called()
        with self.assertRaises(ValueError):
            self.action("compare",runs=[rid])

    def test_limits(self):
        for b in [dict(ids=[]),dict(ids=self.ids+[999]),dict(ids=[self.i]*2),dict(retries=3),
                  dict(temperature=2),dict(mode="live",budget=0),dict(model="foo"),dict(prompt="v3")]:
            with self.assertRaises(ValueError):
                self.start(**b)
        with patch.dict("os.environ",INSIGHTFLOW_LIVE="NO"),self.assertRaises(ValueError):
            self.start(mode="live")
        x=self.action("preview",**self.cfg)
        self.assertEqual(x["max_calls"],2)
        with self.assertRaises(ValueError):
            self.action("start",approval=x["fingerprint"],**dict(self.cfg,mode="live"))

    def test_resume_gate_and_snapshot(self):
        rid=self.start(mode="live")
        self.assertEqual(self.action("snapshot",run=rid),lab.prompt("V1"))
        with patch.dict("os.environ",DEEPSEEK_API_KEY=""),self.assertRaises(ValueError):
            self.action("step",run=rid)
        self.provider.assert_not_called()

    def test_timeout_limited_no_secret(self):
        self.provider.side_effect=TimeoutError("不能显示")
        rid=self.run_one()
        for _ in range(3):
            p=self.action("step",run=rid)
        self.assertEqual(self.provider.call_count,2)
        self.assertFalse(p["pending"])
        self.assertNotIn("不能显示",str(p))
        self.assertIsNone(p["cost"])

    def test_parse(self):
        with core.connect(self.file) as db:
            r=lab.task(db,self.i)
            ans=lab.mock(lab.request(r,self.cfg,""))
            v=lab.parse(ans,r)
            for extra in [dict(quote="拼接"),dict(id=True),dict(kind="Bug"),dict(mood=""),
                          dict(severity="S5"),dict(module=""),dict(reason=""),dict(label="答案")]:
                ans["choices"][0]["message"]["content"]=a.encode({**v,**extra})
                with self.assertRaises(ValueError):
                    lab.parse(ans,r)

    def test_reject_bad_reply_recover_cost(self):
        bad=self.answer(lab.request(dict(id=self.i,title="",text="教学"),self.cfg,""),"",45)
        bad["choices"][0]["message"]["content"]="空"
        with patch.object(model,"completion",return_value=bad):
            rid=self.run_one()
        p=self.action("step",run=rid)
        self.assertEqual((p["tokens"],p["ok"],p["models"]),(60,1,["test-model"]))
        self.assertAlmostEqual(p["unit"],2*(5*.04+15*2+10*8)/1e6)
        self.assertGreaterEqual(p["avg_ms"],0)

    def test_ai_not_accuracy(self):
        self.action("view",id=self.i)
        self.action("confirm",id=self.i,rev=1,values=self.v)
        self.submit()
        score=self.action("compare",runs=[self.run_one()])[0]
        self.assertIsNone(score["manual"])
        self.assertIn("agreement",score["ai"]["dims"]["kind"])
        self.assertNotIn("accuracy",str(score))

    def test_independent_pair(self):
        self.submit()
        self.action("certify",id=self.i,rev=1,independent=True)
        pair=[self.run_one(prompt=v) for v in ("V1","V2")]
        scores=self.action("compare",runs=pair)
        self.assertEqual(len(scores),2)
        self.assertEqual(scores[0]["manual"]["n"],1)
        self.assertTrue(scores[1]["manual"]["cases"][0]["diffs"])
        with core.connect(self.file) as db:
            post(db,self.i,v=dict(self.v,summary="重新核查教学样本"))
        self.assertIsNone(self.action("compare",runs=pair)[0]["manual"])

    def test_unmatched_config_or_cohort(self):
        one=self.run_one()
        for two in [one,self.run_one(prompt="V2",ids=self.ids[:2]),self.run_one(prompt="V2",temperature=.2)]:
            with self.assertRaises(ValueError):
                self.action("compare",runs=[one,two])

    def test_previous_exposure_and_unfinished(self):
        with self.assertRaises(ValueError):
            self.action("certify",id=self.i,rev=0,independent=True)
        self.submit()
        with core.connect(self.file) as db:
            db.execute("INSERT INTO dev_access(issue,spec,exposed) VALUES(?,?,?)",(self.i,"旧版",a.now()))
        with self.assertRaises(ValueError):
            self.action("certify",id=self.i,rev=1,independent=True)

    def test_changed_input(self):
        rid=self.run_one(ids=self.ids[:2])
        with core.connect(self.file) as db:
            db.execute("UPDATE feedback SET title='变更标题' WHERE issue_id IN (?,?)",self.ids[:2])
        with self.assertRaises(ValueError):
            self.action("compare",runs=[rid])
        with self.assertRaises(ValueError):
            self.action("step",run=rid)
        self.assertEqual(self.provider.call_count,1)

    def test_partial_common_only(self):
        first=self.run_one(ids=self.ids[:2])
        second=self.run_one(prompt="V2",ids=self.ids[:2])
        self.action("step",run=first)
        rows=self.action("compare",runs=[first,second])
        self.assertEqual([x["matched"] for x in rows],[1,1])
        self.assertEqual(len(rows[0]["outputs"]),1)
        with core.connect(self.file) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM dev_access").fetchone()[0],1)

    def test_matrix(self):
        v=dict(self.v,reason="教学对照")
        w=dict(v,kind="使用咨询")
        s=ev.measures({1:v,2:w,3:w},{1:v,2:v,3:w},True)
        k=s["dims"]["kind"]
        self.assertAlmostEqual(k["accuracy"],2/3)
        self.assertAlmostEqual(k["macro_f1"],2/3)
        self.assertEqual((k["precision"],k["recall"],s["evidence"]),(.75,.75,1))
        self.assertEqual(sum(r[2] for r in k["matrix"]),3)
        self.assertIsNone(ev.measures({}, {},True))
