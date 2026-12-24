"""概览、洞察与报告共用同一个只读样本范围。单条辅助答案走显式接触确认。"""
from collections import Counter, defaultdict
from datetime import date
import json
import hashlib

import annotation as a
import clustering as cl
import demand
import lab
import priority as pr
import predictions as pred
from rubric import DIMS

SOURCES=("人工确认","人工提交","人工确认辅助稿","AI 辅助",pred.SOURCE,pred.REUSED,pred.FAILED,"未分类")
COLUMNS=("product","month","source",*DIMS)
FILTERS=("product","start","end","language","source")
THRESHOLD=.30


def labels(db,i,dev,mapping=None):
    prediction=(mapping or {}).get(i)
    if i not in dev:
        return prediction or (SOURCES[-1],{})
    human=a.current(db,i)
    if human and human[0]["status"] in a.DONE:
        return SOURCES[0 if human[0]["status"]=="已确认" else 1],json.loads(human[0]["payload"])
    ai=lab.advice(db,i)
    if prediction and not (ai and ai["confirmed"]):
        return prediction
    if ai:
        return SOURCES[2 if ai["confirmed"] else 3],ai["content"]
    return SOURCES[-1],{}


def checked_filters(raw,rows):
    if not isinstance(raw,dict) or set(raw)-set(FILTERS):
        raise ValueError("筛选字段无效。")
    f={k:raw.get(k,"") for k in FILTERS}
    if any(not isinstance(v,str) for v in f.values()):
        raise ValueError("筛选值需为文本。")
    for k in ("start","end"):
        if f[k]:
            try:
                f[k]=date.fromisoformat(f[k]).isoformat()
            except ValueError:
                raise ValueError("日期格式无效。") from None
    if f["start"] and f["end"] and f["start"]>f["end"]:
        raise ValueError("开始日期不能晚于结束日期。")
    opts={k:sorted({r[k] for r in rows.values()}) for k in ("product","language")}
    opts["source"]=list(SOURCES)
    if any(f[k] and f[k] not in vs for k,vs in opts.items()):
        raise ValueError("请重新选择产品、语言或分类状态。")
    return f,opts


def scope(db,raw):
    rows=cl.corpus(db)
    f,opts=checked_filters(raw,rows)
    rev=demand.latest(db)
    snap=None
    if rev:
        try:
            snap=demand.load(db,rev,cl.signature(rows))
        except ValueError:
            pass  # 名单变化时旧版本整池停用，不能借报告回看
    items=snap["items"] if snap else []
    w=snap["weights"] if snap else pr.WEIGHTS
    refs={i:q for d in items for i,q in zip(d["ids"],d["quotes"])}
    dev=lab.dev(db)
    mapping=pred.index(db,rows)
    selected={}
    for i,r in rows.items():
        if any(f[k] and r[k]!=f[k] for k in ("language","product")):
            continue
        if r["day"]<f["start"] or (f["end"] and r["day"]>f["end"]):
            continue
        source,v=labels(db,i,dev,mapping)
        if f["source"] and source!=f["source"]:
            continue
        q=refs.get(i,"")
        reliable=bool(q and q in r["raw"] and q in r["body"])
        selected[i]=dict(r,source=source,month=r["day"][:7],quote=q if reliable else "",
                         values=v,**{k:v.get(k,"未分类") for k in DIMS})
    # 部分命中的需求不带出筛选范围外的摘要、影响推断和引文。
    clipped=[]
    for d in items:
        ids=[i for i in d["ids"] if i in selected]
        if not ids:
            continue
        if len(ids)!=len(d["ids"]):
            d=dict(d,ids=ids,plan="仅命中部分工单，建议核实当前证据后再制定方案。",
                   name=selected[ids[0]]["title"],impact="未知",
                   impact_source="未知",effort="未知",checked=False,source="部分命中 · 待核实",
                   quotes=[selected[i]["quote"] for i in ids])
        clipped.append(d)
    needs=demand.enrich(clipped,rows) if clipped else []
    for r in needs:
        r["band"]=str(r["freq"]) if r["freq"]<=2 else "3–4" if r["freq"]<=4 else "5+"
    scores={x["id"]:x for x in pr.rank(needs,w)}
    for d in needs:
        d.update(scores[d["id"]])
    needs.sort(key=lambda d:(-d["completeness"],d["available"],d["within"] or 10**9,d["id"]))
    public=db.execute("SELECT count(*) FROM github_issue WHERE dataset=?",(a.DATA,)).fetchone()[0]
    return dict(public=public,eligible=len(rows),filters=f,options=opts,rev=rev if snap else None,
                anchor=max((r["day"] for r in rows.values()),default=None),weights=w),selected,needs


def distribution(records):
    charts={}
    for key in COLUMNS:
        values=defaultdict(Counter)
        for r in records:
            values[r[key]][r["source"]]+=1
        bars=[dict(label=k,n=sum(c.values()),sources=dict(c)) for k,c in values.items()]
        bars.sort(key=lambda b:(b["label"]=="未分类",-b["n"],b["label"]) if key!="month" else b["label"])
        charts[key]=bars
    return charts


def brief(d):
    return {k:d[k] for k in ("id","name","product","count","freq","impact","impact_source","source",
                             "points","within","available","complete","completeness","lower","upper","band")}


def summarize(meta,rows,needs):
    count=len(rows)
    ready=sum(d["complete"] for d in needs)
    total=sum(len(d["available"]) for d in needs)
    matrix=Counter((d["impact"],d["band"]) for d in needs)
    return dict(**meta,n=count,classified=sum(bool(r["values"]) for r in rows.values()),
                trace=sum(bool(r["quote"]) for r in rows.values()),needCount=len(needs),full=ready,
                fields=total,possible=len(needs)*len(pr.WEIGHTS),charts=distribution(rows.values()),
                priorities=[brief(d) for d in needs[:8]],levels=list(pr.IMPACT),
                matrix=[dict(level=k[0],band=k[1],n=v) for k,v in matrix.items()],
                unknown=sum(d["impact"]=="未知" for d in needs),
                unestimated=sum(d["effort"]=="未知" for d in needs))


def pairs(rows,across):
    # IDF 只在当前筛选范围内计算，不改变已保存的聚类。
    scores=cl.similarities(rows,across=across)
    return [dict(ids=[i,j],score=s,titles=[rows[i]["title"],rows[j]["title"]],
                 products=[rows[i]["product"],rows[j]["product"]])
            for (i,j),s in Counter(scores).most_common(10) if s>=THRESHOLD]


def insights(rows,needs):
    top=sorted((d for d in needs if d["freq"]>=2),key=lambda d:-d["freq"])
    severe=[d for d in needs if d["impact"] in ("S0","S1")]
    products=[]
    for product in sorted({r["product"] for r in rows.values()}):
        sub=[r for r in rows.values() if r["product"]==product]
        bars=distribution(sub)
        products.append(dict(product=product,n=len(sub),classified=sum(bool(r["values"]) for r in sub),
                             kind=bars["kind"],module=bars["module"]))
    return dict(frequent=list(map(brief,top[:10])),high=list(map(brief,severe[:10])),
                similar=pairs(rows,False),cross=pairs(rows,True),structure=products,
                review=sum((r["source"]==pred.FAILED or r["values"].get("uncertain")=="是") for r in rows.values()),
                threshold=THRESHOLD)


def subset(rows,needs,q):
    key,value=q.get("key"),q.get("value")
    if key in COLUMNS:
        return [i for i,r in rows.items() if r[key]==value and (not q.get("product") or r["product"]==q["product"])]
    if key=="demand":
        return demand.find(needs,value)["ids"]
    if key=="matrix":
        return [i for d in needs if [d["impact"],d["band"]]==value for i in d["ids"]]
    if key=="pair" and isinstance(value,list) and len(value)==2 and all(type(i) is int and i in rows for i in value):
        return value
    if key=="quality":
        if value=="review":
            return [i for i,r in rows.items() if (r["source"]==pred.FAILED or r["values"].get("uncertain")=="是")]
        if value=="missing":
            return [i for i,r in rows.items() if not r["quote"]]
        if value in ("impact","effort"):
            return [i for d in needs if d[value]=="未知" for i in d["ids"]]
    raise ValueError("无效的下钻范围。")


def drill(db,rows,needs,b):
    q=b["query"]
    ids=subset(rows,needs,q)
    show=q["key"] in DIMS or (q["key"]=="quality" and q.get("value")=="review")
    dev=lab.dev(db)
    touch=[i for i in ids if show and rows[i]["source"] in SOURCES[2:6] and i in dev and not lab.access(db,i)["exposed"]]
    key=hashlib.sha256(a.encode([q,touch]).encode()).hexdigest()
    if touch and b.get("accept")!=key:
        return {"consent":key,"count":len(touch)}
    for i in touch:
        lab.expose(db,i)
    result=[]
    for i in ids:
        r=rows[i]
        val=r["values"] if show else {}
        quote=val.get("quote",r["quote"])
        result.append(dict({k:r[k] for k in ("id","number","title","day","language","product","source","url")},
                           quote=quote if quote and quote in r["raw"] else "",category={k:val[k] for k in DIMS if k in val}))
    return dict(records=result)


def dispatch(db,b):
    op=b["op"]
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE" if op=="drill" and b.get("accept") else "BEGIN")
    meta,rows,needs=scope(db,b.get("filters",{}))
    if op=="drill":
        return drill(db,rows,needs,b)
    if op=="raw":
        i=b["id"]
        if type(i) is not int or i not in rows:
            raise ValueError("工单不在当前分析范围内。")
        return dict(raw=rows[i]["raw"])
    data=summarize(meta,rows,needs)
    if op=="insights":
        data.update(insights(rows,needs))
    elif op=="reports":
        import insight_report
        import validation
        sections=insight_report.sections(data,rows,needs)
        notes=validation.lookup(rows)
        data["assisted"]=bool(notes)
        if notes and b.get("assist") is True:
            sections[5][2].extend(["模型推断 · "+notes["interpretation"],"模型建议 · "+notes["suggestion"]])
        data["report"]=insight_report.render(sections)
    elif op!="overview":
        raise ValueError("未知分析页面。")
    return data
