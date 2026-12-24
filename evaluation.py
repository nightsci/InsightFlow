"""只比较同批、同设置、成功返回且具有对应参考来源的开发工单。"""
from collections import Counter
from itertools import combinations
import json
import annotation as a
import lab
import preflight as pf
from rubric import DIMS, RULES


def evidence_rates(ref,pred,documents):
    """以工单为单位。重复引文有明确位置则采用，否则只在位置唯一时判重叠。"""
    exact=overlap=resolved=0
    for i,v in ref.items():
        r=documents[i]
        q=pred[i]["quote"]
        exact+=lab.exact(q,r)
        raw=r["original"]
        t=v["quote"]
        if not t or not q or t not in raw or q not in raw:
            continue
        start=v.get("start",raw.index(t))
        if raw[start:start+len(t)]!=t:
            continue
        if q==t:
            overlap+=1
        else:
            if raw.find(q)!=raw.rfind(q) or ("start" not in v and raw.find(t)!=raw.rfind(t)):
                continue
            pos=raw.index(q)
            overlap+=max(start,pos)<min(start+len(t),pos+len(q))
        resolved+=1
    return dict(verbatim=exact/len(ref),overlap=overlap/resolved if resolved else None,
                comparable=resolved)


def measures(ref,pred,manual,documents=None):
    if not ref:
        return None
    result={"n":len(ref),"dims":{},"cases":[]}
    if documents is not None:
        result.update(evidence_rates(ref,pred,documents))
    result["evidence"]=sum(pred[i]["quote"]==v["quote"] for i,v in ref.items())/len(ref)
    for k in DIMS:
        matrix=Counter((v[k],pred[i][k]) for i,v in ref.items())
        hits=sum(n for (x,y),n in matrix.items() if x==y)
        score={("accuracy" if manual else "agreement"):hits/len(ref),
               "matrix":[[x,y,n] for (x,y),n in matrix.items()]}
        if manual:
            labels=sorted({x for pair in matrix for x in pair})
            per={}
            for x in labels:
                tp=matrix[x,x]
                actual=sum(n for (t,_),n in matrix.items() if t==x)
                guessed=sum(n for (_,p),n in matrix.items() if p==x)
                per[x]=[tp/guessed if guessed else 0,tp/actual if actual else 0,2*tp/(actual+guessed),actual]
            score.update(per=per,precision=sum(v[0] for v in per.values())/len(per),
                         recall=sum(v[1] for v in per.values())/len(per),macro_f1=sum(v[2] for v in per.values())/len(per))
        result["dims"][k]=score
    for i,v in ref.items():
        y=pred[i]
        diffs=[dict(field=DIMS[k],expected=v[k],predicted=y[k],
                    check=next(row[2] for row in RULES[k] if row[0]==v[k])) for k in DIMS if v[k]!=y[k]]
        if diffs or v["quote"]!=y["quote"]:
            result["cases"].append(dict(id=i,diffs=diffs,quote=y["quote"],reference=v["quote"],reason=y["reason"]))
    return result


def usage_summary(db,run):
    p=lab.progress(db,run)
    result=dict(cost=p["cost"],mean=p["stats"].get("mean_ms"),p95=p["stats"].get("p95_ms"))
    usage=[json.loads(r[0]).get("usage") or {} for r in db.execute(
        "SELECT raw_json FROM lab_response WHERE run=?",(run["id"],))]
    if p["tokens"] is not None and len(usage)==p["attempts"]:
        result.update(inputs=sum(u["prompt_tokens"] for u in usage),
                      outputs=sum(u["completion_tokens"] for u in usage))
    return result


def compare(db,b):
    ids=b["runs"]
    if not isinstance(ids,list) or len(ids) not in (1,2,3):
        raise ValueError("请选择一至三个版本。")
    db.execute("BEGIN IMMEDIATE")
    runs=[lab.getrun(db,x) for x in ids]
    if any(x["mode"]!="live" or x["config"].get("scope","dev")!="dev" for x in runs):
        raise ValueError("仅真实开发实验可进行参考对比。")
    for left,right in combinations(runs,2):
        # 费用上限不影响生成，V3 因增加引文而提高预留。
        if (left["prompt"]==right["prompt"] or set(left["tasks"])!=set(right["tasks"])
            or dict(left["config"],budget=None)!=dict(right["config"],budget=None)):
            raise ValueError("对比需同一批样本、相同参数及不同提示词版本。")
    models={x["actual_model"] for run in runs for x in lab.calls(db,run["id"]) if x["result"]}
    if len(models)>1:
        raise ValueError("实际返回模型不同，不可合并比较。")
    predictions=[]
    for run in runs:
        predictions.append({x["issue"]:json.loads(x["result"]) for x in lab.calls(db,run["id"]) if x["result"]})
    roster=lab.dev(db)
    common=set(roster).intersection(*predictions)
    manual,ai,documents={},{},{}
    for i in sorted(common):
        row=roster[i]
        r=lab.task(db,i)
        documents[i]=r
        for run in runs:
            body=lab.request(r,run["config"],run["instructions"])
            if lab.request_hash(body)!=run["tasks"][str(i)]:
                raise ValueError("工单内容发生变化，请重新运行实验。")
        if row["status"] in a.DONE and lab.access(db,i)["certified_rev"]==row["rev"]:
            manual[i]=json.loads(a.current(db,i)[0]["payload"])
        original=lab.advice(db,i,True)
        if original:
            ai[i]=original["content"]
        lab.expose(db,i)
    pairs=[]
    for (first,left),(second,right) in combinations(zip(runs,predictions),2):
        if not common:
            break
        pair=measures({i:left[i] for i in sorted(common)},right,False,documents)
        pair["versions"]=[first["prompt"],second["prompt"]]
        pair["all"]=sum(all(left[i][k]==right[i][k] for k in DIMS) for i in common)/len(common)
        for case in pair["cases"]:
            case["first_reason"]=left[case["id"]]["reason"]
        pairs.append(pair)
    return [dict(pair=pairs[0] if pairs and len(runs)==2 and run==runs[0] else None,
                 pairs=pairs if run==runs[0] else [],usage=usage_summary(db,run),
                 verbatim=sum(lab.exact(y[i]["quote"],documents[i]) for i in common)/len(common) if common else None,
                 mood=dict(Counter(y[i]["mood"] for i in common)),
                 baseline=dict(Counter(v["mood"] for v in ai.values())),
                 run=run["id"],prompt=run["prompt"],matched=len(common),total=len(run["tasks"]),
                 outputs=[y[i] for i in sorted(common)],
                 manual=measures(manual,y,True,documents),ai=measures(ai,y,False,documents)) for run,y in zip(runs,predictions)]


def home(db):
    tasks=[]
    for i,r in lab.dev(db).items():
        ad=lab.advice(db,i)
        acc=lab.access(db,i)
        tasks.append(dict(id=i,product=r["product"],status=r["status"],rev=r["rev"],
                          advice=("已确认" if ad["confirmed"] else "待确认") if ad else "暂无",
                          exposed=bool(acc["exposed"]),certified=acc["certified_rev"]==r["rev"] and r["status"] in a.DONE))
    runs=[lab.getrun(db,r[0]) for r in db.execute(
        "SELECT id FROM lab_run WHERE dataset=? AND spec=? ORDER BY id DESC",(a.DATA,lab.VERSION))]
    return dict(tasks=tasks,spec=lab.VERSION,live=lab.live(),prices=lab.PRICES,
                prompts={k:lab.prompt(k) for k in ("V1","V2","V3")},frozen=bool(a.plan(db)["frozen_at"]),
                fields=a.FIELDS,options={**a.OPTIONS,**{k:[x[0] for x in v] for k,v in RULES.items()}},
                runs=[lab.progress(db,x) for x in runs])


def dispatch(db,b):
    op=b["op"]
    if op in ("view","confirm","certify","edit"):
        return lab.update(db,b)
    if op=="batch":
        db.execute("BEGIN IMMEDIATE")
        result=[]
        for i in lab.dev(db):
            record=lab.advice(db,i)
            if record:
                lab.expose(db,i)
                result.append(record)
        return result
    if op in ("plan","launch"):
        return lab.plan_runs(db,b)
    if op=="preview":
        return lab.prepare(db,b)
    if op=="start":
        return lab.start(db,b)
    if op=="step":
        return lab.step(db,b["run"])
    if op=="compare":
        return compare(db,b)
    if op=="bulk_outputs":
        db.execute("BEGIN")
        run=lab.getrun(db,b["run"])
        if run["mode"]!="live" or run["config"].get("scope")!="bulk":
            raise ValueError("仅可查看批量分类预测。")
        allowed=set(pf.groups(db)["bulk"])
        outputs=[]
        for row in lab.calls(db,run["id"]):
            i=row["issue"]
            if row["result"] and i in allowed:
                r=pf.sample(db,i,allowed)
                if lab.request_hash(lab.request(r,run["config"],run["instructions"]))==run["tasks"][str(i)]:
                    outputs.append(json.loads(row["result"]))
        return outputs
    if op=="snapshot":
        return lab.getrun(db,b["run"])["instructions"]
    raise ValueError("未知实验操作。")
