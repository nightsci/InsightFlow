"""独立验证入口。按本地账本锁定教学测试与一次报告生成的总额。"""
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from collections import Counter

import annotation as a
import boundary
import core
import lab
import live_lab
import model
import preflight as pf

ROOT=core.ROOT/"local"/"final"
CACHE=ROOT/"analysis.json"
TEACH=core.ROOT/"local"/"v07"/"teaching-v1.sqlite3"


def facts(rows):
    return {key:dict(Counter(r[key] for r in rows.values())) for key in ("product","kind","module","severity")}


def body(data):
    return dict(model="deepseek-flash",thinking=dict(type="disabled"),temperature=0,max_tokens=600,
                response_format=dict(type="json_object"),messages=[
        dict(role="system",content="你是产品分析员。仅基于所给公开工单的边际分布，输出中文 JSON 对象，"
             "只有 interpretation 和 suggestion 两个字符串，各限一百字。前者解释值得核查的问题，"
             "后者给出具体验证动作。不得推断关联、趋势、因果、规模或收益。不得输出任何数字、数量词、百分比、等级或排名。"),
        dict(role="user",content=a.encode(data))])


def valid(v):
    return (isinstance(v,dict) and set(v)=={"interpretation","suggestion"} and all(
        isinstance(s,str) and 1<len(s)<=200 and not re.search(r"[\d%％零〇一二三四五六七八九十百千万亿两<>]|https?://",s)
        for s in v.values()))


def report_path(req):
    """保留原实验账本，后续按事实与提示指纹各保存一次。"""
    key=lab.request_hash(req)
    try:
        if json.loads(CACHE.read_text("utf8"))["fingerprint"]==key:
            return CACHE
    except FileNotFoundError:
        pass
    except (OSError,ValueError,KeyError,TypeError):
        return CACHE  # 损坏时停止请求，先人工核账
    return CACHE.parent/"reports"/(key+".json")


def lookup(rows):
    req=body(facts(rows))
    try:
        x=json.loads(report_path(req).read_text("utf8"))
        if x["fingerprint"]==lab.request_hash(req) and valid(x["notes"]):
            return x["notes"]
    except (OSError,KeyError,TypeError,ValueError):
        pass


def generate(data,*,scoped=False):
    req=body(data)
    path=report_path(req) if scoped else CACHE
    prices=lab.PRICES[req["model"]]
    cap=pf.reserve(req,prices)
    if cap>.10 or not lab.live():
        return
    x={"fingerprint":lab.request_hash(req),"reserved":cap,"notes":None}
    try:
        path.parent.mkdir(exist_ok=True,parents=True)
        with path.open("x",encoding="utf8") as f:
            json.dump(x,f)
    except FileExistsError:
        return
    try:
        reply=model.completion(req,os.environ["DEEPSEEK_API_KEY"].strip(),45)
        x["tokens"],x["cost"]=lab.usage(reply,prices)
        response=reply["choices"][0]
        v=json.loads(response["message"]["content"])
        if response["finish_reason"]=="stop" and valid(v):
            x["notes"]=v
    except (OSError,ValueError,KeyError,IndexError,AttributeError,TypeError):
        print("未生成合规的辅助分析，保留本地模板。")
    path.write_text(a.encode(x),encoding="utf8")


def main():
    ROOT.mkdir(parents=True,exist_ok=True)
    print("将执行已授权的两组教学测试和一次报告验证。仅本机隐藏输入，空值取消。")
    live_lab.enable()
    import app, batch_final, threading
    from contextlib import ExitStack
    with ExitStack() as stack:
        try:
            srv=stack.enter_context(app.server(8767))
        except OSError:
            print("使用已有实验服务续跑。")
        else:
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            stack.callback(srv.shutdown)
        for attempt in range(3):
            try:
                batch_final.run(True)
                break
            except (OSError,ValueError) as exc:
                print("任务暂停，正在核对已入库记录。",type(exc).__name__)
                if attempt<2:
                    time.sleep(80)
    for v in ("V2","V3"):
        if boundary.run(False,v)["estimate"]>.60:
            raise SystemExit("超出教学预留。")
        boundary.run(True,v,confirmed=True)
    print("等待批量任务结束以汇总统计，窗口可最小化。",flush=True)
    for _ in range(180):
        with closing(sqlite3.connect(core.DATABASE.as_uri()+"?mode=ro",uri=True)) as db:
            db.row_factory=sqlite3.Row
            db.execute("BEGIN")
            count=db.execute("""SELECT count(distinct issue) FROM lab_call c JOIN lab_run r ON c.run=r.id
                WHERE r.mode='live' AND r.prompt='V2' AND json_extract(config,'$.scope')='bulk'
                AND (status IN ('通过','失败') OR (status='请求中' AND attempt=2 AND unixepoch('now')-unixepoch(c.created)>90))""").fetchone()[0]
            if count>=249:
                import analytics
                meta,rows,needs=analytics.scope(db,{})
                if sum(bool(r["values"]) for r in rows.values())>200:
                    generate(facts(rows))
                    print("报告验证已结束。")
                    return
        time.sleep(10)
    print("批量尚未完成，仅保留本地报告。")


if __name__=="__main__":
    main()
