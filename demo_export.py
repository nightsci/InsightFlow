"""只写演示所需的汇总与审核摘录，禁止复制原始数据库或响应。"""
from pathlib import Path
import json
import sqlite3
from contextlib import closing

import analytics
import core
import lab
import evaluation

# 公开工单白名单。标题为人工归纳，引文必须通过正文校验。
SAMPLE={
 ("Dify",39423):("空闲后协作连接反复重建","The listener times out every ~5s of silence and reconnects forever"),
 ("Dify",39812):("重连窗口内协作事件丢失","events sent during the reconnection window get dropped"),
 ("Dify",38148):("在模型调用前增加提示压缩","Add an optional prompt compression step before LLM calls"),
 ("Dify",41307):("技能压缩包上传失败",'The Skill function module is unable to upload the "skill.zip" package.'),
 ("RAGFlow",12783):("SDK 检索仅返回子块","I only get child trunks (instead of parent chunks)"),
 ("RAGFlow",13665):("父子切块后关键词召回不足","keyword retrieval appears to be lost during retrieval testing"),
 ("RAGFlow",15409):("已召回片段但未显示回答","No answer in the chat window"),
 ("RAGFlow",23520):("MCP 工具列表只读取第一页","RAGFlow only sees the first page when an MCP server paginates"),
 ("FastGPT",6996):("大写 PDF 后缀导致解析失败","上传 123.PDF格式，流程无法解析文件内容，改成123.pdf就可以了。"),
 ("FastGPT",6253):("更新存储配置后无法启动","更新之后 FastGPT 页面直接无法打开"),
 ("FastGPT",6750):("升级后知识库文件上传失败","升级到4.14.8后，在知识库上传文件时，失败。"),
 ("FastGPT",6309):("工具调用中丢失文件链接","通过MCP传文件链接参数，最终应用收到的链接是空的"),
}


def build(db):
    meta,rows,needs=analytics.scope(db,{})
    by_id={i:d for d in needs for i in d["ids"]}
    excluded={r[0] for r in db.execute("SELECT issue_id FROM sample_candidate")}
    items=[]
    for i,r in rows.items():
        name=(r["product"],r["number"])
        if name not in SAMPLE:
            continue
        title,quote=SAMPLE[name]
        if i in excluded or quote not in r["raw"] or quote not in r["body"] or not r["url"].startswith("https://github.com/"):
            raise ValueError("白名单核验失败 "+str(name))
        d=by_id[i]
        items.append(dict(product=name[0],number=name[1],day=r["day"],title=title,quote=quote,url=r["url"],
                          module=r["module"],kind=r["kind"],mood=r["mood"],severity=r["severity"],
                          freq=d["freq"],score=d["points"],coverage=d["completeness"],impact=d["impact"],
                          origin=d["impact_source"],low=d["lower"],high=d["upper"]))
    if len(items)!=len(SAMPLE):
        raise ValueError("展示样本变更")
    experiments=[]
    for rid, in db.execute("SELECT id FROM lab_run WHERE mode='live' ORDER BY id"):
        run=lab.getrun(db,rid)
        if run["config"]["scope"]!="dev":
            continue
        p=lab.progress(db,run)
        experiments.append(dict(version=p["prompt"],planned=p["n"],ok=p["ok"],tokens=p["tokens"],
                                **evaluation.usage_summary(db,run)))
    return dict(items=items,experiments=experiments,eligible=len(rows),needs=len(needs),
                classified=sum(bool(r["values"]) for r in rows.values()),public=meta["public"])


if __name__=="__main__":
    with closing(sqlite3.connect(core.DATABASE.as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        db.execute("BEGIN")
        snapshot=build(db)
        Path("demo/data.js").write_text("const snapshot="+json.dumps(snapshot,ensure_ascii=False)+";\n",encoding="utf8")
        print(len(snapshot["items"]),"条公开展示样本")
