"""按来源去重，预览与提交共用判定规则。预览保存在浏览器，服务端不落临时文件。"""
from collections import Counter
from contextlib import contextmanager
import csv
import hmac
import io
import json
import secrets

import core
from feedback_files import LABELS, clean, match, parse

OUTCOMES = {"success": "成功", "skipped": "重复跳过", "conflicts": "冲突待核实", "invalid": "无效"}
MISSING = ("feedback_text", "external_id", "source", "feedback_date")


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def classify(db, records, mapping, retain=False):
    cols = [i for i in mapping.values() if i is not None]
    if mapping.get("feedback_text") is None:
        raise ValueError("请先指定反馈内容列。")
    if not set(mapping) <= LABELS.keys() or len(cols) != len(set(cols)):
        raise ValueError("同一列不能映射到多个字段。")
    by_key, anonymous, by_text = {}, {}, {}
    for r in db.execute("""SELECT issue_id,channel,external_id,summary,raw_text,opened_date,product,title,source
                           FROM feedback WHERE split='业务'"""):
        ref = f"库内 #{r['issue_id']}"
        by_text.setdefault(r["summary"], ref)
        if r["external_id"]:
            by_key[r["channel"], r["external_id"]] = r["summary"], ref
        else:
            anonymous[tuple(r[k] or "" for k in ("channel","raw_text","opened_date","product","title","source"))] = ref

    counts = dict.fromkeys(OUTCOMES, 0)
    reasons, sources = Counter(), Counter()
    missing = dict.fromkeys(MISSING, 0)
    details = []
    for line, values, problems in records:
        raw = {k: values[i] if (i := mapping.get(k)) is not None and i < len(values) else "" for k in LABELS}
        row, errors = clean(raw)
        errors = problems + errors
        warnings = []
        for k in missing:
            if not raw[k].strip():
                missing[k] += 1
                if k != "feedback_text":
                    warnings.append(LABELS[k] + "缺失")
        src, ext, text = row["source"], row["external_id"], row["feedback_text"]
        key = (src, ext)
        anon = (src, raw["feedback_text"], row["feedback_date"], row["product"], row["title"], row["source_url"])
        outcome, candidate, uncertain = "success", False, False
        location = f"本批第 {line} 行"
        if errors:
            outcome = "invalid"
        elif ext and key in by_key:
            other, ref = by_key[key]
            # 公开 CSV 会在潜在公式前加单引号。只与已知原文的安全导出值比较，不执行或反转公式。
            same = other == text or (src.startswith("GitHub公开Issue · ") and core.csv_safe(other) == text)
            outcome = "skipped" if same else "conflicts"
            errors.append(("同来源同编号，内容相同" if same else "同来源同编号，内容不同") + " · " + ref)
        elif not ext and anon in anonymous:
            uncertain = not any(anon[2:])
            if uncertain and retain:
                warnings.append("无编号疑似重复，已选择保留")
            else:
                outcome = "skipped"
                errors.append(("无编号，仅来源与内容相同，请核查" if uncertain else "无编号，可用字段相同") + " · " + anonymous[anon])
        if outcome == "success":
            if text in by_text:
                candidate = True
                warnings.append("内容重复候选 · " + by_text[text])
            by_text.setdefault(text, location)
            if ext:
                by_key[key] = text, location
            else:
                anonymous[anon] = location
            sources[src] += 1
        counts[outcome] += 1
        notes = errors + warnings
        reasons.update(x.split(" · ")[0] for x in notes)
        details.append(dict(line=line, row=row, raw=raw, outcome=outcome,
                            candidate=candidate, uncertain=uncertain, notes=notes,
                            original=values if problems else None))
    counts.update(total=len(details), candidates=sum(x["candidate"] for x in details))
    quality = dict(missing=missing, sources=dict(sources), reasons=dict(reasons),
                   uncertain=sum(x["uncertain"] for x in details))
    return details, counts, quality


def persist(db, ticket, filename, sheet, details, counts, quality):
    status = "全部导入" if counts["success"] == counts["total"] else (
        "全部重复" if counts["skipped"] == counts["total"] else
        "部分导入" if counts["success"] else "未新增")
    batch = db.execute("""INSERT INTO import_batch
        (confirmation,filename,sheet,total,success,skipped,conflicts,invalid,candidates,status,quality)
        VALUES(:ticket,:filename,:sheet,:total,:success,:skipped,:conflicts,:invalid,:candidates,:status,:quality)""",
        dict(counts,ticket=ticket,filename=filename,sheet=sheet,status=status,quality=encode(quality))).lastrowid
    for d in details:
        if d["outcome"] == "success":
            r = d["row"]
            db.execute("""INSERT INTO feedback
                (split,external_id,channel,summary,raw_text,opened_date,product,title,source,batch_id,
                 created_at,candidate,original_line)
                VALUES('业务',NULLIF(:external_id,''),:source,:feedback_text,:raw,:feedback_date,:product,
                       :title,:source_url,:batch,CURRENT_TIMESTAMP,:candidate,:line)""",
                dict(r,raw=d["raw"]["feedback_text"],batch=batch,candidate=d["candidate"],line=d["line"]))
        if d["notes"]:
            db.execute("INSERT INTO import_exception VALUES(?,?,?,?,?)",
                       (batch,d["line"],OUTCOMES[d["outcome"]],"；".join(d["notes"]),
                        encode(dict(d["raw"], original=d["original"]))))
    return batch


@contextmanager
def atomic(db):
    # 写锁覆盖复查和写入，两个请求不能同时通过相同的重复检查。
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    db.execute("SAVEPOINT import_feedback")
    try:
        yield
    except Exception:
        db.execute("ROLLBACK TO import_feedback")
        raise
    finally:
        db.execute("RELEASE import_feedback")


def process(db, action, filename, data, options, secret):
    """只信任当前请求重新解析的结果。票据绑定文件、映射和逐行判定。"""
    index = options.get("sheet", 0)
    names, headers, records = parse(filename, data, index)
    if not records:
        if names and action == "parse":
            return dict(sheets=names, headers=headers, mapping=match(headers), total=0)
        raise ValueError("只有表头，没有可导入的记录。")
    if action == "parse":
        return dict(sheets=names, headers=headers, mapping=match(headers), total=len(records))
    mapping = options.get("mapping", match(headers))
    if not isinstance(mapping, dict) or any(i is not None and (type(i) is not int or not 0 <= i < len(headers))
                                           for i in mapping.values()):
        raise ValueError("无效的字段映射。")
    retain = options.get("retain") is True
    sheet = names[index] if names else ""
    signature = hmac.new(secret.encode(), data, "sha256")
    signature.update(encode([filename,index,mapping,retain]).encode())
    if action == "preview":
        details, counts, quality = classify(db, records, mapping, retain)
        nonce = secrets.token_hex(16)
        signature.update(nonce.encode())
        signature.update(encode(details).encode())
        preview = [dict(line=x["line"], **x["row"], result=OUTCOMES[x["outcome"]],
                        notes=x["notes"]) for x in details[:20]]
        issues = [dict(line=x["line"],result=OUTCOMES[x["outcome"]],notes=x["notes"])
                  for x in details if x["notes"]]
        return dict(counts=counts,quality=quality,preview=preview,issues=issues,
                    ticket=nonce+signature.hexdigest())
    ticket = options.get("ticket")
    if action != "confirm" or not isinstance(ticket,str) or len(ticket)!=96 or not ticket.isascii():
        raise ValueError("请先预览，再确认导入。")
    with atomic(db):
        previous = db.execute("SELECT id FROM import_batch WHERE confirmation=?", (ticket,)).fetchone()
        if previous:
            return dict(batch=previous[0], repeated=True)
        details, counts, quality = classify(db, records, mapping, retain)
        signature.update(ticket[:32].encode())
        signature.update(encode(details).encode())
        if not hmac.compare_digest(signature.hexdigest(),ticket[32:]):
            raise ValueError("文件、字段或库内数据已变化，请重新预览。")
        batch = persist(db,ticket,filename,sheet,details,counts,quality)
        return dict(batch=batch, repeated=False)


def exceptions(db, batch):
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(["原文件行号","结果","原因",*LABELS.values(),"异常列原始数组"])
    for r in db.execute("""SELECT * FROM import_exception e WHERE batch_id=? AND NOT EXISTS (
            SELECT 1 FROM sample_candidate c JOIN feedback f USING(issue_id)
            WHERE c.cohort='独立留出' AND f.batch_id=e.batch_id AND f.original_line=e.line)
            ORDER BY line""",(batch,)):
        raw = json.loads(r["original"])
        writer.writerow([r["line"],r["outcome"],core.csv_safe(r["reason"]),
                         *[core.csv_safe(raw[k]) for k in LABELS],
                         encode(raw["original"]) if raw["original"] else ""])
    return buf.getvalue().encode("utf-8-sig")


def manage(db, params):
    predicates, args = [], []
    for key, expr in (("product","product=?"),("language","g.language=?"),("state","g.issue_state=?"),
                      ("cohort","c.cohort=?"),("dataset","g.dataset=?"),("source","channel=?"),("split","split=?"),("batch","batch_id=?"),
                      ("start","opened_date>=?"),("end","opened_date<>'' AND opened_date<=?")):
        if params.get(key):
            predicates.append(expr)
            args.append(params[key])
    if params.get("start") and params.get("end") and params["start"] > params["end"]:
        raise ValueError("开始日期不能晚于结束日期。")
    if params.get("status"):
        predicates.append({"已标注":"stage IS NOT NULL", "待标注":"stage IS NULL AND split<>'演示'",
                           "演示":"split='演示'"}[params["status"]])
    keyword = params.get("q","").strip()
    if keyword:
        predicates.append("COALESCE(c.cohort,'')<>'独立留出'")
        fields = ["summary","title","external_id","product","CAST(f.issue_id AS TEXT)"]
        predicates.append("("+" OR ".join("instr(lower("+col+"),lower(?))" for col in fields)+")")
        args.extend([keyword]*len(fields))
    size = int(params.get("size",10))
    if size not in (10,20,50):
        raise ValueError("每页可展示 10、20 或 50 条。")
    join = """ FROM feedback f LEFT JOIN review USING(issue_id)
               LEFT JOIN github_issue g USING(issue_id)
               LEFT JOIN sample_candidate c ON c.issue_id=f.issue_id AND c.version=g.dataset"""
    where = " WHERE " + " AND ".join(predicates) if predicates else ""
    total = db.execute("SELECT COUNT(*)"+join+where,args).fetchone()[0]
    page = max(1,min(int(params.get("page",1)),(total+size-1)//size))
    result = db.execute("""SELECT f.issue_id,external_id,channel,opened_date,split,
                       CASE WHEN c.cohort='独立留出' THEN NULL ELSE summary END summary,
                       CASE WHEN c.cohort='独立留出' THEN NULL ELSE raw_text END raw_text,source,
                       CASE WHEN c.cohort='独立留出' THEN NULL ELSE title END title,product,batch_id,candidate,stage,original_line,created_at,
                       g.dataset,g.issue_state,g.language,g.repo,g.collected_utc,g.updated_utc,
                       g.created_utc,g.is_long,g.is_short,g.redacted,c.cohort""" + join + where +
                       " ORDER BY batch_id IS NULL,batch_id DESC,seed_order,f.issue_id LIMIT ? OFFSET ?",
                       (*args,size,(page-1)*size))
    overview = dict(db.execute("""SELECT COUNT(*) total, COUNT(stage) marked,
                    COUNT(CASE WHEN split='业务' THEN 1 END) business,
                    COUNT(CASE WHEN split<>'演示' AND stage IS NULL THEN 1 END) pending"""+join).fetchone())
    batches = [dict(r) for r in db.execute("""SELECT id,filename,created_at,sheet,total,success,skipped,
                  conflicts,invalid,candidates,status FROM import_batch ORDER BY id DESC""")]
    sources = [dict(r) for r in db.execute("""SELECT channel,COUNT(*) n FROM feedback
                  GROUP BY channel ORDER BY n DESC,channel""")]
    public = [dict(r) for r in db.execute("""SELECT product, dataset, issue_state, language, cohort,
               COUNT(*) AS n FROM github_issue g JOIN feedback USING(issue_id)
               LEFT JOIN sample_candidate c ON c.issue_id=g.issue_id AND c.version=g.dataset
               GROUP BY product,dataset,issue_state,language,cohort""")]
    products=[r[0] for r in db.execute("SELECT DISTINCT product FROM feedback WHERE product<>'' ORDER BY product")]
    visible=[]
    result=list(result)
    if any(x["repo"] and x["cohort"]!="独立留出" for x in result):
        import analytics
        import predictions
        import lab
        dev=lab.dev(db)
        mapping=predictions.index(db,predictions.cl.corpus(db))
    for x in result:
        if x["cohort"]=="独立留出":
            visible.append(dict(split="业务",cohort="独立留出",protected=True,product=x["product"],
                                language=x["language"],batch_id=x["batch_id"]))
        else:
            r=dict(x)
            if x["repo"]:
                i=x["issue_id"]
                source,v=analytics.labels(db,i,dev,mapping)
                r["classification"]=source
                if i not in dev or lab.access(db,i)["exposed"]:
                    r["model_info"]={k:v.get(k) for k in ("kind","module","severity","mood","quote","uncertain","reason","run","reused_from")}
            visible.append(r)
    return dict(products=products,public=public,rows=visible,total=total,page=page,overview=overview,
                sources=sources,batches=batches)


def report(db, batch):
    row = db.execute("SELECT quality FROM import_batch WHERE id=?", (batch,)).fetchone()
    if not row:
        raise ValueError("找不到该批次。")
    return dict(quality=json.loads(row[0]),issues=[dict(r) for r in db.execute(
        "SELECT line,outcome,reason FROM import_exception WHERE batch_id=? ORDER BY line",(batch,))])
