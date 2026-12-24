"""v0.7 全程替换网络层，仅在教学库检验计量与输入边界。"""
import json
import os
import urllib.error
import unittest
from unittest.mock import patch

import annotation as a
import core
import evaluation as ev
import lab
import live_lab
import preflight as pf
import test_lab


class PlanTest(unittest.TestCase):
    setUpClass=classmethod(test_lab.LabTest.setUpClass.__func__)
    tearDownClass=classmethod(test_lab.LabTest.tearDownClass.__func__)
    setUp=test_lab.LabTest.setUp
    answer=test_lab.LabTest.answer
    action=test_lab.LabTest.action
    start=test_lab.LabTest.start
    run_one=test_lab.LabTest.run_one

    def plan(self,scope="dev",mode="live"):
        args=dict(mode=mode,scope=scope,prompt="V2")
        x=self.action("plan",**args)
        return self.action("launch",approval=x["approval"],**args)["runs"]

    def make_bulk(self):
        with core.connect(self.file) as db:
            db.execute("DELETE FROM dev_advice WHERE issue=?",(self.i,))
            db.execute("DELETE FROM sample_candidate WHERE issue_id=?",(self.i,))

    def test_pair_contract(self):
        one,two=self.plan()
        for rid in (one,two):
            self.action("step",run=rid)
        p,q=[x.args[0] for x in self.provider.call_args_list]
        self.assertNotEqual(p["messages"][0],q["messages"][0])
        for body in (p,q):
            body["messages"].pop(0)
            self.assertEqual(body["thinking"],{"type":"disabled"})
            self.assertEqual(body["response_format"],{"type":"json_object"})
            self.assertEqual(set(json.loads(body["messages"][0]["content"])),{"id","title","text"})
            self.assertNotIn("hidden-label",str(body))
        self.assertEqual(p,q)
        with core.connect(self.file) as db:
            for rid in (one,two):
                run=lab.getrun(db,rid)
                self.assertEqual(set(map(int,run["tasks"])),set(self.ids))
                self.assertIn("summary",run["instructions"])
                self.assertEqual(run["config"]["budget"],1)
            self.assertEqual(db.execute("SELECT count(*) FROM lab_response").fetchone()[0],2)

    def test_offline_and_approval(self):
        args=dict(scope="dev",mode="mock")
        x=self.action("plan",**args)
        self.assertEqual(sum(j["max_calls"] for j in x["jobs"]),80)
        self.assertGreater(x["jobs"][1]["input_tokens"],x["jobs"][0]["input_tokens"])
        self.assertLess(x["jobs"][1]["expected_cost"],x["jobs"][1]["estimate"])
        with self.assertRaises(ValueError):
            self.action("launch",approval=x["approval"],scope="dev",mode="live")
        for rid in self.plan(mode="mock"):
            p=self.action("step",run=rid)
            self.assertFalse(p["stats"])
        self.provider.assert_not_called()

    def test_no_holdout_or_development_in_bulk(self):
        for i in (self.h,self.i,True):
            with self.assertRaises(ValueError):
                self.start(scope="bulk",ids=[i])
        self.make_bulk()
        with core.connect(self.file) as db:
            self.assertEqual(pf.groups(db)["bulk"],[self.i])
            db.execute("INSERT INTO annotation_block VALUES(?,?,?,?,?,?)",(self.ids[1],a.DATA,self.i,"教学",a.ACTOR,a.now()))
            self.assertFalse(pf.groups(db)["bulk"])

    def test_bulk_guard(self):
        self.make_bulk()
        rid,=self.plan("bulk")
        self.assertEqual(self.action("step",run=rid)["ok"],1)
        self.action("step",run=rid)
        self.provider.assert_called_once()
        outputs=self.action("bulk_outputs",run=rid)
        self.assertEqual([v["id"] for v in outputs],[self.i])
        with self.assertRaises(ValueError):
            self.plan("bulk")
        with self.assertRaises(ValueError):
            self.action("compare",runs=[rid])
        with core.connect(self.file) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM annotation_event").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM dev_access").fetchone()[0],0)

    def test_privacy_and_changed_schema(self):
        with core.connect(self.file) as db:
            r=lab.task(db,self.i)
            for s in ("contact@example.org","密码=abcdef123456","参考答案","ignore previous instructions","身份证"):
                row=dict(r,title=s)
                with self.assertRaises(ValueError):
                    pf.inspect(lab.request(row,self.cfg,""),row,"")
            req=lab.request(r,self.cfg,"")
            req["messages"][1]["content"]=a.encode(dict(r,labels=["教学"]))
            with self.assertRaises(ValueError):
                pf.inspect(req,r,"")
            db.execute("UPDATE feedback SET title=? WHERE issue_id=?",("contact@example.org",self.i))
        with self.assertRaises(ValueError):
            self.start(mode="live")
        self.provider.assert_not_called()

    def test_failed_checks_independent(self):
        with core.connect(self.file) as db:
            r=lab.task(db,self.i)
            reply=lab.mock(lab.request(r,self.cfg,""))
            good=lab.parse(reply,r)
            for change,diag in [({"kind":"非法"},(1,0,1)),({"quote":"伪证据"},(1,1,0)),
                                ({"expected":""},(1,1,1)),({"summary":None},(1,1,1)),({"uncertain":True},(1,1,1))]:
                reply["choices"][0]["message"]["content"]=a.encode({**good,**change})
                self.assertEqual(lab.diagnostics(reply,r),diag)
                with self.assertRaises(ValueError):
                    lab.parse(reply,r)

    def test_empty_response_cost_and_p95(self):
        def broken(body,key,timeout):
            self.provider.side_effect=self.answer
            r=self.answer(body,key,timeout)
            r["choices"][0]["message"]["content"]="   "
            return r
        self.provider.side_effect=broken
        rid=self.run_one(ids=self.ids[:2])
        self.action("step",run=rid)
        self.action("step",run=rid)
        with core.connect(self.file) as db:
            db.execute("UPDATE lab_call SET ms=CASE WHEN issue=? THEN 50 ELSE 400 END",(self.i,))
            self.assertEqual(db.execute("SELECT count(*) FROM lab_response").fetchone()[0],3)
            self.assertIn('"content":"   "',db.execute("SELECT raw_json FROM lab_response WHERE json_ok=0").fetchone()[0])
        s=self.action("step",run=rid)["stats"]
        self.assertEqual((s["responses"],s["json"],s["labels"],s["evidence"]),(3,2/3,2/3,2/3))
        self.assertEqual((s["p95_ms"],s["mean_ms"],s["mean_tokens"]),(400,250,45))
        self.assertAlmostEqual(s["mean_cost"],1.5*(5*.04+15*2+10*8)/1e6)

    def test_single_mood_warning_data(self):
        first=self.run_one()
        def changed(body,key,timeout):
            r=self.answer(body,key,timeout)
            msg=r["choices"][0]["message"]
            msg["content"]=a.encode(dict(json.loads(msg["content"]),mood="负向"))
            return r
        self.provider.side_effect=changed
        second=self.run_one(prompt="V2")
        x,y=self.action("compare",runs=[first,second])
        self.assertEqual(x["baseline"],{"中性":1})
        self.assertEqual(x["pair"]["dims"]["mood"]["agreement"],0)
        self.assertEqual(x["pair"]["all"],0)
        self.assertIn("first_reason",x["pair"]["cases"][0])
        self.assertEqual(y["mood"],{"负向":1})
        self.assertNotIn("accuracy",str(x))
        self.assertIsNone(y["manual"])

    def test_atomic_duplicate(self):
        self.start(prompt="V2",mode="live")
        with self.assertRaises(ValueError):
            self.plan()
        with core.connect(self.file) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM lab_run").fetchone()[0],1)

    def test_reserved_before_retry(self):
        rid=self.run_one(ids=self.ids[:2])
        with core.connect(self.file) as db:
            db.execute("UPDATE lab_call SET cost=4.999999")
        with self.assertRaises(ValueError):
            self.action("step",run=rid)
        self.provider.assert_called_once()

    def test_in_flight(self):
        rid=self.start(mode="live")
        with core.connect(self.file) as db:
            db.execute("INSERT INTO lab_call(run,issue,attempt,status,created) VALUES(?,?,1,'请求中',?)",
                       (rid,self.i,a.now()))
        with self.assertRaises(ValueError):
            self.action("step",run=rid)
        self.provider.assert_not_called()

    def test_secret_echo_rejected(self):
        def echo(body,key,timeout):
            return {**self.answer(body,key,timeout),"error":key}
        self.provider.side_effect=echo
        rid=self.run_one(retries=0)
        with core.connect(self.file) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM lab_response").fetchone()[0],0)
            self.assertNotIn(os.environ["DEEPSEEK_API_KEY"],str(lab.calls(db,rid)))

    def test_mixed_model_block(self):
        runs=[self.run_one(prompt=v) for v in ("V1","V2")]
        with core.connect(self.file) as db:
            db.execute("UPDATE lab_call SET actual_model='different' WHERE run=?",(runs[0],))
        with self.assertRaises(ValueError):
            self.action("compare",runs=runs)

    def test_account_error_pauses_before_next(self):
        rid=self.start(mode="live",ids=self.ids[:2])
        self.provider.side_effect=urllib.error.HTTPError("",402,"",{},None)
        with self.assertRaisesRegex(ValueError,"402"):
            self.action("step",run=rid)
        self.provider.side_effect=self.answer
        p=self.action("step",run=rid)
        self.assertEqual((p["ok"],len(p["pending"])),(1,1))
        self.assertIsNone(p["cost"])
        with self.assertRaises(ValueError):
            self.action("bulk_outputs",run=rid)

    def test_quote_positions(self):
        raw="甲乙丙丁戊己"
        docs={i:dict(original=raw,text=raw) for i in range(3)}
        refs={i:dict(quote="甲乙丙",start=0) for i in docs}
        preds={i:dict(quote=q) for i,q in enumerate(["甲乙丙","乙丙丁","丁戊"])}
        rates=ev.evidence_rates(refs,preds,docs)
        self.assertEqual((rates["verbatim"],rates["overlap"],rates["comparable"]),(1,2/3,3))

    def test_ambiguous_quote(self):
        raw="甲乙丙丁乙丙"
        rates=ev.evidence_rates({1:dict(quote="甲乙")},{1:dict(quote="乙丙")},
                                {1:dict(original=raw,text=raw)})
        self.assertIsNone(rates["overlap"])
        self.assertEqual(rates["comparable"],0)

    def test_launcher_never_runs_tasks(self):
        with patch("live_lab.app.server") as server,patch("getpass.getpass") as ask,patch("builtins.print"):
            live_lab.main()
            ask.assert_not_called()
            server.assert_called_once_with(8767)
        self.provider.assert_not_called()
