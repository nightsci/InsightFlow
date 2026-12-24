"""离线自测。使用临时数据库和模拟模型响应。"""
import csv
import io
import json
import tempfile
import unittest
import threading
import http.client
from pathlib import Path
from unittest.mock import patch
import app
import core
import model


class Flow(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name)/"local.sqlite3"
        self.cx=core.connect(self.path)
        self.db=self.cx.__enter__()
        self.addCleanup(self.cx.__exit__,None,None,None)
        core.initialize(self.db)
        self.db.commit()
        self.items=[r for r in core.rows(self.db) if r["split"]=="试标"]

    def entry(self,i=0):
        return dict(issue_id=self.items[i]["issue_id"],stage="导入与解析",impact="任务受阻",reason="测试用临时依据")

    def test_initial_split(self):
        a=core.state(self.db)
        self.assertEqual([sum(i['split']==s for i in a["rows"]) for s in ["演示","试标","留出"]],[3,7,20])
        self.assertTrue(all(i['stage'] is None for i in a['rows']))
        self.assertEqual(len(a['examples']),3)
        self.assertEqual(a["counts"]["全部"],[])

    def test_save_and_restart(self):
        core.review(self.db,self.entry())
        self.db.commit()
        with core.connect(self.path) as other:
            core.initialize(other)
            self.assertEqual(core.rows(other)[3]["reason"],"测试用临时依据")
            self.assertEqual(len(core.rows(other)),30)

    def test_replace_label(self):
        core.review(self.db,self.entry())
        core.review(self.db,dict(self.entry(),stage="界面与交互",impact="待核实"))
        s=core.state(self.db)
        self.assertEqual(s["counts"]["试标"],[dict(stage='界面与交互',reports=1,blocked=0,unsure=1)])
        self.assertFalse(s['counts']['留出'])

    def test_reject_invalid(self):
        for v in [dict(issue_id=48132),dict(issue_id=0),dict(stage="新标签"),dict(reason=" "),dict(impact="")]:
            with self.assertRaises(ValueError):
                core.review(self.db,dict(self.entry(),**v))

    def test_export_reimport(self):
        core.review(self.db,dict(self.entry(),reason='换行\n与"标点",测试'))
        raw=core.csv_output(self.db).decode('utf-8-sig')
        self.assertEqual(len(list(csv.DictReader(io.StringIO(raw)))),30)
        with core.connect(self.path.with_name('new.db')) as other:
            core.initialize(other)
            self.assertEqual(core.import_old(other,raw),1)
            core.review(other,dict(self.entry(),reason="保留这条"))
            self.assertEqual(core.import_old(other,raw),0)
            self.assertEqual(core.rows(other)[3]['reason'],"保留这条")

    def test_invalid_issue_number(self):
        for value in (2**63, self.items[0]["issue_id"] + 0.5, True, None):
            for save in (core.review, core.save_choice):
                with self.subTest(value=value, save=save.__name__), self.assertRaisesRegex(ValueError, "工单编号"):
                    save(self.db, dict(self.entry(), issue_id=value))

    def test_invalid_csv(self):
        header = "issue_id,summary,split,stage,impact,reason\n"
        for raw in ("", "abc,def\n", header, header + '1,"未闭合', header + "1,缺列",
                    header.strip() + ",reason\n1,2,3,4,5,6,7"):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "CSV"):
                core.import_old(self.db, raw)
        self.assertEqual(core.import_old(self.db, core.csv_output(self.db).decode("utf-8")), 0)

    def test_no_answer_leak(self):
        r=self.items[0]
        for v in ('v1','v2'):
            packet=model.payload(dict(r,stage="秘密标签",reason="秘密依据"),v)
            user=json.loads(packet["messages"][1]["content"])
            self.assertEqual(set(user),{'issue_id','summary'})
            self.assertNotIn('秘密',json.dumps(packet,ensure_ascii=False))
        self.assertNotEqual(model.fingerprint("v1"),model.fingerprint("v2"))

    def test_v2_definitions(self):
        prompt = model.prompt("v2")
        for definitions in (core.STAGES, core.IMPACTS):
            for label, meaning in definitions.items():
                self.assertIn(label + "指" + meaning, prompt)

    def test_blind_first(self):
        for i in range(6):
            core.review(self.db,self.entry(i))
        self.assertEqual(core.state(self.db)["results"]["试标"],{})
        with self.assertRaises(ValueError):
            model.pending(self.db,"试标","v1")
        core.review(self.db,self.entry(6))
        self.assertEqual(core.state(self.db)["results"]["试标"]["关键词规则"]["n"],7)
        self.assertEqual(core.state(self.db)["results"]["留出"],{})

    def test_validate_evidence(self):
        row=self.items[0]
        source=dict(self.entry(),evidence="文档提取中断")
        self.assertEqual(model.validate(source,row)[2],"文档提取中断")
        for bad in [dict(evidence="虚构内容"),dict(stage="待核实"),dict(issue_id=1),dict(evidence="")]:
            with self.assertRaises(ValueError):
                model.validate(dict(source,**bad),row)

    def test_macro(self):
        truth=[dict(issue_id=i,stage=v) for i,v in enumerate("AAB")]
        pred={i:dict(stage=v) for i,v in enumerate("ABB")}
        self.assertAlmostEqual(core.score(truth,pred)["macro"],2/3)
        self.assertIsNone(core.score(truth,{0:pred[0]})["accuracy"])

    def test_mock_prediction(self):
        for i in range(7):
            core.review(self.db,self.entry(i))
        obj=dict(self.entry(),evidence="文档提取中断")
        res={"choices":[{"finish_reason":"stop","message":{"content":json.dumps(obj)}}],"usage":{"total_tokens":123}}
        with patch("urllib.request.urlopen",return_value=io.BytesIO(json.dumps(res).encode())):
            model.run(self.db,self.items[:1],"v1","test-placeholder")
        self.assertEqual(len(model.pending(self.db,"试标","v1")),6)
        stats=core.state(self.db)
        self.assertIsNone(stats["results"]["试标"]["v1"]["accuracy"])
        self.assertEqual(stats["results"]["试标"]["v1"]["correct"],1)
        self.assertEqual(stats["counts"]["全部"][0]["reports"],7)

    def test_decision(self):
        p=dict(self.entry(),why="测试",plan="验证",check_result="验收")
        with self.assertRaises(ValueError):
            core.save_choice(self.db,p)
        core.review(self.db,p)
        core.save_choice(self.db,p)
        self.assertEqual(core.state(self.db)['choice']['plan'],'验证')

    def test_web(self):
        with app.server(dbfile=self.path) as srv:
            th=threading.Thread(target=srv.serve_forever,daemon=True)
            th.start()
            try:
                con=http.client.HTTPConnection(*srv.server_address,timeout=4)
                con.request("GET","/")
                self.assertIn(srv.token,con.getresponse().read().decode())
                for token,status in [("bad",403),(srv.token,200)]:
                    con.request("POST","/review",json.dumps(self.entry()),{"X-Local-Token":token,"Content-Type":"application/json"})
                    resp=con.getresponse()
                    self.assertEqual(resp.status,status)
                    resp.read()
                con.request('GET','/export.csv')
                self.assertIn("测试用临时依据",con.getresponse().read().decode("utf-8-sig"))
                con.close()
            finally:
                srv.shutdown()
                th.join()


if __name__=="__main__":
    unittest.main()
