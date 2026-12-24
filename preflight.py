"""仅本地预检。先查准入编号，再读取反馈白名单字段。"""
import json
import math
import re

import annotation as a
import clustering
from collectors.cleaner import redact
from collectors.filters import SENSITIVE, SECURITY

LEAK=re.compile(r"(?i)github[ _-]?labels?|labels_json|dev_advice|样本分组|参考答案|人工标注|"
                r"ignore (?:all |the )?previous|忽略(?:以上|之前)|system prompt|"
                r"BEGIN [^\n]*KEY|(?:api[_ -]?key|token|密码|secret)\s*[:=]\s*[a-z0-9_-]{6,}")


def groups(db):
    allowed=set(clustering.eligible(db))
    candidates={r[0] for r in db.execute("SELECT issue_id FROM sample_candidate")}
    dev={row["id"] for row in a.roster(db) if row["team"]==a.DEV and row["status"]!="已隔离"}
    return {"dev":sorted(allowed & dev),"bulk":sorted(allowed-candidates)}


def sample(db,i,allowed):
    if type(i) is not int or i not in allowed:
        raise ValueError("编号不在本次授权的数据范围。")
    row=dict(db.execute("SELECT issue_id id,title,summary text,raw_text original FROM feedback WHERE issue_id=?",(i,)).fetchone())
    if not all(isinstance(row[k],str) and row[k].strip() for k in ("title","text","original")):
        raise ValueError(f"工单 #{i} 缺少可用正文或标题。")
    return row


def inspect(body,row,instructions):
    sys,user=body["messages"]
    data=json.loads(user["content"])
    if (sys!={"role":"system","content":instructions} or user["role"]!="user"
        or data!={k:row[k] for k in ("id","title","text")}):
        raise ValueError("请求与允许发送的字段或提示词不一致。")
    for s in (data["title"],data["text"]):
        if redact(s)!=s or any(p.search(s) for p in (SENSITIVE,SECURITY,LEAK)):
            raise ValueError(f"工单 #{row['id']} 命中敏感或泄露规则，已拦截，请在本地复核。")


def token_estimate(body):
    # 官方粗估，另给角色和边界留 32 tokens。代码、日志、稀有字符误差较大。
    content="".join(m["content"] for m in body["messages"])
    return math.ceil(.3*(len(content)+sum(not ch.isascii() for ch in content)))+32


def reserve(body,prices):
    # 另用不含缓存折扣的保守预算，按序列化字节数及输出上限预留。
    return ((len(a.encode(body).encode())+512)*prices[1]+body["max_tokens"]*prices[2])/1e6


def forecast(count,inputs,config):
    out=min(256,config["max_tokens"])*count
    _,price_in,price_out=config["prices"]
    return dict(input_tokens=inputs,output_tokens=out,
                expected_cost=round((inputs*price_in+out*price_out)/1e6,6))


def defaults(scope,version,mode,ids):
    return dict(scope=scope,prompt=version,mode=mode,ids=ids,model="deepseek-flash",
                temperature=0,max_tokens=768,retries=1,budget=(16 if version=="V3" else 13) if scope=="bulk" else (1.5 if version=="V3" else 1))


if __name__=="__main__":
    import core
    import lab
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(core.DATABASE.as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        for group,ids in groups(db).items():
            for ver in ("V1","V2","V3"):
                if not ids:
                    continue
                x=lab.prepare(db,defaults(group,ver,"mock",ids))
                print(group,ver,len(ids),{k:x[k] for k in
                      ("input_tokens","output_tokens","expected_cost","max_calls","estimate")})
