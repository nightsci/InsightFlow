"""第三阶段只用模拟 API 与临时库。不会读取正式库或发起网络请求。"""
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError

import core
import imports
import model
from collectors import audit, cleaner, filters, reports
from collectors.dataset_builder import build, key, legacy_rows, sample, refine
from collectors.github_collector import Client, collect, save, windows
from collectors.load import load_rows, verify

DIFY, RAG, FAST = filters.PRODUCTS
START, END = "2026-05-01", "2026-05-31"
STAMP = "2026-05-20T00:00:00Z"


def item(n=1, repo=DIFY, **changes):
    data = dict(number=n, html_url=f"https://github.com/{repo}/issues/{n}",
                title="Workflow display failure", body="The workflow editor stops showing the expected response after saving changes.",
                created_at=STAMP, updated_at=STAMP, state="open", labels=[{"name":"sample"}],
                comments=2, user={"login":"ignored", "type":"User"})
    return {**data, **changes}


def parsed(n=1, repo=DIFY, **changes):
    reason, row = filters.parse_issue(item(n, repo, **changes), repo, STAMP, START, END)
    if not row:
        raise AssertionError(reason)
    return refine(row)


def response():
    result=io.BytesIO(b'{"items":[],"total_count":0}')
    result.headers={}
    return result


class PublicTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.path=self.folder/"sample.db"

    def test_parse(self):
        r=parsed()
        self.assertEqual((r["comments"],r["state"],r["labels"]),(2,"open",["sample"]))
        self.assertNotIn("user",r)
        self.assertEqual(r["source_url"],item()["html_url"])
        self.assertEqual(r["raw_text"],item()["body"])

    def test_exclude(self):
        for fields in [dict(pull_request={}),dict(user={"type":"Bot"}),dict(title="Release 1.0"),
                       dict(labels=[{"name":"security"}]),dict(html_url="https://example.invalid/1")]:
            with self.subTest(fields=fields):
                self.assertIsNone(filters.parse_issue(item(**fields),DIFY,STAMP,START,END)[1])

    def test_date_empty(self):
        for fields in [dict(created_at="invalid"),dict(created_at="2026-02-30T03:00:00Z"),
                       dict(body=None),dict(body=" \n"),dict(body="<!--empty-->"),dict(state="unknown")]:
            self.assertIsNone(filters.parse_issue(item(**fields),DIFY,STAMP,START,END)[1])
        self.assertEqual(cleaner.utc("2026-05-20T08:00:00+08:00"),STAMP)

    def test_products(self):
        for repo,name in filters.PRODUCTS.items():
            r=parsed(42,repo)
            self.assertEqual((r["product"],r["repo"],r["external_id"]),(name,repo,"42"))

    def test_clean_languages(self):
        text="<!--填写-->\r\n### 预期行为\n正常上传文件后查看结果\n\n\n### 实际行为\n上传失败，报错 502\n- [x] 已检查"
        r=parsed(body=text)
        self.assertEqual(r["language"],"中文")
        self.assertEqual(parsed()["language"],"英文")
        self.assertEqual(r["feedback_text"],"### 预期行为\n正常上传文件后查看结果\n\n### 实际行为\n上传失败，报错 502")
        self.assertIn("<!--",r["raw_text"])

    def test_redaction(self):
        parts=["test@example.invalid","10.0.0.4:8000","13800000000","sk-"+"a"*18,
               "ghp_"+"x"*24,"secret=placeholder","姓名：示例名","https://host.invalid/path","@example"]
        for part in parts:
            self.assertNotIn(part,cleaner.redact(part))

    def test_long(self):
        body="Workflow editor failed to display results.\n"*540+"END"
        r=parsed(body=body)
        self.assertTrue(r["is_long"])
        self.assertEqual((r["raw_text"],r["feedback_text"]),(body,body))
        from collectors.dataset_builder import exclusion
        self.assertIn("待核实",exclusion(r))

    def test_page_and_resume(self):
        first={"items":[item(i) for i in range(1,101)],"total_count":101}
        last={"items":[item(101)],"total_count":101}
        client=Mock()
        client.get.side_effect=[first,RuntimeError("中断"),last]
        with self.assertRaises(RuntimeError):
            collect(DIFY,START,END,100,self.folder,2,client=client)
        paths=collect(DIFY,START,END,100,self.folder,2,client=client)
        self.assertEqual([c.args[1] for c in client.get.call_args_list],[1,2,2])
        self.assertEqual(len(paths),2)
        self.assertIn("is:issue",client.get.call_args.args[0])
        collect(DIFY,START,END,100,self.folder,2,client=client)
        self.assertEqual(client.get.call_count,3)

    def test_refresh(self):
        self.assertEqual(len(list(windows(START,"2026-06-01"))),2)
        client=Mock()
        client.get.side_effect=[dict(items=[item(state=s)],total_count=1) for s in ("open","closed")]
        for refresh in (False,True):
            path,=collect(DIFY,START,END,1,self.folder,refresh=refresh,client=client)
        self.assertEqual(json.loads(path.read_text("utf8"))["entries"][0]["row"]["state"],"closed")

    def test_retry(self):
        op=Mock(side_effect=[OSError(),response()])
        client=Client(self.folder,Mock(),op)
        self.assertEqual(client.get("test")["items"],[])
        self.assertEqual(op.call_count,2)
        with self.assertRaises(RuntimeError):
            Client(self.folder,Mock(),Mock(side_effect=TimeoutError())).get("test")

    def test_rate(self):
        for code in (403,429):
            exc=HTTPError("",code,"模拟限流",{"Retry-After":"20"},None)
            wait=Mock()
            Client(self.folder,wait,Mock(side_effect=[exc,response()])).get("test")
            self.assertGreaterEqual(wait.call_args.args[0],20)

    def test_dedup_and_old(self):
        n=int(legacy_rows()[0]["issue_id"])
        fake=Mock()
        fake.get.return_value=dict(items=[item(),item(),item(n,title="Changed title")],total_count=3)
        path,=collect(DIFY,START,END,3,self.folder,client=fake)
        save(self.folder/"采集范围.json",{DIFY:dict(goal=3,files=[str(path.relative_to(self.folder))])})
        self.assertEqual([r["external_id"] for r in build(self.folder)],["1"])
        counts=json.loads((self.folder/"采集统计.json").read_text("utf8"))["Dify"]
        self.assertEqual((counts["重复Issue"],counts["原有30条"]),(1,1))

    def test_reopen_and_products(self):
        rows=[parsed(1,repo) for repo in filters.PRODUCTS]
        groups={key(rows[0]):"开发试标"}
        with core.connect(self.path) as db:
            core.initialize(db)
            self.assertEqual(len(load_rows(db,rows,groups)),3)
        with core.connect(self.path) as db:
            core.initialize(db)
            self.assertFalse(load_rows(db,rows,groups))
            verify(db,rows,groups)
            self.assertEqual(db.execute("SELECT count(*) FROM import_batch").fetchone()[0],3)
            self.assertEqual(db.execute("SELECT count(*) FROM feedback").fetchone()[0],33)

    def test_old_guard(self):
        with core.connect(self.path) as db:
            core.initialize(db)
            before=list(db.execute("SELECT * FROM feedback"))
            self.assertEqual(len(before),30)
            with self.assertRaises(ValueError):
                load_rows(db,[parsed(int(legacy_rows()[0]["issue_id"]))],{})
            self.assertEqual(before,list(db.execute("SELECT * FROM feedback")))

    def test_filters_and_isolation(self):
        rows=[parsed(),parsed(2,RAG,state="closed")]
        with core.connect(self.path) as db:
            core.initialize(db)
            load_rows(db,rows,{key(rows[0]):"独立留出"})
            for params,count in [(dict(dataset=filters.VERSION),2),(dict(state="closed",product="RAGFlow"),1),
                                 (dict(language="英文",end="2026-05-01"),0),(dict(cohort="独立留出"),1),
                                 (dict(split="留出"),20),(dict(split="试标"),7),(dict(split="演示"),3)]:
                self.assertEqual(imports.manage(db,params)["total"],count)
            for t in ("review","prediction","decision"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {t}").fetchone()[0],0)
            with self.assertRaises(ValueError):
                model.pending(db,"业务","v1")

    def test_no_answer_leak(self):
        prompt=model.payload(dict(parsed(),issue_id=3,summary="文本"),"v1")
        self.assertEqual(json.loads(prompt["messages"][1]["content"]),{"issue_id":3,"summary":"文本"})

    def test_split(self):
        rows=[dict(parsed(i,RAG),title=f"Case {i}",feedback_text=(f"term{i} result{i} step{i} test{i} ")*6)
              for i in range(1,126)]
        a=sample(rows,self.folder)
        self.assertEqual(a,sample(rows[::-1],self.folder))
        self.assertEqual((len(a),list(a.values()).count("开发试标")),(100,20))

    def test_duplicate_quarantine(self):
        rows=[parsed(),parsed(2,RAG),parsed(3,FAST,body=item()["body"]+" More detail.")]
        self.assertEqual(sample(rows,self.folder),{})
        self.assertEqual(len(json.loads((self.folder/"候选隔离检查.json").read_text("utf8"))),3)

    def test_source_audit(self):
        self.assertTrue(all(audit.check(parsed(),item()).values()))
        self.assertFalse(audit.check(parsed(),item(body="changed"))["正文"])

    def test_csv_excel_roundtrip(self):
        r=dict(parsed(body="- "+item()["body"]),same_text=False)
        with core.connect(self.path) as db:
            core.initialize(db)
            load_rows(db,[r],{})
            reports.sheets(self.folder,[r],{key(r):(1,1)})
            for suffix in ("csv","xlsx"):
                p=self.folder/("清洗反馈."+suffix)
                result=imports.process(db,"preview",p.name,p.read_bytes(),{},"test")
                self.assertEqual(result["counts"]["skipped"],1)

    def test_changed_text(self):
        r=parsed()
        with core.connect(self.path) as db:
            core.initialize(db)
            load_rows(db,[r],{})
            with self.assertRaises(ValueError):
                load_rows(db,[parsed(2),dict(r,feedback_text="changed")],{})
            verify(db,[r],{})
            self.assertEqual(db.execute("SELECT count(*) FROM github_issue").fetchone()[0],1)

    def test_metadata_update(self):
        with core.connect(self.path) as db:
            core.initialize(db)
            r=parsed()
            load_rows(db,[r],{})
            new=dict(r,comments=8,state="closed",collected_at="2026-05-21T00:00:00Z")
            self.assertFalse(load_rows(db,[new],{}))
            self.assertFalse(load_rows(db,[r],{}))
            verify(db,[new],{})

    def test_empty_template_section(self):
        text="**复现步骤**\n\n**预期结果**\n模型正常回复"
        self.assertEqual(cleaner.clean(text),"### 预期结果\n模型正常回复")
