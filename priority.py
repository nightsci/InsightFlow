"""改良 RICE。各项为排序信号，分值不是市场规模、概率或收益。"""
from datetime import date
import math

WEIGHTS={"frequency":25,"impact":30,"evidence":20,"recency":15,"ease":10}
NAMES=dict(zip(WEIGHTS,["样本频次","问题影响","证据可信度","时间新近性","投入便利度"]))
IMPACT={"S0":1,"S1":.8,"S2":.5,"S3":.2,"未知":None}
EFFORT={"小":1,"中":.6,"大":.2,"未知":None}


def weights(w):
    if (not isinstance(w,dict) or set(w)!=set(WEIGHTS)
        or any(type(n) is not int or not 0<=n<=100 for n in w.values()) or not sum(w.values())):
        raise ValueError("各权重须为 0–100 的整数，且不能全为零。")
    return w


def signals(n,impact,trace,checked,day,anchor,effort):
    age=(date.fromisoformat(anchor)-date.fromisoformat(day)).days
    return dict(frequency=min(1,math.log1p(n)/math.log(11)),impact=IMPACT[impact],
                evidence=trace*(1 if checked else .5),recency=2**(-max(0,age)/180),ease=EFFORT[effort])


def score(values,w):
    total=sum(w[k] for k,v in values.items() if v is not None)
    if not total:
        return None
    return round(100*sum(w[k]*v for k,v in values.items() if v is not None)/total,2)


def scenarios(values,w):
    """补齐缺失项的两种边界情景。既不修改原始信号，也不参与排名。"""
    known=sum(w[k] for k,v in values.items() if v is not None)
    low,high=values.copy(),values.copy()
    missing=[]
    for k,scale in (("impact",IMPACT),("ease",EFFORT)):
        if values[k] is None:
            choices=[v for v in scale.values() if v is not None]
            low[k],high[k]=min(choices),max(choices)
            if w[k]:
                missing.append(k)
    return dict(coverage=round(100*known/sum(w.values()),1),missing=missing,
                lower=score(low,w),upper=score(high,w))


def order(rows,w):
    values={r["id"]:score(r["signals"],w) for r in rows}
    return sorted(values,key=lambda i:(values[i] is None,-(values[i] or 0),i))


def rank(rows,w):
    weights(w)
    baseline={i:n for n,i in enumerate(order(rows,WEIGHTS),1)}
    index={r["id"]:r for r in rows}
    result=[]
    groups={}
    for pos,i in enumerate(order(rows,w),1):
        s=index[i]["signals"]
        points=score(s,w)
        available=tuple(k for k in WEIGHTS if s[k] is not None)
        effective=[k for k in available if w[k]]
        if points is not None:
            groups[available]=groups.get(available,0)+1
        result.append(dict(id=i,points=points,rank=pos if points is not None else None,**scenarios(s,w),
                           available=list(available),effective=effective,complete=len(available)==len(WEIGHTS),
                           within=groups.get(available),completeness=round(100*len(available)/len(WEIGHTS),1),
                           change=baseline[i]-pos if points is not None else None))
    return result


def sensitivity(rows,w,i):
    """单独将一个权重调高、调低 20%，其余保持不动。"""
    weights(w)
    values=next(r["signals"] for r in rows if r["id"]==i)
    cohort=[r for r in rows if all((r["signals"][k] is None)==(values[k] is None) for k in WEIGHTS)]
    result={}
    for k in WEIGHTS:
        def position(ratio):
            ww={**w,k:w[k]*ratio}
            if score(values,ww) is None:
                return None
            return order(cohort,ww).index(i)+1
        result[k]=[position(.8),position(1.2)]
    return result
