"""v0.5 离线契约测试。仅使用临时构造的教学样本。"""
import csv
import io
from pathlib import Path
import tempfile
import unittest

import annotation as a
import clustering as cl
from collectors.dataset_builder import key
from collectors.load import load_rows
import core
import demand as d
import priority as pr
from test_public import parsed, RAG, DIFY


class ClusterTest(unittest.TestCase):
    def test_language(self):
        self.assertIn("知识",set(cl.terms("知识库上传")))
        self.assertIn("upload",set(cl.terms("上传")))
        self.assertIn("upload",set(cl.terms("Upload Document")))
        self.assertNotIn("README",cl.clean("- [ x] 我已查看 README\n上传失败"))

    def test_linkage(self):
        distances={(1,2):.8,(2,3):.7,(1,3):.1}
        self.assertEqual(cl.group([1,2,3,4],distances,.7),[(1,2),(3,),(4,)])
        self.assertEqual(cl.group([1,2,3],distances,.1),[(1,2,3)])
        for threshold in [0,True,None,1.1,float("nan")]:
            with self.assertRaises(ValueError):
                cl.group([1,2,3],distances,threshold)

    def test_encoder_boundary(self):
        rows={i:{"product":p} for i,p in enumerate(["A","A","B","A"])}
        scores=cl.similarities(rows,lambda data:{0:{0:1},1:{0:6,1:8},2:{0:1},3:{}})
        self.assertEqual(scores,{(0,1):.6})

    def test_zero_tokens(self):
        rows={1:dict(product="A",title="",body=""),2:dict(product="A",title="",body="")}
        self.assertEqual(cl.similarities(rows),{})

    def test_formula(self):
        values=pr.signals(12,"S1",1,False,"2026-01-01","2026-06-30","中")
        self.assertEqual(list(values.values()),[1,.8,.5,.5,.6])
        self.assertEqual(pr.score(values,pr.WEIGHTS),72.5)
        self.assertLess(pr.signals(1,"S1",1,False,"2026-01-01","2026-06-30","大")["ease"],values["ease"])

    def test_unknown(self):
        s=pr.signals(10,"未知",1,True,"2026-01-01","2026-01-01","未知")
        self.assertEqual(pr.score(s,pr.WEIGHTS),100)
        self.assertIsNone(pr.score(s,dict(dict.fromkeys(pr.WEIGHTS,0),impact=1)))
        zero=dict.fromkeys(pr.WEIGHTS,0)
        for w in [zero,{},dict(zero,frequency=-5),dict(zero,impact=True),dict(zero,ease=101)]:
            with self.assertRaises(ValueError):
                pr.weights(w)

    def test_sensitivity(self):
        v=pr.signals(1,"S2",1,False,"2026-01-01","2026-01-01","未知")
        rows=[dict(id=1,signals=v),dict(id=2,signals=dict(v,frequency=v["frequency"]+.36,impact=.2))]
        self.assertEqual(pr.sensitivity(rows,pr.WEIGHTS,1)["impact"],[2,1])
        self.assertEqual(pr.rank(rows,dict(pr.WEIGHTS,impact=0))[0]["id"],2)

    def test_scenarios_unknown(self):
        s=pr.signals(10,"未知",1,True,"2026-01-01","2026-01-01","未知")
        r=pr.rank([dict(id=1,signals=s)],pr.WEIGHTS)[0]
        self.assertEqual((r["points"],r["coverage"],r["lower"],r["upper"]),(100,60,68,100))
        self.assertEqual(r["missing"],["impact","ease"])
        self.assertIsNone(s["impact"])
        self.assertIsNone(s["ease"])

    def test_scenarios_known(self):
        s=pr.signals(2,"S2",1,False,"2026-01-01","2026-01-01","大")
        r=pr.rank([dict(id=1,signals=s)],pr.WEIGHTS)[0]
        self.assertEqual((r["coverage"],r["missing"]),(100,[]))
        self.assertEqual(r["points"],r["upper"])
        self.assertEqual(r["lower"],r["upper"])

    def test_scenarios_zero_effective(self):
        s=pr.signals(1,"未知",1,False,"2026-01-01","2026-01-01","未知")
        w=dict(dict.fromkeys(pr.WEIGHTS,0),ease=30)
        r=pr.rank([dict(id=1,signals=s)],w)[0]
        self.assertEqual((r["points"],r["rank"],r["coverage"]),(None,None,0))
        self.assertEqual((r["lower"],r["upper"],r["missing"]),(20,100,["ease"]))

    def test_scenarios_custom_weights(self):
        s=pr.signals(2,"S1",1,False,"2026-01-01","2026-01-01","未知")
        w=dict(dict.fromkeys(pr.WEIGHTS,0),impact=6,ease=4)
        r=pr.rank([dict(id=1,signals=s)],w)[0]
        self.assertEqual((r["points"],r["coverage"],r["lower"],r["upper"]),(80,60,56,88))

    def test_language_check(self):
        rows={1:dict(product="A",number=1,language="中文",title="Upload",body="[长标识已隐去] "*5+"Cannot upload documents to the knowledge base."),
              2:dict(product="A",number=2,language="中文",title="上传",body="上传文件到知识库遇到问题")}
        g=dict(ids=[1,2],similarity=.35)
        result=d.preview_groups([g],[g],rows)
        self.assertEqual(result["mixed"],1)
        self.assertEqual(result["differences"][0]["language"],"英文")
        self.assertEqual(rows[1]["language"],"中文")
        rows[2]["body"]="[号码已隐去]"
        self.assertEqual(d.preview_groups([g],[g],rows)["mixed"],0)


class PoolTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.base=Path(cls.tmp.name)/"seed.db"
        with core.connect(cls.base) as db:
            core.initialize(db)
            rows=[]
            for i in range(1,8):
                r=parsed(i,DIFY if i<=6 else RAG)
                r.update(title="上传知识库文件失败",feedback_text="上传知识库文档无法完成任务",raw_text="上传知识库文档无法完成任务")
                if i in (3,4,5,6):
                    text={3:"工作流分支提前结束，条件不再生效",4:"仅留出保密原文，不能参与计算",5:"仅隔离保密原文，不能显示在页面",6:"列表显示位置不正确，滚动后按钮消失"}[i]
                    r.update(title=text,feedback_text=text,raw_text=text)
                rows.append(r)
            load_rows(db,rows,{key(rows[0]):a.DEV,key(rows[3]):a.TEST,key(rows[4]):a.DEV})
            cls.m={r[0]:r[1] for r in db.execute("SELECT number,issue_id FROM github_issue")}
            db.execute("INSERT INTO annotation_block VALUES(?,?,?,?,?,?)",(cls.m[5],a.DATA,None,"教学隔离",a.ACTOR,a.now()))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.path=self.base.with_name(self._testMethodName+".db")
        self.path.write_bytes(self.base.read_bytes())
        self.rev=0
        self.i=self.m[1]
        self.call("build",threshold=.5)

    def call(self,op,**kw):
        with core.connect(self.path) as db:
            result=d.dispatch(db,dict({"rev":self.rev,"op":op,"reason":"教学验证"},**kw))
            if op in ["build","restore","merge","edit","split","weights"]:
                self.rev=result["rev"]
            return result

    def values(self):
        item=d.find(self.call("home")["items"],self.i)
        return {k:item[k] for k in (*d.TEXT,"status","effort","checked","impact","quotes","module")}

    def test_allowlist(self):
        with core.connect(self.path) as db:
            sql=[]
            db.set_trace_callback(sql.append)
            data=cl.corpus(db)
            self.assertEqual(set(data),{self.m[i] for i in [1,2,3,6,7]})
            self.assertNotIn("保密原文",str(data))
            for k in (4,5):
                self.assertFalse(any("f.summary" in s and "f.issue_id="+str(self.m[k]) in s for s in sql))
                for op in ("detail","report"):
                    with self.assertRaises(ValueError):
                        self.call(op,id=self.m[k])
                with self.assertRaises(ValueError):
                    self.call("csv",ids=[self.m[k]])

    def test_migration(self):
        with core.connect(self.path) as db:
            for _ in range(2):
                core.initialize(db)
            self.assertEqual(d.latest(db),1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM feedback").fetchone()[0],37)
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())

    def test_dedupe(self):
        h=self.call("home")
        self.assertEqual(len(h["items"]),4)
        item=d.find(h["items"],self.i)
        self.assertEqual((item["freq"],item["count"],item["valid"]),(1,2,2))
        self.assertEqual(item["similarity"],1)
        self.assertTrue(all(x["status"]=="待分析" for x in h["items"]))

    def test_preview(self):
        p=self.call("preview",threshold=.35)
        self.assertEqual((p["groups"],p["singles"]),(4,3))
        self.assertEqual(self.call("home")["head"],1)

    def test_preview_splits(self):
        self.call("merge",ids=[self.i,self.m[3]])
        p=self.call("preview",threshold=.95)
        self.assertEqual(p["changed"],1)
        self.assertEqual(len(p["preview"]),2)
        self.assertTrue(all(g["changed"] for g in p["preview"]))
        self.assertNotIn("保密原文",str(p))
        self.assertNotIn("body",str(p))
        self.assertEqual(self.call("home")["head"],2)

    def test_export_scenarios(self):
        w=dict(pr.WEIGHTS,impact=0,ease=0)
        csvdata=self.call("csv",weights=w,ids=[self.i]).decode("utf-8-sig")
        row=next(csv.DictReader(io.StringIO(csvdata)))
        self.assertEqual(float(row["已用权重占比%"]),100)
        self.assertEqual(row["待补评分项"],"")
        self.assertEqual(row["补齐情景最低分"],row["得分"])
        self.assertEqual(row["补齐情景最高分"],row["得分"])

    def test_version(self):
        self.call("edit",id=self.i,values=dict(self.values(),name="新需求",status="计划解决",effort="中"))
        self.assertEqual(self.values()["name"],"新需求")
        self.assertEqual(self.call("home",rev=1)["items"][0]["status"],"待分析")
        self.call("build",threshold=.65)
        self.assertEqual(self.values()["status"],"计划解决")
        self.call("restore",target=1)
        self.assertEqual(self.values()["status"],"待分析")
        self.assertEqual(self.rev,4)
        self.assertEqual(len(self.call("home")["history"]),4)

    def test_split_merge(self):
        self.call("edit",id=self.i,values=dict(self.values(),status="已完成",effort="大"))
        self.call("split",id=self.i,ids=[self.m[2]])
        self.assertEqual(len(self.call("home")["items"]),5)
        self.assertEqual(self.values()["status"],"待分析")
        self.call("merge",ids=[self.i,self.m[2]])
        self.assertEqual(self.values()["effort"],"未知")
        self.assertEqual(self.call("detail",id=self.i)["history"][0]["action"],"人工合并")

    def test_invalid_ops(self):
        for ids in [[self.i],[self.i,self.i],[self.i,self.m[7]],[self.i,self.m[4]]]:
            with self.assertRaises(ValueError):
                self.call("merge",ids=ids)
        for ids in [[],[self.m[3]],[self.i,self.m[2]]]:
            with self.assertRaises(ValueError):
                self.call("split",id=self.i,ids=ids)
        with self.assertRaises(ValueError):
            self.call("edit",id=self.i,values=self.values(),reason="")
        self.assertEqual(self.rev,1)

    def test_validation(self):
        for changes in [dict(quotes=["拼凑证据"]*2),dict(status="自动处理"),dict(impact="S9"),dict(effort="真实工时"),
                        dict(quotes=["",""],checked=True),dict(module="未知分类"),dict(checked="yes")]:
            with self.assertRaises(ValueError):
                self.call("edit",id=self.i,values=dict(self.values(),**changes))
        self.call("edit",id=self.i,values=dict(self.values(),checked=True,impact="S1"))
        self.assertEqual(d.find(self.call("home")["items"],self.i)["signals"]["evidence"],1)

    def test_csv(self):
        self.call("edit",id=self.i,values=dict(self.values(),name="=SUM(1,2)"))
        data=self.call("csv",ids=[self.i])
        rows=list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["名称"],"'=SUM(1,2)")
        self.assertEqual(rows[0]["去重频次"],"1")
        self.assertNotIn("保密原文",str(rows))

    def test_report(self):
        text=self.call("report",id=self.i)["text"]
        self.assertEqual(text.count("\n## "),9)
        self.assertIn("https://github.com/langgenius/dify/issues/1",text)
        self.assertIn("待验证",text)
        self.assertNotIn("保密原文",text)

    def test_change_weights(self):
        w=dict(pr.WEIGHTS,impact=80)
        self.call("weights",weights=w)
        self.assertEqual(self.call("home")["weights"],w)
        with self.assertRaises(ValueError):
            self.call("weights",weights=w,rev=1)

    def test_isolation_invalidates_snapshot(self):
        with core.connect(self.path) as db:
            db.execute("INSERT INTO annotation_block VALUES(?,?,?,?,?,?)",(self.i,a.DATA,None,"隔离",a.ACTOR,a.now()))
        self.assertFalse(self.call("home")["items"])
        for op in ["detail","csv","report","restore"]:
            with self.assertRaises(ValueError):
                self.call(op,id=self.i,ids=[self.i],target=1)
        self.call("build",threshold=.3)
        self.assertEqual(self.call("home")["total"],4)
        with self.assertRaises(ValueError):
            self.call("restore",target=1)
