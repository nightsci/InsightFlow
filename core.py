"""反馈、人工标注、规则基线、SQL 和评测。"""
import csv
import io
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATABASE = ROOT / "local" / "feedback.sqlite3"
EXAMPLES = json.loads((ROOT / "data/examples.json").read_text(encoding="utf-8"))
QUERY = (ROOT / "analysis.sql").read_text(encoding="utf-8")
PUBLIC_SQL = (ROOT / "public_analysis.sql").read_text(encoding="utf-8").split(";")[0]
STAGES = {
    "导入与解析": "文件获取、清洗、分段、建立索引",
    "配置与管理": "资源绑定、可用性、版本迁移与设置",
    "检索与排序": "查询执行、过滤、匹配和排序",
    "界面与交互": "按钮、显示、提示与操作体验",
    "其他": "有明确证据，但不属于前四项",
    "待核实": "信息不足，不能确定问题环节",
}
IMPACTS = {
    "任务受阻": "这次关键操作无法完成，或返回误导性的成功结果",
    "部分受损": "仍有可用结果，但信息缺失或部分功能不可用",
    "轻微不便": "操作或理解成本增加，主要结果未受影响",
    "待核实": "未说明实际影响，包括没有影响证据的功能建议",
}
GROUPS = ("试标", "留出")
BUSINESS = '业务'
LABEL_GROUPS = (*GROUPS, BUSINESS)
SCHEMA = """
CREATE TABLE IF NOT EXISTS feedback(
    issue_id INTEGER PRIMARY KEY, opened_date TEXT, split TEXT, summary TEXT, source TEXT
);
CREATE TABLE IF NOT EXISTS review(
    issue_id INTEGER PRIMARY KEY REFERENCES feedback,
    stage TEXT NOT NULL, impact TEXT NOT NULL, reason TEXT NOT NULL,
    updated TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS prediction(
    issue_id INTEGER REFERENCES feedback, version TEXT, stage TEXT, impact TEXT,
    evidence TEXT, follow_up TEXT, model TEXT, tokens INTEGER, elapsed_ms INTEGER,
    prompt_id TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(issue_id, version)
);
CREATE TABLE IF NOT EXISTS decision(
    slot INTEGER PRIMARY KEY CHECK (slot=1), issue_id INTEGER REFERENCES feedback,
    why TEXT, plan TEXT, check_result TEXT, updated TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

@contextmanager
def connect(path=None):
    p = Path(path or DATABASE)
    p.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(p, timeout=8)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(db):
    """在同一事务中为 v0.1 旧库补列、索引及批次表，不重建用户表。"""
    if db.execute("PRAGMA user_version").fetchone()[0] > 2:
        raise ValueError("数据库版本较新，请使用对应版本的工作台。")
    db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA + """
    CREATE TABLE IF NOT EXISTS github_issue(
        issue_id INTEGER PRIMARY KEY REFERENCES feedback,
        repo TEXT NOT NULL, number INTEGER NOT NULL, dataset TEXT NOT NULL,
        created_utc TEXT NOT NULL, updated_utc TEXT NOT NULL, collected_utc TEXT NOT NULL,
        issue_state TEXT NOT NULL CHECK(issue_state IN ('open','closed')),
        labels_json TEXT NOT NULL, comments INTEGER NOT NULL CHECK(comments>=0),
        language TEXT NOT NULL, is_long INTEGER NOT NULL, is_short INTEGER NOT NULL,
        redacted INTEGER NOT NULL, UNIQUE(repo,number)
    );
    CREATE TABLE IF NOT EXISTS sample_candidate(
        issue_id INTEGER REFERENCES github_issue, version TEXT NOT NULL,
        cohort TEXT NOT NULL CHECK(cohort IN ('开发试标','独立留出')), seed INTEGER NOT NULL,
        PRIMARY KEY(issue_id,version)
    );
    CREATE TABLE IF NOT EXISTS import_batch(
        id INTEGER PRIMARY KEY, confirmation TEXT UNIQUE NOT NULL,
        filename TEXT NOT NULL, sheet TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        total INTEGER NOT NULL, success INTEGER NOT NULL, skipped INTEGER NOT NULL,
        conflicts INTEGER NOT NULL, invalid INTEGER NOT NULL, candidates INTEGER NOT NULL,
        status TEXT NOT NULL, quality TEXT NOT NULL,
        CHECK(total=success+skipped+conflicts+invalid AND candidates<=success)
    );
    CREATE TABLE IF NOT EXISTS import_exception(
        batch_id INTEGER NOT NULL REFERENCES import_batch, line INTEGER NOT NULL,
        outcome TEXT NOT NULL, reason TEXT NOT NULL, original TEXT NOT NULL,
        PRIMARY KEY(batch_id,line)
    );
    """)
    fields = {r["name"] for r in db.execute("PRAGMA table_info(feedback)")}
    for col in ("external_id TEXT","channel TEXT","raw_text TEXT","product TEXT","title TEXT",
                "batch_id INTEGER REFERENCES import_batch","created_at TEXT","seed_order INTEGER",
                "candidate INTEGER NOT NULL DEFAULT 0","original_line INTEGER"):
        if col.split()[0] not in fields:
            db.execute("ALTER TABLE feedback ADD COLUMN " + col)
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS business_key ON feedback(channel,external_id)
                  WHERE split='业务' AND external_id IS NOT NULL""")
    db.execute("CREATE INDEX IF NOT EXISTS feedback_batch ON feedback(batch_id)")
    with (ROOT / "data/feedback.csv").open(encoding="utf-8-sig", newline="") as f:
        seed = list(csv.DictReader(f))
    if len({r["issue_id"] for r in seed}) != len(seed):
        raise ValueError("样本中出现重复编号")
    for pos,r in enumerate(seed):
        if r['split'] not in (*GROUPS, '演示') or not r['summary'].strip():
            raise ValueError("请检查样本分组与内容")
        if r['source'] != 'https://github.com/langgenius/dify/issues/' + str(int(r['issue_id'])):
            raise ValueError("样本来源与编号不一致")
        db.execute("""INSERT OR IGNORE INTO feedback(issue_id,opened_date,split,summary,source)
                      VALUES(:issue_id,:opened_date,:split,:summary,:source)""", r)
        db.execute("""UPDATE feedback SET seed_order=?,channel='GitHub',product='Dify',
                      external_id=CAST(issue_id AS TEXT),raw_text=summary
                      WHERE issue_id=? AND split<>'业务' AND seed_order IS NULL""",(pos,r['issue_id']))
    saved = [(str(r[0]), *tuple(r)[1:]) for r in db.execute("SELECT issue_id,opened_date,split,summary,source FROM feedback WHERE split<>'业务'")]
    incoming = sorted((r['issue_id'],r['opened_date'],r['split'],r['summary'],r['source']) for r in seed)
    if sorted(saved) != incoming:
        raise ValueError("种子数据与当前数据库不一致。请恢复原文件或备份 local 后换用新库。")
    import annotation
    annotation.initialize(db)
    import lab
    lab.initialize(db)
    import demand
    demand.initialize(db)
    db.execute("PRAGMA user_version=2")


def rows(db,blind=False):
    return [dict(r) for r in db.execute("""
        SELECT f.issue_id,opened_date,split,summary,source,external_id,channel,product,title,
               batch_id,candidate,stage,impact,reason,updated
        FROM feedback f LEFT JOIN review USING(issue_id)
        WHERE ?=0 OR NOT EXISTS (SELECT 1 FROM sample_candidate c WHERE c.issue_id=f.issue_id AND c.cohort='独立留出')
        ORDER BY seed_order IS NULL,seed_order,f.issue_id""",(int(blind),))]


def note(s, limit=400):
    if not isinstance(s,str) or not 1 <= len(s.strip()) <= limit:
        raise ValueError("请填好文字说明，每项不超过 %d 字。" % limit)
    return s.strip()


def issue_number(value):
    # 仅接受整数或 CSV 中的十进制编号，避免小数被截断或超出 SQLite 整数范围。
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 19:
        value = int(value)
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError("工单编号必须是有效的正整数。")
    return value


def review(db, p):
    k = issue_number(p["issue_id"])
    found = db.execute("SELECT split FROM feedback WHERE issue_id=?", (k,)).fetchone()
    if found and found[0]==BUSINESS and db.execute("SELECT 1 FROM sample_candidate WHERE issue_id=? AND cohort='独立留出'",(k,)).fetchone():
        raise ValueError("独立留出仅允许在专用工作台盲标。")
    if not found or found[0] not in LABEL_GROUPS:
        raise ValueError("请选择可标注的工单。")
    if p["stage"] not in STAGES or p["impact"] not in IMPACTS:
        raise ValueError("请选择主环节和影响程度。")
    db.execute("""INSERT INTO review(issue_id,stage,impact,reason) VALUES(?,?,?,?)
        ON CONFLICT(issue_id) DO UPDATE SET stage=excluded.stage,impact=excluded.impact,
            reason=excluded.reason,updated=CURRENT_TIMESTAMP""", (k,p['stage'],p['impact'],note(p['reason'])))


def save_choice(db,p):
    k = issue_number(p["issue_id"])
    if not db.execute("SELECT 1 FROM review WHERE issue_id=?", (k,)).fetchone():
        raise ValueError("请从自己标注过的样本中选择。")
    db.execute("""INSERT OR REPLACE INTO decision(slot,issue_id,why,plan,check_result)
        VALUES(1,?,?,?,?)""", (k,*[note(p[x],800) for x in ('why','plan','check_result')]))


def compare_rules(text):
    """刻意使用简单词表作对照。只预测主环节，不能代表模型结果。"""
    words = {"界面与交互": ("按钮","箭头","界面","焦点","标记","显示","列表","点击"),
             "检索与排序": ("检索","查询","搜索","匹配","过滤"),
             "导入与解析": ("导入","文档","分段","索引","上传","文件","清洗"),
             "配置与管理": ("绑定","迁移","设置","切换","依赖","停用","配置")}
    for stage, keys in words.items():
        for key in keys:
            if key in text:
                return {"stage":stage,"evidence":key}
    return {"stage":"待核实","evidence":"未命中词表"}


def score(truth, preds):
    """主环节单标签分类，缺失项单列。宏 F1 仅在本组跑全后展示。"""
    pairs = [(r["stage"],preds[r["issue_id"]]["stage"]) for r in truth if r["issue_id"] in preds]
    correct = sum(x == y for x,y in pairs)
    labels = sorted({label for pair in pairs for label in pair})
    each = []
    for label in labels:
        tp = sum(x == y == label for x,y in pairs)
        actual = sum(x == label for x,y in pairs)
        predicted = sum(y == label for x,y in pairs)
        each.append({"label":label, "support":actual,"predicted":predicted,
                     "precision":tp/predicted if predicted else 0,
                     "recall":tp/actual if actual else 0, "f1":2*tp/(actual+predicted)})
    full = bool(truth) and len(pairs) == len(truth)
    return {"correct":correct,"n":len(pairs),"total":len(truth),
            "accuracy":correct/len(pairs) if full else None,
            "macro":sum(v['f1'] for v in each)/len(each) if full else None, "each":each}


def experiment(db, items):
    if not items or not all(r["stage"] for r in items):
        return {}
    versions = {"关键词规则": {r["issue_id"]:compare_rules(r["summary"]) for r in items}}
    for pred in db.execute("""SELECT p.* FROM prediction p JOIN feedback f USING(issue_id)
          WHERE f.split=? ORDER BY p.version,p.issue_id""", (items[0]['split'],)):
        versions.setdefault(pred["version"],{})[pred["issue_id"]] = dict(pred)
    return {v:dict(score(items, guesses),preds=guesses) for v,guesses in versions.items()}


def state(db):
    data = rows(db,blind=True)
    d = db.execute("SELECT * FROM decision WHERE slot=1").fetchone()
    return dict(public_stats=[dict(x) for x in db.execute(PUBLIC_SQL)],public_sql=PUBLIC_SQL,
                rows=data, stages=STAGES, impacts=IMPACTS, examples=EXAMPLES, sql=QUERY,
                counts={s:[dict(x) for x in db.execute(QUERY,(s,s))] for s in ("全部",*LABEL_GROUPS)},
                results={s:experiment(db,[r for r in data if r['split']==s]) for s in GROUPS},
                choice=dict(d) if d else None)


def csv_safe(value):
    text = "" if value is None else str(value)
    return "'" + text if text.lstrip().lstrip("\ufeff").lstrip().startswith(("=","+","-","@","＝","＋","－","＠")) else text


def csv_output(db):
    buf = io.StringIO(newline="")
    w = csv.writer(buf)
    fields = ["issue_id","opened_date","split","summary","source","stage","impact","reason"]
    w.writerow(fields)
    for r in rows(db,blind=True):
        terms = [str(r[k] or "") for k in fields]
        w.writerow([csv_safe(t) for t in terms])
    return buf.getvalue().encode("utf-8-sig")


def import_old(db, raw):
    """只接收同一套练习页的人工字段，不覆盖已有标注。"""
    reader = csv.DictReader(io.StringIO(raw.lstrip("\ufeff")), strict=True)
    required = {"issue_id", "summary", "split", "stage", "impact", "reason"}
    try:
        fields = reader.fieldnames or []
        if not required.issubset(fields) or len(fields) != len(set(fields)):
            raise ValueError("CSV 表头缺失或重复，请使用配套导出的标注文件。")
        records = list(reader)
    except csv.Error as exc:
        raise ValueError("CSV 格式错误，请检查引号、分隔符和字段长度。") from exc
    if not records:
        raise ValueError("CSV 中没有工单记录。")
    ref = {str(x["issue_id"]):x for x in rows(db,blind=True)}
    imported = 0
    for r in records:
        if None in r or None in r.values():
            raise ValueError("CSV 数据列数与表头不一致。")
        k = r["issue_id"]
        if k not in ref or r['summary'] != csv_safe(ref[k]['summary']) or r['split']!=ref[k]['split']:
            raise ValueError("样本或分组不一致，请使用配套练习页导出的文件。")
        if ref[k]['stage'] or r["split"]=="演示" or not all(r[j].strip() for j in ("stage","impact","reason")):
            continue
        review(db,r)
        ref[k]['stage'] = r['stage']
        imported += 1
    return imported
