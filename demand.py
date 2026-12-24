"""需求版本是完整分区快照。任何成员变动都要重新计算证据和评分。"""
import csv
import io
import json
import re
from collections import Counter

import core
import clustering as cl
import priority as pr
from collectors.cleaner import language
from annotation import DATA, encode, now
from rubric import RULES

MODULES=[r[0] for r in RULES["module"]]
STATES=["待分析","计划解决","暂缓","已完成"]
TEXT=("name","pain","expect","plan")
PATTERNS=[
    (1,"retriev|rerank|recall|检索|召回|排序"),
    (0,"knowledge|dataset|chunk|vector|document|parser|pdf|embedding|知识库|向量|文档|解析|切片"),
    (4,"workflow|node|chatflow|工作流|节点|编排"),
    (3,"agent|skill|智能体"),
    (7,"login|permission|account|登录|权限|账户"),
    (8,"deploy|docker|redis|install|部署|安装|环境变量"),
    (2,"llm|model|token|prompt|模型|提示词"),
    (5,r"\bapi\b|webhook|plugin|sdk|插件|集成|接口"),
    (6,"conversation|history|context|对话|会话|上下文"),
    (9,"export|import|backup|导入|导出|备份"),
    (10,"button|display|editor|screen|页面|界面|显示|按钮")]


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS demand_revision(
        rev INTEGER PRIMARY KEY, dataset TEXT NOT NULL, signature TEXT NOT NULL, algorithm TEXT NOT NULL,
        threshold REAL NOT NULL, weights TEXT NOT NULL, items TEXT NOT NULL,
        action TEXT NOT NULL, reason TEXT NOT NULL, affected TEXT NOT NULL, created TEXT NOT NULL)""")


def excerpt(row):
    title=set(cl.terms(row["title"] or ""))
    candidates=[]
    for line in cl.clean(row["body"]).splitlines():
        q=line.strip()[:220]
        if len(q)<6 or q not in row["raw"] or re.match(r"^(?:v?\d+\.\d+\.\d+|[\x60|{])",q):
            continue
        overlap=len(title.intersection(cl.terms(q)))
        clue=bool(re.search(r"fail|can.t|cannot|wrong|unable|instead|error|stops|missing|无法|失败|报错|希望|异常|不能",q,re.I))
        candidates.append((min(overlap,4)+2*clue+int(len(q)>=18),q))
    return max(candidates,key=lambda x:x[0],default=(0,""))[1]


def expectation(r):
    section=re.search(r"(?im)^#+[^\n]*(?:expected behavio[u]?r|预期结果|期望行为|预期行为)[^\n]*\n([^#]+)",r["body"])
    if section:
        q=section[1].strip()[:320]
        if q.lower() not in ("","_no response_","n/a","none") and q in r["raw"]:
            return q
    return "待核实用户期望"


SUGGESTIONS=[
    "用原始文档检查解析、分块和索引各阶段结果，定位首个异常步骤。",
    "固定查询和知识库版本，对照过滤前后的召回片段与排序。",
    "对照模型参数和实际请求，检查响应完整性及用量。",
    "核对技能配置、工具选择和失败后的恢复路径。",
    "回放最小工作流，对照关键节点的输入、输出和终态。",
    "核对接口契约与调用版本，补充边界条件的集成测试。",
    "复现连续会话，核对历史保留、上下文截断和切换行为。",
    "使用不同角色复核账户操作与预期权限范围。",
    "固定部署版本和环境配置，比较最小可运行环境。",
    "核对写入前后的记录数量、字段和失败回退行为。",
    "复现操作顺序并记录界面反馈，对比不同设备下的表现。",
    "复现问题并核对使用条件，再确定改动范围。"]


def draft(ids,rows,scores,method):
    ids=sorted(ids)
    first=rows[ids[0]]
    title=first["title"] or "待梳理工单 #"+str(first["number"])
    module=next((MODULES[i] for i,p in PATTERNS if re.search(p,title,re.I)),MODULES[-1])
    quotes=[excerpt(rows[i]) for i in ids]
    return dict(id=ids[0],ids=ids,name=title,module=module,pain=quotes[0] or title,
                expect=expectation(first),plan="建议"+SUGGESTIONS[MODULES.index(module)],
                impact="未知",effort="未知",checked=False,status=STATES[0],quotes=quotes,
                source="规则提取 · 待核实",impact_source="未知",method=method,similarity=cl.cohesion(ids,scores))


def partition(items,rows):
    ids=[i for item in items for i in item["ids"]]
    if sorted(ids)!=sorted(rows) or any(not item["ids"] or item["id"]!=min(item["ids"])
            or len({rows[i]["product"] for i in item["ids"]})!=1 for item in items):
        raise ValueError("每张可用工单必须且只能属于一个同产品需求。")


def build(rows,threshold,previous=()):
    scores=cl.similarities(rows)
    old={tuple(r["ids"]):r for r in previous}
    return [old.get(g) or draft(g,rows,scores,"自动聚类" if len(g)>1 else "独立问题")
            for g in cl.group(rows,scores,threshold)]


def save(db,rows,items,t,w,action,reason,affected):
    partition(items,rows)
    pr.weights(w)
    return db.execute("""INSERT INTO demand_revision
        (dataset,signature,algorithm,threshold,weights,items,action,reason,affected,created)
        VALUES(?,?,?,?,?,?,?,?,?,?)""",(DATA,cl.signature(rows),cl.ALGORITHM,t,encode(w),encode(items),
        action,core.note(reason,600),encode(affected),now())).lastrowid


def latest(db):
    return db.execute("SELECT COALESCE(MAX(rev),0) FROM demand_revision WHERE dataset=?",(DATA,)).fetchone()[0]


def load(db,rev,sig):
    row=db.execute("SELECT * FROM demand_revision WHERE rev=? AND dataset=? AND signature=?",
                   (rev,DATA,sig)).fetchone()
    if not row:
        raise ValueError("版本不可用或隔离名单已变化，请刷新并重新聚类。")
    return dict(row,items=json.loads(row["items"]),weights=json.loads(row["weights"]))


def enrich(items,rows):
    anchor=max(r["day"] for r in rows.values())
    result=[]
    for d in items:
        members=[rows[i] for i in d["ids"]]
        valid=sum(bool(q and q in r["raw"] and q in r["body"]) for q,r in zip(d["quotes"],members))
        count=len(members)
        n=len({" ".join(r["body"].casefold().split()) for r in members})
        last=max(r["day"] for r in members)
        values=pr.signals(n,d["impact"],valid/count,d["checked"],last,anchor,d["effort"])
        result.append(dict(d,product=members[0]["product"],count=count,freq=n,valid=valid,
                           numbers=[m["number"] for m in members],day=last,signals=values))
    return result


def history(db,sig,rev):
    return [dict(r,affected=json.loads(r["affected"])) for r in db.execute("""
        SELECT rev,threshold,action,reason,affected,created FROM demand_revision
        WHERE dataset=? AND signature=? AND rev<=? ORDER BY rev DESC""",(DATA,sig,rev))]


def find(items,i):
    if type(i) is int:
        for d in items:
            if d["id"]==i:
                return d
    raise ValueError("找不到该版本的需求。")


def edit(d,b,rows):
    v=b["values"]
    if set(v)!=set(TEXT)|{"impact","module","effort","status","checked","quotes"}:
        raise ValueError("请检查编辑字段。")
    clean={k:core.note(v[k],500 if k=="name" else 2000) for k in TEXT}
    for k,choices in dict(impact=pr.IMPACT,module=MODULES,effort=pr.EFFORT,status=STATES).items():
        if v[k] not in choices:
            raise ValueError("分类、状态或估计值无效。")
    if type(v["checked"]) is not bool or not isinstance(v["quotes"],list) or len(v["quotes"])!=len(d["ids"]):
        raise ValueError("核对状态或引文数量无效。")
    for i,q in zip(d["ids"],v["quotes"]):
        if (not isinstance(q,str) or len(q)>500 or (q and (len(q.strip())<2 or q not in rows[i]["raw"]
                or q not in rows[i]["body"])) or (v["checked"] and not q)):
            raise ValueError("请逐字引用每张工单的正文，核对时不可留空。")
    source="人工编辑" if any(clean[k]!=d[k] for k in TEXT) or v["module"]!=d["module"] else d["source"]
    origin="人工估计" if v["impact"]!=d["impact"] else d["impact_source"]
    return dict(d,**{**v,**clean},source=source,impact_source=origin if v["impact"]!="未知" else "未知")


def change(db,b,rows,version):
    items=version["items"]
    t,w=version["threshold"],version["weights"]
    op=b["op"]
    affected=[]
    if op=="weights":
        w=pr.weights(b["weights"])
        action="保存权重"
    elif op=="restore":
        old=load(db,core.issue_number(b["target"]),cl.signature(rows))
        items,t,w=old["items"],old["threshold"],old["weights"]
        action="恢复 V"+str(old["rev"])
    elif op=="edit":
        d=find(items,b["id"])
        new=edit(d,b,rows)
        items[items.index(d)]=new
        action="编辑需求" if d["status"]==new["status"] else d["status"]+" → "+new["status"]
        affected=d["ids"]
    elif op in ("merge","split"):
        ids=b["ids"]
        if not isinstance(ids,list) or not ids or any(type(i) is not int for i in ids) or len(set(ids))!=len(ids):
            raise ValueError("请选择不重复的编号。")
        if op=="merge":
            selected=[find(items,i) for i in ids]
            if len(ids)<2 or len({rows[i]["product"] for i in ids})!=1:
                raise ValueError("只能合并同一产品的至少两条需求。")
            affected=sorted(i for d in selected for i in d["ids"])
            groups=[affected]
            action="人工合并"
        else:
            d=find(items,b["id"])
            if not set(ids)<set(d["ids"]):
                raise ValueError("请拆出部分工单，原组至少保留一条。")
            selected=[d]
            affected=d["ids"]
            groups=[sorted(ids),sorted(set(affected)-set(ids))]
            action="人工拆分"
        scores=cl.similarities(rows)
        items=[d for d in items if d not in selected]+[draft(g,rows,scores,action) for g in groups]
    else:
        raise ValueError("未知操作。")
    return save(db,rows,items,t,w,action,b["reason"],affected)


def report(d,rows,generator=None):
    """可注入报告生成器。在线适配器暂未启用。"""
    if generator is not None:
        return generator(d)
    refs="\n".join(f"- {rows[i]['product']} #{rows[i]['number']}　{q or '待提取'}　{rows[i]['url']}"
                   for i,q in zip(d["ids"],d["quotes"]))
    sections=[
        ("需求背景",f"{d['product']} · {d['module']}。最近反馈 {d['day']}。{d['source']}。"),
        ("用户痛点",d["pain"]),
        ("原始反馈证据",refs),
        ("影响范围",f"样本内 {d['count']} 张工单，去重 {d['freq']} 条。影响 {d['impact']}（{d['impact_source']}）。"
                  "定额抽样，无法推算真实覆盖率、投诉率或市场规模。"),
        ("建议解决方案",d["plan"]),
        ("核心功能","建议围绕以下期望设计最小可验证功能。"+d["expect"]),
        ("验收标准","建议逐一复现所列工单并对照以下期望验收，覆盖正常路径、失败提示和旧版本回归。"+d["expect"]),
        ("建议观察指标","建议跟踪相关任务完成率、失败重试次数及同类工单复发量，基线和目标待验证。"),
        ("风险及待确认事项",f"研发投入为{d['effort']}。相似现象可能有不同根因，需核实版本、替代路径和适用边界。")]
    return "# "+d["name"]+" · 分析草稿\n\n本地模板 · 非承诺排期\n\n"+"\n\n".join(
        f"## {n}. {title}\n\n{text}" for n,(title,text) in enumerate(sections,1))


def preview_groups(items,old,rows):
    """预览只返回合格工单的标题和编号，不写入版本表。"""
    # 部分旧记录在二次脱敏前计算了语言。仅在预览中重检，不动原始分层。
    languages={i:language(re.sub(r"\[[^]\n]*已隐去\]","",r["body"])) for i,r in rows.items()}
    def member(i):
        r=rows[i]
        return dict(number=r["number"],language=languages[i],original=r["language"],title=r["title"])
    differences=[dict(member(i),product=r["product"]) for i,r in rows.items() if languages[i]!=r["language"]]
    prior={tuple(d["ids"]) for d in old}
    kept={tuple(d["ids"]) for d in items}
    groups=[]
    for d in items:
        ids=tuple(d["ids"])
        if len(ids)==1 and (not old or ids in prior):
            continue
        members=[member(i) for i in ids]
        groups.append(dict(product=rows[ids[0]]["product"],members=members,
                           mixed={"中文","英文"}<={m["language"] for m in members},
                           similarity=d["similarity"],changed=ids not in prior))
    groups.sort(key=lambda g:(not g["changed"],not g["mixed"],g["similarity"] is None))
    return dict(groups=len(items),singles=sum(len(d["ids"])==1 for d in items),
                changed=len(prior-kept),mixed=sum(g["mixed"] for g in groups),preview=groups,
                differences=differences)


def export(items,rows,rev,w,ids):
    if not isinstance(ids,list) or len(ids)!=len(set(ids)):
        raise ValueError("导出范围无效。")
    ranks={r["id"]:r for r in pr.rank(items,w)}
    out=io.StringIO(newline="")
    writer=csv.writer(out)
    writer.writerow("版本,需求编号,名称,产品,模块,痛点,期望,工单数,去重频次,证据,影响,影响来源,投入估计,方案,状态,全池排名,得分,评分因子,权重,工单来源,来源,口径,已用权重占比%,待补评分项,补齐情景最低分,补齐情景最高分,维度完整度%,有效评分项,排名性质,同维度排名".split(","))
    for i in ids:
        d=find(items,i)
        writer.writerow([core.csv_safe(v) for v in (rev,i,d["name"],d["product"],d["module"],d["pain"],
            d["expect"],d["count"],d["freq"],"\n".join(d["quotes"]),d["impact"],d["impact_source"],
            d["effort"],d["plan"],d["status"],ranks[i]["rank"],ranks[i]["points"],encode(d["signals"]),
            encode(w),"\n".join(rows[j]["url"] for j in d["ids"]),d["source"],"定额样本，不代表用户覆盖率或市场规模",
            ranks[i]["coverage"],"、".join(pr.NAMES[k] for k in ranks[i]["missing"]),
            ranks[i]["lower"],ranks[i]["upper"],ranks[i]["completeness"],
            "、".join(pr.NAMES[k] for k in ranks[i]["effective"]),
            "信息齐全" if ranks[i]["complete"] else "暂估",ranks[i]["within"])])
    return out.getvalue().encode("utf-8-sig")


def dispatch(db,b):
    op=b["op"]
    write=op in ("build","merge","split","weights","edit","restore")
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    head=latest(db)
    rev=b.get("rev",head)
    if type(rev) is not int or (write and (rev!=head or "rev" not in b)):
        raise ValueError("版本已更新，请刷新后再操作。")
    rows=cl.corpus(db)
    sig=cl.signature(rows)
    ready=db.execute("SELECT 1 FROM demand_revision WHERE rev=? AND signature=? AND dataset=?",
                     (rev,sig,DATA)).fetchone()
    v=load(db,rev,sig) if ready else None
    if op=="home":
        if rev!=head and not v:
            raise ValueError("版本不可用。")
        items=enrich(v["items"],rows) if v else []
        w=v["weights"] if v else pr.WEIGHTS
        return dict(rev=rev,head=head,threshold=v["threshold"] if v else .30,algorithm=v["algorithm"] if v else cl.ALGORITHM,
                    weights=w,default=pr.WEIGHTS,names=pr.NAMES,modules=MODULES,states=STATES,impacts=list(pr.IMPACT),
                    efforts=list(pr.EFFORT),total=len(rows),products=dict(Counter(r["product"] for r in rows.values())),
                    anchor=max((r["day"] for r in rows.values()),default=None),history=history(db,sig,head),
                    items=items,ranking=pr.rank(items,w))
    if op in ("preview","build"):
        if not rows:
            raise ValueError("目前没有可分析的公开样本。")
        t=b["threshold"]
        old=v["items"] if v else []
        items=build(rows,t,old)
        if op=="preview":
            return preview_groups(items,old,rows)
        return dict(rev=save(db,rows,items,t,v["weights"] if v else pr.WEIGHTS,"重新聚类" if head else "初次聚类",b["reason"],[]))
    if not v:
        raise ValueError("请按当前可用名单重新聚类。")
    if write:
        return dict(rev=change(db,b,rows,v))
    items=enrich(v["items"],rows)
    w=pr.weights(b.get("weights",v["weights"]))
    if op=="rank":
        return pr.rank(items,w)
    if op=="csv":
        return export(items,rows,rev,w,b["ids"])
    d=find(items,b["id"])
    if op=="report":
        return dict(text=report(d,rows))
    if op=="detail":
        scores=cl.similarities(rows)
        nearby=Counter()
        for (i,j),value in scores.items():
            if (i in d["ids"])!=(j in d["ids"]):
                other=j if i in d["ids"] else i
                nearby[other]=max(nearby[other],value)
        names={i:item["id"] for item in items for i in item["ids"]}
        return dict(members=[rows[i] for i in d["ids"]],sensitivity=pr.sensitivity(items,w,d["id"]),
                    nearby=[dict(id=names[i],number=rows[i]["number"],title=rows[i]["title"],score=s)
                            for i,s in nearby.most_common(5) if s>=.1],
                    history=[h for h in history(db,sig,rev) if set(h["affected"])&set(d["ids"])])
    raise ValueError("未知请求。")
