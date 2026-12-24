"""按准入名单和请求指纹读取真实 V2 记录。复制仅限同产品且标题、正文、原文均相同。"""
import json
from collections import Counter
import annotation as a
import clustering as cl
import demand
import lab
import preflight as pf

SOURCE="DeepSeek Flash · V2"
REUSED=SOURCE+" · 同文复用"
FAILED="分类失败 · 待复核"


def index(db,rows):
    groups=pf.groups(db)
    results={}
    errors={}
    for rid, in db.execute("""SELECT id FROM lab_run WHERE mode='live' AND prompt='V2' AND dataset=? AND spec=?
                ORDER BY id""",(a.DATA,lab.VERSION)):
        run=lab.getrun(db,rid)
        c=run["config"]
        if c["model"]!="deepseek-flash" or run["instructions"]!=lab.prompt("V2"):
            continue
        allowed=set(groups[c.get("scope","dev")])
        for call in lab.calls(db,rid):
            i=call["issue"]
            if i not in allowed or i not in rows or i in results:
                continue
            r=rows[i]
            row=dict(id=i,title=r["title"],text=r["body"],original=r["raw"])
            if lab.request_hash(lab.request(row,c,run["instructions"]))!=run["tasks"].get(str(i)):
                continue
            if call["status"]=="失败" or (call["status"]=="请求中" and call["attempt"]>c["retries"]
                    and db.execute("SELECT unixepoch('now')-unixepoch(?)>90",(call["created"],)).fetchone()[0]):
                errors[i]=call["error"]
            if call["status"]=="通过" and call["result"]:
                value=json.loads(call["result"])
                if lab.exact(value["quote"],row):
                    results[i]=(SOURCE,dict(value,run=rid))
    duplicates={}
    for i in groups["bulk"]:
        if i in rows:
            r=rows[i]
            key=(r["product"],r["title"],r["body"],r["raw"])
            if i in results:
                duplicates[key]=i
    for i in groups["bulk"]:
        if i not in rows or i in results or i in errors:
            continue
        r=rows[i]
        origin=duplicates.get((r["product"],r["title"],r["body"],r["raw"]))
        if origin:
            results[i]=(REUSED,dict(results[origin][1],id=i,reused_from=origin))
    for i in errors:
        results.setdefault(i,(FAILED,{}))
    return results


def sync(db):
    """显式生成新需求快照，保留人工编辑与历史版本。"""
    db.execute("BEGIN IMMEDIATE")
    rows=cl.corpus(db)
    head=demand.latest(db)
    snap=demand.load(db,head,cl.signature(rows))
    mapped=index(db,rows)
    changed=[]
    for d in snap["items"]:
        values=[mapped.get(i,("",{}))[1] for i in d["ids"]]
        levels=[v["severity"][:2] for v in values if v and v["severity"].startswith("S")]
        original=a.encode(d)
        if levels and d["impact_source"] in ("未知",SOURCE) and not d["checked"]:
            d.update(impact=min(levels),impact_source=SOURCE)
        for pos,v in enumerate(values):
            if v and not d["quotes"][pos] and not d["checked"]:
                d["quotes"][pos]=v["quote"]
        if d["source"].startswith("规则") and all(values) and not d["checked"]:
            common=Counter(v["module"] for v in values)
            if len(common)==1:
                d["module"]=values[0]["module"]
                d["plan"]="建议"+demand.SUGGESTIONS[demand.MODULES.index(d["module"])]
            if len(values)==1:
                v=values[0]
                d.update(name=v["summary"],pain=v["summary"],expect=v["expected"],quotes=[v["quote"]],
                         source=mapped[d["ids"][0]][0]+" · 待核实")
        if original!=a.encode(d):
            changed.append(d["id"])
    if not changed:
        return head
    return demand.save(db,rows,snap["items"],snap["threshold"],snap["weights"],"V2 预测补充",
                       "同组采用最严重的已知模型影响，原人工和已核实内容保留。",changed)


if __name__=="__main__":
    import core
    with core.connect() as db:
        print("需求版本",sync(db))
