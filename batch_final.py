"""本机已授权的分批任务。只访问回环实验服务，不接触模型密钥。"""
import argparse
import json
import re
import sqlite3
import urllib.request
from contextlib import closing
from decimal import Decimal

import annotation as a
import core
import lab
import preflight as pf

CAP=Decimal("3.60")
BASE="http://127.0.0.1:8767"


def prepare(db):
    groups=pf.groups(db)
    unique={}
    copies={}
    for i in groups["bulk"]:
        row=pf.sample(db,i,groups["bulk"])
        k=(db.execute("SELECT product FROM feedback WHERE issue_id=?",(i,)).fetchone()[0],row["title"],row["text"],row["original"])
        if k in unique:
            copies[i]=unique[k]
        else:
            unique[k]=i
    ids=list(unique.values())
    return ids,copies


def config(ids):
    c=pf.defaults("bulk","V2","live",ids)
    c["budget"]=float(CAP)
    return c


def audit(db):
    ids,copies=prepare(db)
    c=config(ids)
    reserves={}
    estimates=0
    seen={}
    for i in ids:
        row=pf.sample(db,i,ids)
        body=lab.request(row,c,lab.prompt("V2"))
        pf.inspect(body,row,lab.prompt("V2"))
        reserves[i]=Decimal(str(pf.reserve(body,lab.PRICES[c["model"]])))
        estimates+=pf.token_estimate(body)
    spent=Decimal(0)
    for rid, in db.execute("SELECT id FROM lab_run WHERE mode='live' AND prompt='V2' ORDER BY id"):
        run=lab.getrun(db,rid)
        if run["config"].get("scope")!="bulk":
            continue
        if run["config"]["retries"]>1 or run["instructions"]!=lab.prompt("V2"):
            raise ValueError("存在其他配置的批量任务，请核对")
        for k in run["tasks"]:
            i=int(k)
            if i in seen or i not in reserves:
                raise ValueError("计划重复或样本已变更")
            seen[i]=rid
        for call in lab.calls(db,rid):
            spent+=Decimal(str(call["cost"])) if call["cost"] is not None else reserves[call["issue"]]
    return ids,copies,reserves,spent,seen,pf.forecast(len(ids),estimates,dict(c,prices=lab.PRICES[c["model"]]))


def run(execute=False):
    with closing(sqlite3.connect(core.DATABASE.as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        ids,copies,reserves,spent,seen,forecast=audit(db)
        print("唯一输入",len(ids),"复用",copies,"已占用",spent,"预估",forecast,flush=True)
        if not execute:
            return
        token=re.search(r'name="local-token" content="([^"]+)"',urllib.request.urlopen(BASE+"/lab").read().decode())[1]
        def api(**payload):
            request=urllib.request.Request(BASE+"/lab/action",data=a.encode(payload).encode(),
                    headers={"Content-Type":"application/json","X-Local-Token":token})
            return json.load(urllib.request.urlopen(request,timeout=100))
        todo=[i for i in ids if i not in seen]
        batches=list(dict.fromkeys(seen.values()))+[todo[k:k+25] for k in range(0,len(todo),25)]
        for group in batches:
            if isinstance(group,list):
                c=config(group)
                x=api(op="preview",**c)
                if x["max_calls"]!=2*len(group) or x["instructions"]!=lab.prompt("V2") or spent+Decimal(str(x["estimate"]))>CAP:
                    raise ValueError("超出保守预留或版本变化，停止")
                rid=api(op="start",approval=x["fingerprint"],**c)["run"]
            else:
                rid=group
            job=lab.getrun(db,rid)
            p=lab.progress(db,job)
            while p["pending"]:
                i=p["pending"][0]
                if spent+reserves[i]>CAP:
                    raise ValueError("剩余预算不足，停止")
                new=api(op="step",run=rid)
                if new["attempts"]!=p["attempts"]+1:
                    raise ValueError("并发执行，停止")
                call=lab.calls(db,rid)
                row=next(x for x in reversed(call) if x["issue"]==i)
                spent+=Decimal(str(row["cost"])) if row["cost"] is not None else reserves[i]
                p=new
                if row["cost"] is None and row["status"]=="失败":
                    raise ValueError("连续缺用量，暂停核账")
            print("批次",rid,"成功",p["ok"],"/",p["n"],"请求",p["attempts"],"累计预留或费用",spent,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--approved",action="store_true")
    run(parser.parse_args().approved)
