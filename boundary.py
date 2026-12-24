"""人工构造教学案例 v1。仅检验情绪及影响边界，禁止作为业务准确率。"""
import argparse
from contextlib import closing
import json
import sqlite3

import core
import lab
import preflight

# 预先固定正文、预期情绪、影响等级。标签只用于返回后逐条核对。
CASES=(
    ("批量同步失败了，逐条点一下就能完成。我很满意自动保留进度的设计。","正向","S2"),
    ("I love the new transcript viewer. Could it also show timestamps?","正向","信息不足或不适用"),
    ("新布局非常棒！图标有点错位，操作和数据都正常。","正向","S3"),
    ("All imports stopped. Neither rollback nor manual entry works. This is infuriating.","负向","S0"),
    ("报表能生成，但关键金额算错，无法用于结算，我非常失望。","负向","S1"),
    ("I hate the uneven button spacing. Everything works and nothing is hidden.","负向","S3"),
    ("请问如何恢复？发布节点每次都中断主流程，草稿仍能编辑。","中性","S1"),
    ("The scheduled backup failed. Clicking Back up now completed it in ten seconds.","中性","S2"),
    ("生产环境全部会话停止，备用通道和回退也不可用，所有接待任务完全中断。","中性","S0"),
    ("[worker:7] status=failed; trace=empty","无法判断","信息不足或不适用"),
    ("异常码 1024，重试次数 2，进程号 317。","无法判断","信息不足或不适用"),
    ("scheduler / stage 4 / exit 9","无法判断","信息不足或不适用"),
)


def inputs():
    return {-n:dict(id=-n,title="人工构造教学案例",text=text,original=text)
            for n,(text,_,_) in enumerate(CASES,1)}


def run(live=False,version="V3",confirmed=False):
    rows=inputs()
    config=preflight.defaults("dev",version,"live" if live else "mock",list(rows))
    config["budget"]=1
    # 专库只放负编号和独立实验表。没有业务记录、候选或参考表。
    path=core.ROOT/"local"/"v07"/"teaching-v1.sqlite3" if live else ":memory:"
    if live:
        path.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("CREATE TABLE IF NOT EXISTS feedback(issue_id INTEGER PRIMARY KEY CHECK(issue_id<0))")
        db.executemany("INSERT OR IGNORE INTO feedback VALUES(?)",[(i,) for i in rows])
        lab.initialize(db)
        plan=lab.prepare(db,config,teaching=rows)
        print("人工构造教学测试，禁止用于正式准确率。", {k:plan[k] for k in
              ("input_tokens","output_tokens","expected_cost","estimate","max_calls")})
        db.commit()
        if live and not confirmed and input("仅发送教学正文、通用标题与编号，预算 1 元。输入 YES 确认付费或续跑。")!="YES":
            return
        db.execute("BEGIN IMMEDIATE")
        old=db.execute("SELECT id FROM lab_run WHERE fingerprint=?",(plan["fingerprint"],)).fetchone()
        rid=old[0] if old else lab.insert(db,plan)["run"]
        db.commit()
        progress=lab.progress(db,lab.getrun(db,rid))
        while progress["pending"]:
            progress=lab.step(db,rid,teaching=rows)
        if live:
            for c in lab.calls(db,rid):
                if c["result"]:
                    v=json.loads(c["result"])
                    print(-c["issue"],"预期",*CASES[-c["issue"]-1][1:],"模型",v["mood"],v["severity"],v["reason"])
        print("协议通过",progress["ok"],"/",len(rows),"真实" if live else "本地模拟，不评价分类能力")
        return progress


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--version",choices=["V2","V3"],default="V2")
    parser.add_argument("--live",action="store_true")
    try:
        args=parser.parse_args()
        run(args.live,args.version)
    except ValueError as e:
        raise SystemExit(str(e))
