"""冻结、独立标注及使用确认后，离线评估完整留出组。无网络能力。"""
import argparse
import json
from pathlib import Path

import annotation as a
import core
import evaluation
import lab


def assess(db,records):
    plan=a.plan(db)
    if not plan["frozen_at"] or plan["used_at"]:
        raise ValueError("需先冻结规范，已使用的留出集不可重复评测。")
    roster=[r for r in a.roster(db) if r["team"]==a.TEST]
    active=[r for r in roster if r["status"]!="已隔离"]
    if len(roster)!=80 or not active or any(r["status"] not in a.DONE for r in active):
        raise ValueError("独立人工标注或复核尚未完成。")
    if not isinstance(records,list) or not all(isinstance(x,dict) and type(x.get("id")) is int for x in records):
        raise ValueError("需要模型输出对象列表。")
    if sorted(v["id"] for v in records)!=sorted(r["id"] for r in active):
        raise ValueError("必须覆盖全部有效工单，且不能重复。")
    ref,pred,docs={},{},{}
    for v in records:
        i=v["id"]
        docs[i]=a.detail(db,i)
        ref[i]=a.check(json.loads(a.current(db,i)[0]["payload"]),docs[i]["original"],True)
        pred[i]=lab.parse({"choices":[{"finish_reason":"stop","message":{"content":a.encode(v)}}]},docs[i])
    result=evaluation.measures(ref,pred,True,docs)
    a.transition(db,"used")
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("file",type=Path)
    parser.add_argument("--independent-and-consume",action="store_true",required=True,
                        help="确认人工答案独立完成，预测来自固定 V2，评估后标记留出已使用")
    args=parser.parse_args()
    with core.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        result=assess(db,json.loads(args.file.read_text("utf-8-sig")))
        dest=core.ROOT/"local"/"holdout-evaluation.json"
        with dest.open("x",encoding="utf8") as out:
            json.dump(result,out,ensure_ascii=False,indent=2)
    print("评估已保存，后续调优须另建独立留出集。")
