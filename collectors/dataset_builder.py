"""从本地脱敏缓存构建固定配额数据集。仅生成本地文件，不直接操作正式库。"""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
import random
import re
from pathlib import Path
from .github_collector import HOME, ROOT, log, save
from .cleaner import clean, language, redact
from .filters import PRODUCTS, VERSION, HEADER

SEED = 20261223
# 旧样本是中文转述，纯字符串相似度不足以排除跨语言泄漏。
# 对 Dify 旧主题的小词组做保守隔离，再复核候选标题。该规则不生成标签。
LEGACY = re.compile(
    r"knowledge|dataset|retriev|markdown|indexing|chunk|vector|document|embedding|rerank|"
    r"chart sheet|case.sensitiv|online.drive|google drive|file upload|upload file|model depend|"
    r"keyword search|character count|metadata|keyboard focus|chevron|link cleaning|migration|"
    r"知识库|知识检索|分段|索引|文件上传|文档|向量|引用式|网盘|元数据|大小写|知识流水线", re.I)
REJECT = [
    ("敏感或安全待核实",r"(?i)security advisory|unauthori[sz]ed access|auth bypass|after logout|token.{0,20}(?:leak|expos)|bypass|injection attack|credential leak|malicious|privilege|payload.{0,30}attack|cookie stealing|任意代码|攻击者|信息泄露|绕过验证|未授权|安全隐患|本地文件读取|目录遍历|恶意构造"),
    ("无关维护或版本讨论",r"(?i)^(?:\[?(?:refacto|chore|dependencies|ci\b|release\b|docs\b|test\b|maintenance|devops|unit test)|update (?:readme|dependencies)|bump |remove (?:unused|deprecated)|migrate .+ to .+|fix (?:lint|typo)|add unit tests|发布说明|更新依赖|重构|求职|招聘|源码编译)"),
    ("联系方式待核实",r"(?i)联系我|加微信|微信群|qq群|加群|联系方式|wxid_|telegram|wechat|whatsapp|private key|discord\.gg|my name is |^姓名|微信号|个人信息|实名认证"),
]
CHECKS = [(k,re.compile(p)) for k,p in REJECT]


def key(r):
    return r["repo"]+"#"+r["external_id"]


def fingerprint(text):
    return hashlib.sha256(text.encode()).hexdigest()


def legacy_rows():
    with (ROOT/"data"/"feedback.csv").open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def refine(r):
    before=r["raw_text"]
    for k in ("raw_text","title"):
        r[k]=redact(r[k])
    r["labels"]=[redact(v) for v in r["labels"]]
    r["redacted"] |= before!=r["raw_text"]
    r["feedback_text"]=clean(r["raw_text"])
    r["language"]=language(r["feedback_text"])
    if len(re.findall(r"[一-龥]",r["title"]))>=5 and len(re.findall(r"[一-龥]",r["feedback_text"]))>=12:
        r["language"]="中文"
    r["is_long"]=len(r["feedback_text"])>6000
    r["is_short"]=len(HEADER.sub("",r["feedback_text"]).strip())<60
    return r


def exclusion(r):
    if re.search(r"(?i)\b(?:security|CWE-\d+|access control|privilege|IDOR|XSS|SSRF|csrf|arbitrary file|credential exposure|leaks? secrets?|missing (?:workspace role|RBAC|authorization)|secrets? disclosure|cross.tenant|impersonation|escalation|unauthenticated)\b|without permission|越权|鉴权缺失|权限绕过|敏感信息|攻击|漏洞", r["title"]):
        return "安全相关"
    if re.search(r"(?i)\b(?:ci|cd pipeline|test ci|unit tests?|integration tests?|type.check|pyrefly|linter|readme|PR review|test coverage|refactor(?:ing)?|codecov|github actions|migration.test|e2e tests?|developer tooling)\b|开发讨论|单元测试|代码重构",r["title"]):
        return "无关维护或版本讨论"
    for name,pattern in CHECKS:
        if pattern.search(r["title"] if name.startswith("无关") else r["title"]+"\n"+r["raw_text"]):
            return name
    s=r["feedback_text"]
    if not s:
        return "空标题或正文"
    if len(s)>20000 or len(r["title"])>500:
        return "超过导入长度待核实"
    # 模板章节、版本号、链接和附件自身不能单独构成可复核反馈。
    content=re.sub(r"\[[^\]\n]*隐去\]|^\s*[-*#].*?\[x\].*$","",HEADER.sub("",s),flags=re.M)
    if len(re.findall(r"[\u4e00-\u9fff]",content))<12 and len(re.findall("[a-zA-Z]",content))<55:
        return "有效描述不足"
    if r["language"]=="其他/不明":
        return "语言待核实"
    return ""


def stratified(rows, target, seed, group):
    """最大余数法在各层按容量分配名额。层内按固定随机种子抽取。"""
    strata=defaultdict(list)
    for r in sorted(rows,key=key):
        strata[group(r)].append(r)
    if not rows:
        return []
    rng=random.Random(seed)
    target=min(len(rows),target)
    quotas={k:len(g)*target//len(rows) for k,g in strata.items()}
    ranking=sorted(strata,key=lambda k:(-(len(strata[k])*target%len(rows)),rng.random()))
    for k in ranking[:target-sum(quotas.values())]:
        quotas[k]+=1
    return [r for k,g in strata.items() for r in rng.sample(g,quotas[k])]


def take_months(pool,n):
    months=defaultdict(list)
    for r in sorted(pool,key=key):
        months[r["created_at"][:7]].append(r)
    rng=random.Random(SEED)
    groups=list(months.values())
    rng.shuffle(groups)
    for g in groups:
        rng.shuffle(g)
    chosen=[]
    while len(chosen)<n:
        current=[g.pop() for g in groups if g]
        if not current:
            break
        chosen+=current[:n-len(chosen)]
    return chosen


def build(folder=HOME):
    config=json.loads((folder/"采集范围.json").read_text("utf8"))
    manual=folder/"复核排除.json"
    manual=json.loads(manual.read_text("utf8")) if manual.exists() else {}
    seed_keys={"langgenius/dify#"+r["issue_id"] for r in legacy_rows()}
    seen=set()
    dataset,decisions,stats=[],[],{}
    for repo,settings in config.items():
        product=PRODUCTS[repo]
        counts=Counter()
        pool=[]
        for name in settings["files"]:
            page=json.loads((folder/name).read_text("utf8"))
            for e in page["entries"]:
                k=repo+"#"+str(e["number"])
                counts["API返回"]+=1
                r=e["row"]
                if e["reason"]=="合并请求":
                    reason=e["reason"]
                elif k in seed_keys:
                    reason="原有30条"
                elif k in seen:
                    reason="重复Issue"
                elif e.get("reviewed_at"):
                    # 人工排除只保留编号和时间，以便重放原来的月内洗牌顺序。
                    if k not in manual:
                        raise ValueError("缺少人工排除依据，需恢复复核清单或刷新来源缓存")
                    r=dict(repo=repo,external_id=str(e["number"]),created_at=e["reviewed_at"])
                    reason=""
                elif not r:
                    reason=e["reason"]
                else:
                    reason=exclusion(refine(r))
                if r and reason and reason!="超过导入长度待核实":
                    e.update(row=None,reason=reason)
                elif r and k in manual:
                    e.update(row=None,reviewed_at=r["created_at"],reason="人工复核排除")
                seen.add(k)
                if reason:
                    counts[reason]+=1
                    decisions.append(dict(issue=k,reason=reason,page=name))
                else:
                    pool.append(r)
            # 此处缓存仅保存脱敏文本。安全及隐私风险条目只保留可追溯编号和原因。
            save(folder/name,page)
        chosen=[r for r in take_months(pool,len(pool)) if key(r) not in manual][:settings["goal"]]
        for r in pool:
            if key(r) in manual:
                counts["人工复核排除"]+=1
                decisions.append(dict(issue=key(r),reason=manual[key(r)]))
        pool=[r for r in pool if key(r) not in manual]
        chosen_keys={key(r) for r in chosen}
        counts["合格未抽中"]=len(pool)-len(chosen)
        counts["入选"]=len(chosen)
        counts["合格池"]=len(pool)
        for r in pool:
            if key(r) not in chosen_keys:
                decisions.append(dict(issue=key(r),reason="合格未抽中"))
        stats[product]=dict(counts)
        dataset.extend(sorted(chosen,key=lambda r:r["created_at"]))
    counter=Counter(r["feedback_text"] for r in dataset)
    for r in dataset:
        r["same_text"]=counter[r["feedback_text"]]>1
    save(folder/"脱敏反馈.json",dataset)
    save(folder/"采集统计.json",stats)
    save(folder/"筛选明细.json",decisions)
    log(folder,f"定额抽样完成，版本 {VERSION}，随机种子 {SEED}，{stats}")
    return dataset


def tokens(s):
    clean=re.sub(r"(?im)^\s*#+.*$|\[[^\]\n]*隐去\]|(?:\b\d+\.)+\d+","",s.lower())
    words=re.findall(r"[a-z0-9_]{2,}|[\u4e00-\u9fff]",clean)
    return set(zip(words,words[1:]))


def sample(rows, folder=HOME, target=100):
    seed=legacy_rows()
    old={int(x["issue_id"]) for x in seed}
    checked={key(r):[] for r in rows}
    texts=[tokens(r["feedback_text"]) for r in rows]
    titles=[tokens(r["title"]) for r in rows]
    legacy=[tokens(x["summary"]) for x in seed]
    for i,r in enumerate(rows):
        k=key(r)
        if r["product"]=="Dify" and LEGACY.search(r["title"]+"\n"+r["feedback_text"]):
            checked[k].append("与内置样本主题可能重叠，保守隔离")
        if int(r["external_id"]) in old and r["product"]=="Dify":
            checked[k].append("内置编号")
        if r.get("is_short") or r["language"]=="其他/不明":
            checked[k].append("短文本或语言待核实")
        for j,t in enumerate(legacy):
            if len(t & texts[i])/max(1,len(t))>=.38:
                checked[k].append("内置文本重叠 #"+seed[j]["issue_id"])
        for j in range(i):
            other=rows[j]
            same=r["feedback_text"]==other["feedback_text"]
            title_match=r["title"].casefold()==other["title"].casefold()
            for a,b in ((texts[i],texts[j]),(titles[i],titles[j])):
                if min(len(a),len(b))>=4 and len(a & b)/max(1,len(a | b))>=.48:
                    same=True
            linked=r["repo"]==other["repo"] and (
                "#"+other["external_id"] in r["raw_text"] or "#"+r["external_id"] in other["raw_text"])
            if same or title_match or linked:
                checked[k].append("近似或关联 "+key(other))
                checked[key(other)].append("近似或关联 "+k)
    extra=folder/"候选隔离.json"
    if extra.exists():
        for k,reason in json.loads(extra.read_text("utf8")).items():
            if k in checked:
                checked[k].append(reason)
    eligible=[r for r in rows if not checked[key(r)]]
    def group(r):
        return r["product"],(int(r["created_at"][5:7])-1)//3,r["language"]
    selected=stratified(eligible,target,SEED+1,group)
    dev={key(r) for r in stratified(selected,round(len(selected)*.2),SEED+2,group)}
    split={key(r):"开发试标" if key(r) in dev else "独立留出" for r in selected}
    save(folder/"候选隔离检查.json",{k:v for k,v in checked.items() if v})
    save(folder/"候选划分.json",dict(version=VERSION,seed=SEED,groups=split))
    with (folder/"候选清单.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f)
        w.writerow(["版本","仓库","编号","产品","日期","语言","候选组","链接","正文校验值"])
        for r in selected:
            w.writerow([VERSION,r["repo"],r["external_id"],r["product"],r["created_at"][:10],
                        r["language"],split[key(r)],r["source_url"],fingerprint(r["feedback_text"])])
    print("候选划分",Counter(split.values()),"隔离",len(rows)-len(eligible))
    return split


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder",type=Path,default=HOME)
    path=parser.parse_args().folder
    sample(build(path),path)
