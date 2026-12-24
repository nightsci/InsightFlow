"""独立演练数据。只在临时库使用教学例句，不写真实反馈和参考答案。"""
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from openpyxl import load_workbook

import core
import imports
import annotation as a
from rubric import VERSION, RULES, markdown
from collectors.load import load_rows
from collectors.dataset_builder import key
from test_public import parsed, RAG, DIFY, FAST


def exercise(db):
    rows=[]
    groups={}
    for n in range(1,101):
        repo=(DIFY,RAG,FAST)[(n-1)%3]
        r=parsed(n,repo)
        r["title"]=f"【教学演练 {n}】批量处理异常，逐条处理正常"
        text=f"教学演练 {n}，不计入真实反馈。📄\n批量提交后进度停在原处，逐条提交仍能完成。"
        if n==4:
            text=("Teaching example only.\n"+"The editor stops responding when saving a workflow.\n"*240).strip()
            r.update(title="Teaching example | Workflow editor stops responding",language="英文")
        else:
            r["language"]="中文"
        r.update(feedback_text=text,raw_text="<!-- 教学占位 -->\n"+text,labels=["hidden-label"],comments=12345)
        rows.append(r)
        groups[key(r)]=a.DEV if n<=20 else a.TEST
    load_rows(db,rows,groups)


def example(db,i):
    raw=a.detail(db,i)["original"]
    s=raw.splitlines()[-1]
    start=raw.index(s)
    return dict(kind="功能缺陷",module="数据管理",mood="中性",severity="S2 部分功能受影响",
                summary="教学用批量提交受阻",expected="批量完成",workaround="有",multiple="否",uncertain="否",
                quote=s,start=start,end=start+len(s),notes="")


def post(db,i,action="submit",v=None,**extra):
    r=a.find(db,i)
    b=dict(id=i,rev=r["rev"],spec=VERSION,team=r["team"],values=example(db,i) if v is None else v,
           action=action,elapsed=3)
    return a.write(db,{**b,**extra})


class AnnotationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.base=Path(cls.temp.name)/"base.db"
        with core.connect(cls.base) as db:
            core.initialize(db)
            exercise(db)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.path=self.base.with_name(self._testMethodName+".db")
        self.path.write_bytes(self.base.read_bytes())
        self.db=self.enterContext(core.connect(self.path)) if hasattr(self,"enterContext") else self.connect_old()
        self.dev=[r["id"] for r in a.roster(self.db) if r["team"]==a.DEV]
        self.test=[r["id"] for r in a.roster(self.db) if r["team"]==a.TEST]
        self.i=self.dev[0]

    def connect_old(self):
        cm=core.connect(self.path)
        self.addCleanup(cm.__exit__,None,None,None)
        return cm.__enter__()

    def freeze(self):
        for i in self.dev:
            post(self.db,i)
        a.write(self.db,dict(action="freeze",spec=VERSION,confirm=True))

    def test_migration(self):
        db=self.db
        db.commit()
        before=[tuple(r) for r in db.execute("SELECT * FROM feedback")]
        for table in ["annotation_event","annotation_block","annotation_plan","annotation_spec"]:
            db.execute("DROP TABLE "+table)
        for _ in range(2):
            core.initialize(db)
        self.assertEqual(before,[tuple(r) for r in db.execute("SELECT * FROM feedback")])
        self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
        self.assertEqual(len(a.roster(db)),100)

    def test_specs(self):
        self.assertEqual([len(x) for x in RULES.values()],[6,12,4,5])
        self.assertEqual(markdown(),Path("docs/用户反馈分类与标注规范.md").read_text("utf8"))
        with self.assertRaises(ValueError):
            post(self.db,self.i,spec="旧")

    def test_no_legacy(self):
        old=self.db.execute("SELECT issue_id FROM feedback WHERE split='试标'").fetchone()[0]
        with self.assertRaises(ValueError):
            a.detail(self.db,old)
        post(self.db,self.i)
        for table in ("review","prediction","decision"):
            self.assertEqual(self.db.execute("SELECT count(*) FROM "+table).fetchone()[0],0)

    def test_blind(self):
        d=a.detail(self.db,self.i)
        self.assertNotIn("hidden-label",a.encode(d))
        self.assertTrue(set(d).isdisjoint({"labels","issue_state","source","comments","prediction","stage","external_id"}))
        self.assertFalse(a.overview(self.db)["groups"][a.TEST]["rows"])
        self.assertEqual(a.overview(self.db)["groups"][a.DEV]["done"],0)

    def test_lock_and_old_routes(self):
        db=self.db
        for op in (lambda:a.detail(db,self.test[0]),lambda:post(db,self.test[0],v={}),
                   lambda:core.review(db,dict(issue_id=self.test[0])),
                   lambda:a.export(db,a.TEST,"input"),lambda:a.export(db,a.TEST,"reference"),
                   lambda:a.write(db,dict(spec=VERSION,action="freeze",confirm=True))):
            with self.assertRaises(ValueError):
                op()
        self.assertNotIn(self.test[0],[r["issue_id"] for r in core.state(db)["rows"]])
        self.assertNotIn("教学演练 21，",core.csv_output(db).decode("utf-8-sig"))
        result=imports.manage(db,dict(cohort=a.TEST))
        self.assertTrue(all(x["protected"] and "summary" not in x for x in result["rows"]))
        self.assertEqual(imports.manage(db,dict(q="教学演练 21，"))["total"],0)

    def test_required(self):
        for field in a.FIELDS.keys()-{"notes"}:
            v=example(self.db,self.i)
            del v[field]
            with self.assertRaises(ValueError,msg=field):
                post(self.db,self.i,v=v)

    def test_invalid_categories(self):
        for field in a.DIMS.keys()|a.FLAGS.keys()|{"unexpected"}:
            with self.assertRaises(ValueError):
                post(self.db,self.i,"draft",{field:"错误"})

    def test_exact_quote(self):
        v=example(self.db,self.i)
        for diff in [dict(start=-1),dict(quote="改写"),dict(end=0),dict(start=True),dict(quote="")]:
            with self.assertRaises(ValueError):
                post(self.db,self.i,v={**v,**diff})
        post(self.db,self.i,v=v)
        self.assertEqual(a.detail(self.db,self.i)["history"][0]["payload"],v)

    def test_draft_restart(self):
        post(self.db,self.i,"draft",dict(summary="草稿"))
        self.db.commit()
        with core.connect(self.path) as db:
            core.initialize(db)
            self.assertEqual(a.detail(db,self.i)["history"][0]["payload"]["summary"],"草稿")
            self.assertEqual(json.loads(a.export(db,a.DEV,"input")[0]),[])

    def test_revision(self):
        post(self.db,self.i)
        v=example(self.db,self.i)
        post(self.db,self.i,v=dict(v,notes="修改"))
        d=a.detail(self.db,self.i)
        self.assertEqual([h["rev"] for h in d["history"]],[2,1])
        self.assertEqual(d["seconds"],6)
        self.assertEqual(d["history"][-1]["payload"]["notes"],"")

    def test_idempotency(self):
        post(self.db,self.i)
        for kwargs in (dict(rev=0),{},dict(team=a.TEST)):
            with self.assertRaises(ValueError):
                post(self.db,self.i,**kwargs)
        self.assertEqual(len(a.current(self.db,self.i)),1)

    def test_review(self):
        post(self.db,self.i,"skip",{})
        with self.assertRaises(ValueError):
            post(self.db,self.i,"review",{})
        post(self.db,self.i,"review",dict(notes="有争议"))
        post(self.db,self.i,"draft",dict(notes="需复核"))
        self.assertEqual(a.find(self.db,self.i)["status"],"待复核")
        self.assertIn("需复核",a.export(self.db,a.DEV,"pending")[0].decode("utf8"))
        with self.assertRaises(ValueError):
            post(self.db,self.i)
        post(self.db,self.i,"confirm")
        self.assertEqual(a.find(self.db,self.i)["status"],"已确认")

    def test_warnings(self):
        v=example(self.db,self.i)
        for change in [dict(multiple="是"),dict(uncertain="是"),dict(severity=RULES["severity"][0][0])]:
            with self.assertRaises(ValueError):
                post(self.db,self.i,v=dict(v,**change))
        post(self.db,self.i,v=dict(v,severity=RULES["severity"][0][0]),ack=True)

    def test_freeze_and_retire(self):
        self.freeze()
        self.assertEqual(len(a.overview(self.db)["groups"][a.TEST]["rows"]),80)
        with self.assertRaises(ValueError):
            post(self.db,self.i,"draft",{})
        for i in self.test:
            post(self.db,i)
        a.write(self.db,dict(action="used",spec=VERSION,confirm=True))
        with self.assertRaises(ValueError):
            post(self.db,self.test[0],"draft",{})
        self.assertTrue(a.plan(self.db)["used_at"])

    def test_block(self):
        post(self.db,self.i)
        post(self.db,self.i,"block",{},reason="演练关联",paired=self.test[0])
        self.assertEqual(len(json.loads(a.export(self.db,a.DEV,"input")[0])),0)
        self.assertEqual([a.find(self.db,i)["status"] for i in [self.i,self.test[0]]],["已隔离"]*2)
        self.assertEqual(len(a.current(self.db,self.i)),1)

    def test_long_empty(self):
        self.assertGreater(len(a.detail(self.db,self.dev[1])["text"]),10000)
        post(self.db,self.dev[1])
        self.db.execute("UPDATE feedback SET summary='' WHERE issue_id=?",(self.i,))
        with self.assertRaises(ValueError):
            post(self.db,self.i)
        post(self.db,self.i,"review",dict(notes="空白"))

    def test_distribution(self):
        for i in self.dev[:5]:
            post(self.db,i)
        self.assertTrue(a.overview(self.db)["groups"][a.DEV]["warnings"])
        self.assertIn("5/5",a.export(self.db,a.DEV,"quality")[0].decode())

    def test_export_roundtrip(self):
        db=self.db
        v=dict(example(db,self.i),notes="=1+1")
        post(db,self.i,v=v)
        def file(k):return a.export(db,a.DEV,k)[0]
        ref=json.loads(file("reference"))["records"][0]
        self.assertEqual(a.check({k:ref[k] for k in a.FIELDS},ref["original"],True),v)
        self.assertEqual(set(json.loads(file("input"))[0]),{"id","title","text"})
        wb=load_workbook(io.BytesIO(file("xlsx")))
        sheet=list(wb.active.values)
        self.assertEqual(sheet[1][-1],"=1+1")
        self.assertEqual(wb.active.cell(2,len(sheet[0])).data_type,"s")
        wb.close()
        exported=list(csv.reader(io.StringIO(file("csv").decode("utf-8-sig"))))
        self.assertEqual(exported[1][-1],"'=1+1")
        self.assertEqual(exported[1][0],str(sheet[1][0]))
        self.assertEqual(exported[1][exported[0].index("原文证据")],v["quote"])

    def test_group_exports(self):
        self.freeze()
        post(self.db,self.test[0])
        dev=json.loads(a.export(self.db,a.DEV,"input")[0])
        test=json.loads(a.export(self.db,a.TEST,"input")[0])
        self.assertEqual([r["id"] for r in test],self.test[:1])
        self.assertEqual(len(dev),20)
        self.assertNotIn(self.test[0],[r["id"] for r in dev])

    def test_spec_activation(self):
        from unittest.mock import patch
        post(self.db,self.i)
        with patch.object(a,"VERSION","1.1.0"),patch.object(a,"SPEC",dict(a.SPEC,version="1.1.0")):
            a.activate(self.db)
            self.assertFalse(a.current(self.db,self.i))
            self.assertEqual(a.plan(self.db)["spec"],"1.1.0")
        self.assertEqual(len(a.current(self.db,self.i)),1)
        with self.assertRaises(ValueError):
            post(self.db,self.i,"draft",{})

    def test_frozen_spec_immutable(self):
        self.freeze()
        with self.assertRaises(ValueError):
            a.activate(self.db)

    def test_http_protection(self):
        import threading
        import urllib.request
        import urllib.error
        from urllib.parse import urlencode
        import app
        with app.server(dbfile=self.path) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                base="http://"+server.hoststring
                def query(path,body=None,token=""):
                    req=urllib.request.Request(base+path,data=a.encode(body).encode() if body else None,
                        headers={"Content-Type":"application/json","X-Local-Token":token})
                    try:
                        with urllib.request.urlopen(req,timeout=4) as r:
                            return r.status,r.read()
                    except urllib.error.HTTPError as e:
                        return e.code,e.read()
                self.assertEqual(query("/annotation/item?id="+str(self.test[0]))[0],400)
                self.assertEqual(query("/annotation/export?"+urlencode({"team":a.TEST,"kind":"csv"}))[0],400)
                b=dict(action="submit",spec=VERSION,team=a.TEST,id=self.test[0],rev=0,values={})
                self.assertEqual(query("/annotation/save",b)[0],403)
                self.assertEqual(query("/annotation/save",b,server.token)[0],400)
                self.assertEqual(query("/annotation/save",dict(b,team=a.DEV),server.token)[0],400)
                for route in ["/state","/export.csv","/manage?"+urlencode({"cohort":a.TEST})]:
                    code,raw=query(route)
                    self.assertEqual(code,200)
                    self.assertNotIn("教学演练 21，",raw.decode())
                self.assertEqual(query("/annotation/item?id="+str(self.i))[0],200)
            finally:
                server.shutdown()
                thread.join()
