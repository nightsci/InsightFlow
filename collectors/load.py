"""复用 v0.2 的逐行校验、去重、批次持久化与事务。默认只在临时库验收。"""
import argparse
from collections import defaultdict,Counter
import json
from pathlib import Path
import sqlite3
from contextlib import closing
from tempfile import TemporaryDirectory

import core
import imports
from feedback_files import LABELS
from .audit import draw
from .dataset_builder import SEED, fingerprint, key, legacy_rows, exclusion
from .filters import VERSION, PRODUCTS
from .github_collector import HOME, log, now, save


def channel(r):
    return r["source"]+" · "+r["repo"]


def values(r):
    return [r["external_id"],r["feedback_text"],channel(r),r["created_at"][:10],
            r["product"],r["title"],r["source_url"]]


def load_rows(db,rows,groups):
    legacy={"langgenius/dify#"+x["issue_id"] for x in legacy_rows()}
    unique=set()
    by_repo=defaultdict(list)
    for r in rows:
        k=key(r)
        if k in legacy or k in unique:
            raise ValueError(f"内置或重复编号 {k}")
        if (r["product"]!=PRODUCTS[r["repo"]] or r["dataset"]!=VERSION or
            r["source_url"]!=f"https://github.com/{r['repo']}/issues/{int(r['external_id'])}" or exclusion(r)):
            raise ValueError(f"来源或数据质量异常 {k}")
        unique.add(k)
        by_repo[r["repo"]].append(r)
    if not groups.keys()<=unique:
        raise ValueError("候选集含未知编号")
    batches={}
    with imports.atomic(db):
        for repo,items in by_repo.items():
            pending=[]
            for r in items:
                old=db.execute("""SELECT f.issue_id,f.summary,f.title,f.source,f.raw_text,g.dataset,g.collected_utc
                    FROM github_issue g JOIN feedback f USING(issue_id)
                    WHERE repo=? AND number=?""",(repo,r["external_id"])).fetchone()
                if old:
                    if (old["summary"],old["title"],old["source"],old["raw_text"],old["dataset"])!=(
                            r["feedback_text"],r["title"],r["source_url"],r["raw_text"],VERSION):
                        raise ValueError("已入库内容发生变化，须人工复核 "+key(r))
                    if r["collected_at"]>old["collected_utc"]:
                        db.execute("""UPDATE github_issue SET updated_utc=?,collected_utc=?,issue_state=?,
                            labels_json=?,comments=? WHERE issue_id=?""",
                            (r["updated_at"],r["collected_at"],r["state"],imports.encode(r["labels"]),
                             r["comments"],old["issue_id"]))
                    continue
                pending.append(r)
            if not pending:
                continue
            records=[(i,values(r),[]) for i,r in enumerate(pending,2)]
            details,counts,q=imports.classify(db,records,{k:i for i,k in enumerate(LABELS)})
            if counts["success"]!=len(pending):
                raise ValueError("导入校验未通过 "+str([(d["line"],d["notes"]) for d in details if d["outcome"]!="success"][:5]))
            for d,r in zip(details,pending):
                d["raw"]["feedback_text"]=r["raw_text"]
                if d["row"]["feedback_text"]!=r["feedback_text"]:
                    raise ValueError("正文与预览不一致 "+key(r))
            ticket="public:"+fingerprint(imports.encode(pending))
            batch=imports.persist(db,ticket,pending[0]["product"]+"-v1.0.csv",VERSION,details,counts,q)
            batches[repo]=dict(id=batch,count=len(pending))
            ids={r["external_id"]:r["issue_id"] for r in db.execute(
                "SELECT external_id,issue_id FROM feedback WHERE batch_id=?",(batch,))}
            for r in pending:
                internal=ids[r["external_id"]]
                db.execute("""INSERT INTO github_issue
                    (issue_id,repo,number,dataset,created_utc,updated_utc,collected_utc,issue_state,
                    labels_json,comments,language,is_long,is_short,redacted)
                    VALUES(:id,:repo,:external_id,:dataset,:created_at,:updated_at,:collected_at,:state,
                    :labels_json,:comments,:language,:is_long,:is_short,:redacted)""",
                    dict(r,id=internal,labels_json=imports.encode(r["labels"])))
                if key(r) in groups:
                    db.execute("INSERT INTO sample_candidate VALUES(?,?,?,?)",(internal,VERSION,groups[key(r)],SEED))
    return batches


def verify(db,rows,groups):
    actual={r["repo"]+"#"+str(r["number"]):r for r in db.execute("""
        SELECT g.*,f.summary,f.split,f.raw_text,f.source,c.cohort FROM github_issue g
        JOIN feedback f USING(issue_id) LEFT JOIN sample_candidate c
        ON c.issue_id=g.issue_id AND c.version=g.dataset""")}
    for r in rows:
        a=actual[key(r)]
        if (a["summary"],a["raw_text"],a["source"],a["split"],a["cohort"])!=(
            r["feedback_text"],r["raw_text"],r["source_url"],"业务",groups.get(key(r))):
            raise ValueError("回读不一致 "+key(r))
        if (a["issue_state"],a["comments"],json.loads(a["labels_json"]),a["updated_utc"],
            a["created_utc"],a["language"])!=(r["state"],r["comments"],r["labels"],r["updated_at"],
            r["created_at"],r["language"]):
            raise ValueError("元数据不一致，拒绝覆盖较新记录 "+key(r))
    if db.execute("PRAGMA foreign_key_check").fetchall() or db.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
        raise ValueError("数据库完整性异常")


def backup(path,folder):
    dest=folder/("before-public-"+now().replace(":","")+".sqlite3")
    dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.exists():
        raise FileExistsError(dest)
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as src,closing(sqlite3.connect(dest)) as dst:
        src.backup(dst)
        if list(src.iterdump())!=list(dst.iterdump()) or dst.execute("pragma integrity_check").fetchone()[0]!="ok":
            raise ValueError("备份不一致")
    return dest


def run(folder=HOME,apply=False):
    rows=json.loads((folder/"脱敏反馈.json").read_text("utf8"))
    groups=json.loads((folder/"候选划分.json").read_text("utf8"))["groups"]
    if not rows:
        raise ValueError("文件没有可导入数据")
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/"check.db"
        with core.connect(path) as db:
            core.initialize(db)
            batches=load_rows(db,rows,groups)
            verify(db,rows,groups)
        with core.connect(path) as db:
            core.initialize(db)
            if load_rows(db,rows,groups):
                raise ValueError("二次执行产生了重复批次")
            verify(db,rows,groups)
            if len(core.rows(db))!=30+len(rows) or db.execute("SELECT COUNT(*) FROM review").fetchone()[0]:
                raise ValueError("数据隔离断言失败")
            log(folder,f"临时库导入、重启回读、重复导入及隔离通过 {batches}，候选 {dict(Counter(groups.values()))}")
    if not apply:
        return
    audit=json.loads((folder/"抽查结果.json").read_text("utf8"))
    if len(draw(rows))<20 or any(not audit.get(key(r),{}).get("pass") or
            audit[key(r)]["digest"]!=fingerprint(json.dumps(r,sort_keys=True)) for r in draw(rows)):
        raise ValueError("独立来源抽查未通过或文件发生变化")
    if not core.DATABASE.exists():
        raise FileNotFoundError("请先启动一次本地工作台以初始化数据库")
    dest=backup(core.DATABASE,core.DATABASE.parent/"backups")
    log(folder,f"已核验正式库备份 {dest.name}")
    with core.connect() as db:
        core.initialize(db)
        result=load_rows(db,rows,groups)
        verify(db,rows,groups)
    log(folder,f"正式库新增批次 {result}")
    if result:
        save(folder/"正式导入.json",dict(backup=dest.name,batches=result,loaded=now()))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply",action="store_true",help="临时库和来源回查通过后备份并写入正式库")
    parser.add_argument("--folder",type=Path,default=HOME)
    a=parser.parse_args()
    run(a.folder,a.apply)
