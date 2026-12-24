"""独立盲标。所有队列权限、修改历史与导出范围由服务端判定。"""
import csv
from collections import Counter
from datetime import datetime, timezone
import io
import json
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from openpyxl.styles import Font, PatternFill, Alignment

import core
from collectors.filters import VERSION as DATA
from rubric import VERSION, SPEC, DIMS, RULES, FLAGS, OPTIONS, markdown

DEV, TEST = "开发试标", "独立留出"
ACTOR = "local-01"
DONE = ("已提交","已确认")
FIELDS = {**DIMS, "summary":"核心问题摘要","expected":"用户期望",**FLAGS,
          "quote":"原文证据","start":"起点","end":"终点","notes":"备注与争议原因"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS annotation_spec(
 version TEXT PRIMARY KEY, content TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS annotation_plan(
 dataset TEXT PRIMARY KEY, spec TEXT NOT NULL REFERENCES annotation_spec,
 frozen_at TEXT, frozen_by TEXT, used_at TEXT, used_by TEXT);
CREATE TABLE IF NOT EXISTS annotation_event(
 issue_id INTEGER NOT NULL, dataset TEXT NOT NULL, cohort TEXT NOT NULL,
 spec TEXT NOT NULL REFERENCES annotation_spec, actor TEXT NOT NULL, rev INTEGER NOT NULL,
 action TEXT NOT NULL, status TEXT NOT NULL, payload TEXT NOT NULL, seconds INTEGER NOT NULL,
 created TEXT NOT NULL, PRIMARY KEY(issue_id,dataset,spec,actor,rev),
 FOREIGN KEY(issue_id,dataset) REFERENCES sample_candidate(issue_id,version));
CREATE TABLE IF NOT EXISTS annotation_block(
 issue_id INTEGER NOT NULL, dataset TEXT NOT NULL, paired INTEGER, reason TEXT NOT NULL,
 actor TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(issue_id,dataset),
 FOREIGN KEY(issue_id,dataset) REFERENCES sample_candidate(issue_id,version));
"""


def encode(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"))


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def initialize(db):
    for sql in SCHEMA.strip().split(";"):
        if sql.strip():
            db.execute(sql)
    db.execute("INSERT OR IGNORE INTO annotation_spec(version,content) VALUES(?,?)",(VERSION,encode(SPEC)))
    if db.execute("SELECT content FROM annotation_spec WHERE version=?",(VERSION,)).fetchone()[0]!=encode(SPEC):
        raise ValueError("同版本规范内容发生变化，请新建规范版本。")
    db.execute("INSERT OR IGNORE INTO annotation_plan(dataset,spec) VALUES(?,?)",(DATA,VERSION))
    active=plan(db)
    if active["spec"]!=VERSION:
        if active["frozen_at"]:
            raise ValueError("已冻结数据集禁止更改规范，请先恢复原规范。")
        raise ValueError("规范版本已变更，请先备份并运行 python -m annotation --activate。")


def plan(db):
    return dict(db.execute("SELECT * FROM annotation_plan WHERE dataset=?",(DATA,)).fetchone())


def gate(db,group,write=False):
    p=plan(db)
    if p["spec"]!=VERSION:
        raise ValueError("规范已切换，请重新启动工作台。")
    if group not in (DEV,TEST):
        raise ValueError("未知评测组")
    if group==TEST and not p["frozen_at"]:
        raise ValueError("留出队列已锁定，请先冻结规范。")
    if write and (p["used_at"] or group==DEV and p["frozen_at"]):
        raise ValueError("本阶段已封存，只能查阅。")


def roster(db):
    return [dict(r) for r in db.execute("""
        SELECT c.issue_id AS id,c.cohort AS team,f.product,g.language,
               COALESCE(e.rev,0) rev,COALESCE(e.seconds,0) seconds,e.created,
               CASE WHEN b.issue_id IS NOT NULL THEN '已隔离'
                    ELSE COALESCE(e.status,'未开始') END status,b.reason,b.paired
        FROM sample_candidate c JOIN feedback f USING(issue_id) JOIN github_issue g USING(issue_id)
        LEFT JOIN annotation_block b ON b.issue_id=c.issue_id AND b.dataset=c.version
        LEFT JOIN annotation_event e ON e.issue_id=c.issue_id AND e.dataset=c.version
              AND e.spec=? AND e.actor=? AND e.rev=(SELECT MAX(x.rev) FROM annotation_event x
                WHERE x.issue_id=c.issue_id AND x.dataset=c.version AND x.spec=e.spec AND x.actor=e.actor)
        WHERE c.version=? AND g.dataset=c.version AND f.split='业务' ORDER BY c.issue_id""",
        (VERSION,ACTOR,DATA))]


def current(db,i):
    return [dict(r) for r in db.execute("""SELECT rev,action,status,payload,seconds,created,actor,spec
        FROM annotation_event WHERE issue_id=? AND dataset=? AND spec=? AND actor=? ORDER BY rev DESC""",
        (i,DATA,VERSION,ACTOR))]


def find(db,i):
    n=core.issue_number(i)
    task=next((r for r in roster(db) if r["id"]==n),None)
    if not task:
        raise ValueError("工单不在本次候选中。")
    return task


def detail(db,i):
    r=find(db,i)
    gate(db,r["team"])
    if r["status"]=="已隔离":
        raise ValueError("工单已隔离。")
    r.update(db.execute("SELECT title,summary AS text,raw_text AS original FROM feedback WHERE issue_id=?",(r["id"],)).fetchone())
    r["history"]=current(db,r["id"])
    for h in r["history"]:
        h["payload"]=json.loads(h["payload"])
    return r


def quality(db,rows):
    complete=[r for r in rows if r["status"] in DONE]
    labels=[json.loads(current(db,r["id"])[0]["payload"]) for r in complete]
    counts={k:dict(Counter(p[k] for p in labels)) for k in DIMS}
    warnings=[]
    for k,dist in counts.items():
        for value,n in dist.items():
            if len(labels)>=5 and n/len(labels)>=.8:
                warnings.append(f"{DIMS[k]}「{value}」占 {n}/{len(labels)}，请检查样本构成及选择习惯。")
    return dict(total=len(rows),done=len(complete),distribution=counts,warnings=warnings,
                seconds=sum(r["seconds"] for r in rows),states=dict(Counter(r["status"] for r in rows)))


def overview(db):
    p=plan(db)
    rows=roster(db)
    groups={}
    for team in (DEV,TEST):
        part=[r for r in rows if r["team"]==team]
        lock=team==TEST and not p["frozen_at"]
        q=quality(db,part) if not lock else dict(total=len(part),done=0,states=dict(Counter(r["status"] for r in part)),warnings=[],seconds=0)
        groups[team]=dict(**q,locked=lock,rows=[] if lock else part)
    return dict(plan=p,groups=groups,actor=ACTOR,spec=SPEC)


def check(values,original,full):
    if not isinstance(values,dict) or set(values)-FIELDS.keys():
        raise ValueError("标注字段不合法。")
    v=dict(values)
    for k,x in v.items():
        if k in ("start","end"):
            if type(x) is not int:
                raise ValueError("证据位置必须为整数。")
        elif not isinstance(x,str) or len(x)>(2000 if k in ("quote","notes") else 500) or any(ord(c)<32 and c not in "\t\n\r" for c in x):
            raise ValueError(FIELDS[k]+"格式错误或超长。")
    for k,choices in {**OPTIONS,**{d:[x[0] for x in rules] for d,rules in RULES.items()}}.items():
        if v.get(k) and v[k] not in choices:
            raise ValueError(FIELDS[k]+"选项无效。")
    if full:
        missing=[FIELDS[k] for k in FIELDS if k not in ("notes","start","end") and not v.get(k,"").strip()]
        if missing:
            raise ValueError("请补充"+"、".join(missing))
        if v["multiple"]=="是" and not v.get("notes","").strip():
            raise ValueError("多问题请在备注中记录次问题。")
    if v.get("quote") or "start" in v or "end" in v:
        a,b=v.get("start",-1),v.get("end",-1)
        if not original or not 0<=a<b<=len(original) or original[a:b]!=v.get("quote") or not v["quote"].strip():
            raise ValueError("证据与脱敏原文或位置不符，请重新选取。")
    return v


def conflicts(v):
    alerts=[]
    if v.get("severity","").startswith("S0") and v.get("workaround")!="明确没有":
        alerts.append("S0 需要明确所有可行路径均已失败，请核实替代方案。")
    if v.get("kind") in ("使用咨询","新增功能需求") and v.get("severity","")[:2] in ("S0","S1"):
        alerts.append("咨询或新增需求被判为严重损害，请确认存在实际阻断证据。")
    return alerts


def transition(db,action):
    p=plan(db)
    group=DEV if action=="freeze" else TEST
    gate(db,group,True)
    rows=roster(db)
    if Counter(r["team"] for r in rows)!=Counter({DEV:20,TEST:80}):
        raise ValueError("候选分组与冻结方案不一致。")
    active=[r for r in rows if r["team"]==group and r["status"]!="已隔离"]
    if not active or any(r["status"] not in DONE for r in active):
        raise ValueError("请先完成本组全部有效标注和复核。")
    if action=="freeze":
        db.execute("UPDATE annotation_plan SET frozen_at=?,frozen_by=? WHERE dataset=?",(now(),ACTOR,DATA))
    elif p["frozen_at"]:
        db.execute("UPDATE annotation_plan SET used_at=?,used_by=? WHERE dataset=?",(now(),ACTOR,DATA))
    return plan(db)


def write(db,body):
    if not isinstance(body,dict) or body.get("spec")!=VERSION:
        raise ValueError("规范版本不匹配，请刷新。")
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    action=body["action"]
    if action in ("freeze","used"):
        if body.get("confirm") is not True:
            raise ValueError("需要明确确认阶段切换。")
        return transition(db,action)
    r=detail(db,body["id"])
    gate(db,r["team"],True)
    if body.get("team")!=r["team"] or type(body.get("rev")) is not int or body["rev"]!=r["rev"]:
        raise ValueError("队列或版本已变化，可能存在重复提交，请刷新。")
    if action=="block":
        reason=core.note(body.get("reason"))
        other=body.get("paired")
        ids=[r["id"]]
        if other:
            pair=find(db,other)
            if pair["team"]==r["team"] or pair["status"]=="已隔离":
                raise ValueError("请核实跨组关联编号。")
            ids.append(pair["id"])
        for i in ids:
            db.execute("INSERT INTO annotation_block VALUES(?,?,?,?,?,?)",
                       (i,DATA,sum(ids)-i if len(ids)==2 else None,reason,ACTOR,now()))
        return {"blocked":ids}
    states={"draft":"草稿","submit":"已提交","review":"待复核","skip":"已跳过","confirm":"已确认"}
    if action not in states:
        raise ValueError("操作无效。")
    prior=r["status"]
    if prior in DONE and action=="skip":
        raise ValueError("已完成的工单不能跳过。")
    if action=="confirm" and prior!="待复核":
        raise ValueError("仅允许确认待复核项。")
    if prior=="待复核" and action in ("submit","skip"):
        raise ValueError("请使用复核确认。")
    status=states[action]
    if action=="draft" and prior=="待复核":
        status="待复核"
    full=action in ("submit","confirm")
    if full and (not (r["original"] or "").strip() or not (r["text"] or "").strip()):
        raise ValueError("正文为空，请标记待复核。")
    v=check(body["values"],r["original"],full)
    if full and v["uncertain"]=="是":
        raise ValueError("存在未核实信息，请标记待复核。")
    if status=="待复核" and action!="draft" and not v.get("notes","").strip():
        raise ValueError("请填写待复核原因。")
    alerts=conflicts(v)
    if full and alerts and body.get("ack") is not True:
        raise ValueError(" ".join(alerts)+" 请明确确认或修正。")
    if full and prior in DONE and v==r["history"][0]["payload"]:
        raise ValueError("此内容已经提交。")
    elapsed=body.get("elapsed",0)
    if type(elapsed) is not int or not 0<=elapsed<=86400:
        raise ValueError("耗时无效。")
    db.execute("INSERT INTO annotation_event VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (r["id"],DATA,r["team"],VERSION,ACTOR,r["rev"]+1,action,status,encode(v),r["seconds"]+elapsed,now()))
    return dict(rev=r["rev"]+1,status=status,seconds=r["seconds"]+elapsed,alerts=alerts)


def export(db,group,kind):
    if kind=="guide":
        return markdown().encode("utf8"),"text/markdown","InsightFlow-rules-"+VERSION+".md"
    gate(db,group)
    p=plan(db)
    rows=[r for r in roster(db) if r["team"]==group]
    name="InsightFlow-"+("dev" if group==DEV else "holdout")+"-"+VERSION
    if kind=="quality":
        q=quality(db,rows)
        lines=["# "+group+"标注质量报告",DATA+"　规范 "+VERSION,
               f"已完成 {q['done']} / {len(rows)}，累计前台操作 {q['seconds']} 秒。待复核 {q['states'].get('待复核',0)} 条。",
               "各状态 "+encode(q["states"]),"下列占比以已提交及复核确认的有效样本为分母。至少 5 条时单类达到 80% 提醒复查。"]
        for k,counts in q["distribution"].items():
            lines.append("## "+DIMS[k])
            lines.extend(f"- {label}　{n}/{q['done']}" for label,n in counts.items())
        lines+=q["warnings"]+["单人标注，未计算多人一致性。隔离项不参与模型文件或参考答案导出。"]
        return "\n\n".join(lines).encode("utf8"),"text/markdown",name+"-quality.md"
    if kind not in ("csv","xlsx","reference","input","pending"):
        raise ValueError("未知导出格式。")
    todo=kind=="pending"
    records=[]
    for r in rows:
        if r["status"] not in (("待复核","已隔离") if todo else DONE):
            continue
        item={"id":r["id"],"dataset":DATA,"team":group,"spec":VERSION,"status":r["status"]}
        if r["status"]=="已隔离":
            item.update(notes=r["reason"],paired=r["paired"])
        else:
            d=detail(db,r["id"])
            if kind=="input":
                records.append(dict(id=r["id"],title=d["title"],text=d["text"]))
                continue
            h=d["history"][0]
            item.update(actor=h["actor"],revision=h["rev"],updated=h["created"],seconds=h["seconds"],**h["payload"])
            if kind=="reference":
                item.update(title=d["title"],text=d["text"],original=d["original"])
        records.append(item)
    if kind in ("input","reference"):
        data=records if kind=="input" else dict(dataset=DATA,spec=VERSION,team=group,
                frozen_at=p["frozen_at"],used_at=p["used_at"],records=records)
        return encode(data).encode("utf8"),"application/json",name+"-"+kind+".json"
    cols=dict(id="内部编号",dataset="数据集",team="分组",spec="规范版本",status="状态",
              actor="标注员",revision="修订号",updated="标注时间",seconds="累计秒数",**FIELDS)
    if todo:
        cols["paired"]="关联编号"
    table=[list(cols.values())]+[[r.get(k,"") for k in cols] for r in records]
    if kind=="xlsx":
        book=Workbook()
        ws=book.active
        ws.title=group
        for line in table:
            ws.append(line)
        for row in ws:
            for cell in row:
                if isinstance(cell.value,str):
                    cell.data_type="s"
                cell.alignment=Alignment(wrap_text=True,vertical="top")
                if cell.row==1:
                    cell.fill=PatternFill("solid",fgColor="14665C")
                    cell.font=Font(bold=True,color="FFFFFF")
        for j,k in enumerate(cols,1):
            ws.column_dimensions[get_column_letter(j)].width=44 if k in ("summary","expected","quote","notes") else 24
        ws.freeze_panes="B2"
        ws.auto_filter.ref=ws.dimensions
        buf=io.BytesIO()
        book.save(buf)
        return buf.getvalue(),"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",name+".xlsx"
    buf=io.StringIO(newline="")
    csv.writer(buf).writerows([[core.csv_safe(x) for x in row] for row in table])
    return buf.getvalue().encode("utf-8-sig"),"text/csv",name+("-pending" if todo else "")+".csv"

def activate(db):
    """显式启用新版，保留旧版全部记录，绝不迁移参考答案。"""
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    if plan(db)["frozen_at"]:
        raise ValueError("留出已开启，禁止切换规范。")
    if db.execute("SELECT 1 FROM annotation_spec WHERE version=?",(VERSION,)).fetchone():
        raise ValueError("请使用尚未启用的新版本号。")
    db.execute("INSERT INTO annotation_spec(version,content) VALUES(?,?)",(VERSION,encode(SPEC)))
    db.execute("UPDATE annotation_plan SET spec=? WHERE dataset=?",(VERSION,DATA))


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="开发阶段启用新版规范，旧版标注独立保留。")
    parser.add_argument("--activate",action="store_true",required=True)
    parser.parse_args()
    with core.connect() as connection:
        activate(connection)
    print("已启用规范",VERSION)
