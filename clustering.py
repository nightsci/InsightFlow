"""公开业务反馈的准入、稀疏文本相似度和保守的全连接聚类。"""
from collections import Counter, defaultdict
from itertools import combinations
import hashlib
import math
import re
import unicodedata

from annotation import DATA, encode
from collectors.filters import HEADER

ALGORITHM="tfidf-1.0"
STOP=set("""the and for this that with when was have are you can from will but not how has after
before does what there which than only then would like into about they these their been some
issue bug feature request problem expected actual behavior reproduce steps using version cloud
self hosted docker dify ragflow fastgpt error failed fails support please should want need
use user app any one below following also all more other currently new add test why""".split())
ALIASES={"知识库":"knowledge","工作流":"workflow","文档":"document","文件":"file","模型":"model",
         "召回":"retrieval","检索":"retrieval","节点":"node","上传":"upload","对话":"chat",
         "工具":"tool","插件":"plugin","智能体":"agent","配置":"config","解析":"parser",
         "向量":"vector","搜索":"search","导出":"export","部署":"deploy","接口":"api"}


def eligible(db):
    # 先按元数据排除，之后只按合格主键读取文本。历史留出、任意版本隔离和成对隔离都排除。
    return [r[0] for r in db.execute("""
        SELECT g.issue_id FROM github_issue g JOIN feedback f USING(issue_id)
        WHERE g.dataset=? AND f.split='业务'
          AND NOT EXISTS(SELECT 1 FROM sample_candidate c WHERE c.issue_id=g.issue_id AND c.cohort='独立留出')
          AND NOT EXISTS(SELECT 1 FROM annotation_block b WHERE g.issue_id IN (b.issue_id,b.paired))
        ORDER BY g.issue_id""",(DATA,))]


def corpus(db):
    data={}
    for i in eligible(db):
        r=dict(db.execute("""SELECT f.issue_id id, f.title, f.summary body, f.raw_text raw,
                    f.product, f.opened_date day, f.source url, g.number, g.language
                    FROM feedback f JOIN github_issue g USING(issue_id) WHERE f.issue_id=?""",(i,)).fetchone())
        if r["body"] and r["body"].strip() and r["raw"]:
            data[i]=r
    return data


def signature(data):
    return hashlib.sha256(encode(list(data.values())).encode()).hexdigest()


def clean(text):
    return re.sub(r"(?m)^[ \t]*[-*]?[ \t]*\[[ xX✅✔✓]*\].*$","",HEADER.sub("",text))


def terms(text):
    s=unicodedata.normalize("NFKC",text).lower()
    s=re.sub(r"https?://\S+|\[[^\]]*已隐去\]|\x60{3}.*?\x60{3}"," ",s,flags=re.S)
    for key,value in ALIASES.items():
        if key in s:
            yield value
    for word in re.findall(r"[a-z][a-z0-9_]{2,}|[\u4e00-\u9fff]+",s):
        if word[0].isascii():
            if word not in STOP:
                yield word
        else:
            for j in range(len(word)-1):
                yield word[j:j+2]


def tfidf(rows):
    """替换编码器时按工单 ID 返回稀疏向量，归一化由相似度层统一处理。"""
    counts={}
    df=Counter()
    for i,r in rows.items():
        title=Counter(terms(r["title"] or ""))
        body=Counter(terms(clean(r["body"])[:3600]))
        counts[i]={k:3*min(title[k],2)+min(body[k],3) for k in title.keys()|body.keys()}
        df.update(counts[i].keys())
    return {i:{k:(1+math.log(n))*math.log(1+(len(rows)+1)/(df[k]+1))
               for k,n in c.items()} for i,c in counts.items()}


def similarities(rows,encoder=tfidf,*,across=False):
    index=defaultdict(list)
    scores=Counter()
    for i,v in sorted(encoder(rows).items()):
        norm=math.sqrt(math.fsum(w*w for w in v.values()))
        if not norm:
            continue
        for k,w in sorted(v.items()):
            key=None if across else rows[i]["product"],k
            for j,t in index[key]:
                if not across or rows[j]["product"]!=rows[i]["product"]:
                    scores[j,i]+=t*w/norm
            index[key].append((i,w/norm))
    return {k:min(1,round(v,6)) for k,v in scores.items() if v>0}


def group(ids,scores,threshold):
    """任意两条均须达到阈值，避免 A-B、B-C 把低相似 A-C 串在一起。"""
    if type(threshold) not in (int,float) or not .1<=threshold<=1:
        raise ValueError("阈值应在 0.10 至 1.00 之间。")
    lookup={i:(i,) for i in ids}
    for (i,j),s in sorted(scores.items(),key=lambda x:(-x[1],x[0])):
        if s<threshold:
            break
        a,b=lookup[i],lookup[j]
        if a!=b and all(scores.get(tuple(sorted((x,y))),0)>=threshold for x in a for y in b):
            merged=tuple(sorted(a+b))
            for x in merged:
                lookup[x]=merged
    return sorted(set(lookup.values()))


def cohesion(ids,scores):
    return min((scores.get((i,j),0) for i,j in combinations(sorted(ids),2)),default=None)
