"""只从正式库或指定验收库回读真实样本，生成本地数据文件与探索报告。"""
import argparse
import csv
from collections import Counter
import json
from pathlib import Path
import re
import sqlite3
from contextlib import closing
from statistics import mean, median
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import core
from .dataset_builder import SEED, key, fingerprint
from .filters import VERSION, PRODUCTS
from .github_collector import HOME, log, save
from .load import values, LABELS


def text_table(headers, rows):
    return "\n".join("| "+" | ".join(map(str,row))+" |" for row in [headers,["---"]*len(headers),*rows])


def share(k,n):
    return f"{k} / {n}（{k/n:.1%}）" if n else "无样本"


def sheets(folder,rows,db_rows):
    fields=["external_id","feedback_text","source","feedback_date","product","title","source_url",
            "repo","created_at","updated_at","state","labels","comments","collected_at","dataset",
            "language","is_short","is_long","redacted","same_text","feedback_id","batch_id"]
    book=Workbook()
    ws=book.active
    ws.title="公开反馈"
    ws.append(fields)
    with (folder/"清洗反馈.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(fields)
        for r in rows:
            ids=db_rows[key(r)]
            row=values(r)+[r["repo"],r["created_at"],r["updated_at"],r["state"],
                json.dumps(r["labels"],ensure_ascii=False),r["comments"],r["collected_at"],VERSION,
                r["language"],r["is_short"],r["is_long"],r["redacted"],r["same_text"],*ids]
            writer.writerow([core.csv_safe(x) for x in row])
            ws.append(row)
            for cell in ws[ws.max_row]:
                if isinstance(cell.value,str):
                    cell.data_type="s"
                cell.alignment=Alignment(vertical="top",wrap_text=True)
            link=ws.cell(ws.max_row,7)
            link.hyperlink=r["source_url"]
            link.style="Hyperlink"
            ws.row_dimensions[ws.max_row].height=88
    for repo,prod in PRODUCTS.items():
        with (folder/(prod+"-v1.0.csv")).open("w",encoding="utf-8-sig",newline="") as f:
            writer=csv.writer(f)
            writer.writerow(LABELS)
            for r in rows:
                if r["repo"]==repo:
                    writer.writerow([core.csv_safe(x) for x in values(r)])
    ws.freeze_panes="B2"
    ws.auto_filter.ref=ws.dimensions
    ws.sheet_view.showGridLines=False
    for i,w in enumerate((17,76,30,18,16,49,56,25,27,27,13,32,14,27,32,13,12,12,12,15,16,13),1):
        ws.column_dimensions[get_column_letter(i)].width=w
    ws.row_dimensions[1].height=28
    for cell in ws[1]:
        cell.fill=PatternFill("solid",fgColor="136451")
        cell.font=Font(name="Microsoft YaHei",color="FFFFFF",bold=True,size=11)
        cell.alignment=Alignment(vertical="center")
    path=folder/"清洗反馈.xlsx"
    book.save(path)
    wb=load_workbook(path,read_only=True)
    try:
        assert wb.active.max_row==len(rows)+1
        for cells,r in zip(wb.active.iter_rows(min_row=2),rows):
            assert cells[1].value==r["feedback_text"] and cells[6].value==r["source_url"]
            assert not any(c.data_type=="f" for c in cells)
    finally:
        wb.close()


def quality(folder,rows):
    counts=json.loads((folder/"采集统计.json").read_text("utf8"))
    n=len(rows)
    lengths=[len(r["feedback_text"]) for r in rows]
    stats=[["API返回","合并请求","空标题或正文","重复Issue","原有30条","合格池","合格未抽中","入选"]]
    names=stats[0]
    rest=sorted(set().union(*[c.keys() for c in counts.values()])-set(names))
    fields=["repo","external_id","product","title","raw_text","feedback_text","created_at",
            "updated_at","source_url","labels","comments","state","language","collected_at","dataset"]
    missing={k:sum(r[k] in (None,"",[]) for r in rows) for k in fields}
    overview=[]
    for prod,c in counts.items():
        other=sum(c.get(k,0) for k in rest)
        assert c["API返回"]==sum(c.get(k,0) for k in names[1:5])+other+c["合格池"]
        assert c["合格池"]==c["入选"]+c["合格未抽中"]
        overview.append([prod,*[c.get(k,0) for k in names[:5]],other,*[c[k] for k in names[5:]],f"{c['入选']/n:.1%}"])
    body=["# 数据质量报告 · "+VERSION,
          "统计对象为正式入选的独立仓库工单，所有比例均标明分母。API 请求按创建月份取候选页，原始数只计算采集清单中成功返回的条目，不重复计算重试、探测及独立抽查。",
          text_table(["产品","返回","PR","空内容","批内重复","内置重复","其他排除","合格池","未抽中","最终","占比"],overview),
          "原始返回 = PR + 空内容 + 重复 + 其他排除 + 合格池。合格池 = 入选 + 未抽中。使用 is:issue 在 API 端预筛，PR 数仅统计响应内残留。内置重复只统计此次返回页中实际出现的旧编号。",
          "## 其他排除的互斥原因",text_table(["原因",*counts],[[k,*[c.get(k,0) for c in counts.values()]] for k in rest]),
          "## 主要语言与采集时状态"]
    for col in ["language","state"]:
        body.append(text_table(["字段","值","占入选记录"],[[col,k,share(v,n)] for k,v in Counter(r[col] for r in rows).items()]))
    body+=["## 时间、长度与完整性",f"创建日期从 {min(r['created_at'] for r in rows)[:10]} 到 {max(r['created_at'] for r in rows)[:10]}（UTC）。按清洗正文字符数统计，平均 {mean(lengths):.1f}，中位数 {median(lengths):g}，最短 {min(lengths)}，最长 {max(lengths)}。",
          text_table(["创建月份","工单数"],sorted(Counter(r["created_at"][:7] for r in rows).items())),
          text_table(["字段","缺失率"],[[k,share(v,n)] for k,v in missing.items()]),
          "原始标签为空数组表示没有标签，不代表内容缺失。评论数为零是有效值。",
          "链接与仓库编号一致率 "+share(sum(r["source_url"]==f"https://github.com/{r['repo']}/issues/{r['external_id']}" for r in rows),n)+"。链接结构检查与独立联网抽查分开计算。",
          "同文候选按清洗正文完全一致的所有成员统计，比例 "+share(sum(r["same_text"] for r in rows),n)+"。入库时已有同文才追加候选标记，两者相差每组首条。",
          "超过 6,000 字符 "+share(sum(r["is_long"] for r in rows),n)+"。有效文本短于 60 字符 "+share(sum(r["is_short"] for r in rows),n)+"。超出导入上限的条目单独待核实，不截断。",
          "正文保留原始语言。正则脱敏可能误遮软件版本或变量，也无法保证识别所有个人信息。数据未经过用户身份、独立性、复现和问题解决状态核验。涉及潜在风险的记录保留编号和排除理由。"]
    (folder/"数据质量报告.md").write_text("\n\n".join(body),encoding="utf8")


def words(rows):
    stop=set("the this that for with from are and not has had have using can was when will which all self hosted docker web your after should would bug request steps actual expected behavior description version feature problem issue information environment reproduce other please describe use like image cloud error message also there then into about get any does than how but only you what running new dify ragflow fastgpt code commit main latest could following want our work here local file line return false true null none output input type value user app data http json python api node_modules site packages src".split())
    en,zh=Counter(),Counter()
    for title,text in rows:
        s=re.sub(r"(?ms)```.*?```|\[[^]\n]{0,30}隐去\]|^#+[^\n]*"," ",title+"\n"+text)
        en.update(set(re.findall(r"\b[a-z]{3,}\b",s.lower()))-stop)
        terms=set()
        for part in re.findall("[一-龥]{2,}",s):
            for width in (2,3):
                terms.update(part[i:i+width] for i in range(len(part)-width+1))
        zh.update(terms-set("问题 这个 使用 版本 时候 进行 出现 一个 可以 无法 以及 相关 需要 支持 是否 我的 目前 通过 自己 就是 但是 没有 之后 如果 其他 什么 复现 步骤 结果 预期 情况 如何 现在 反馈 已经 导致 还是 然后 请求 功能 你的 描述 例行 检查".split()))
    return [sorted(c.items(),key=lambda x:(-x[1],x[0]))[:15] for c in (en,zh)]


def explore(folder,db):
    sql=(core.ROOT/"public_analysis.sql").read_text("utf8")
    queries=[s.strip() for s in sql.split(";") if s.strip()]
    body=["# 公开 Issue 探索分析 · SQL 与 Python",
          "分析单位为登记在 github_issue 中的公开 Issue。产品定额、月份轮取、每月最新页限制以及尚未结束的 12 月都会影响分布。工单数不等于独立用户数，不能用来比较产品质量、投诉率或推断总体月度趋势。评论数不表示受影响人数，Closed 不保证问题被修复。"]
    by_product={}
    for query in queries:
        heading=query.splitlines()[0][3:]
        cursor=db.execute(query)
        result=cursor.fetchall()
        body.append("## "+heading)
        if query==queries[0]:
            by_product={r[0]:r for r in result}
        if query==queries[1] and result:
            body.append(f"本次覆盖 {len(result)} 个月。每月样本量介于 {min(r[-1] for r in result)} 至 {max(r[-1] for r in result)} 条，受按月轮取影响，不能据此判断投诉量在上升或下降。")
        if query==queries[-1]:
            en,zh=words(result)
            body+=["使用标题与清洗正文。英文按单词，中文按连续二至三字片段；去除常见停用词、模板标题和围栏代码。每个工单内同一词只计一次。统计只描述措辞，不能用作分类标签或根因判断。",
                   text_table(["英文","涉及工单","中文片段","涉及工单"],[[*a,*b] for a,b in zip(en,zh)])]
        else:
            body.append(text_table([x[0] for x in cursor.description],result))
    if by_product:
        zh=sum(r[4] for r in by_product.values())
        top=max(by_product.values(),key=lambda r:r[4])
        long=max(by_product.values(),key=lambda r:r[6])
        body+=["## 先核实哪些偏差",
               f"按规则识别的 {zh} 条中文记录中有 {top[4]} 条来自 {top[0]}。产品和语言高度相关，后续比较分类表现时应同时列出各产品的中英文样本量，避免把产品差异误判为语言差异。",
               f"{long[0]} 样本的平均正文长度在本次抽样中最大，达到 {long[6]} 字符。下一步可核对长文本中日志与复现步骤各占多少，检查模型引用的证据是否来自原文。仅凭长度无法判断严重性。"]
    body+=["## 解读建议","先检查不同语言、产品和长度下的分类表现，再复核具体错例。长文本可能包含操作步骤和日志，应单列检查证据覆盖情况。关闭状态和评论数仅用作描述统计。以上计数不涉及模型推理。"]
    (folder/"探索分析.md").write_text("\n\n".join(body),encoding="utf8")


def run(folder=HOME,path=core.DATABASE):
    rows=json.loads((folder/"脱敏反馈.json").read_text("utf8"))
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        ids={repo+"#"+str(num):(issue,batch) for repo,num,issue,batch in db.execute(
            "SELECT repo,number,issue_id,batch_id FROM github_issue JOIN feedback USING(issue_id) WHERE dataset=?",(VERSION,))}
        if set(ids)!={key(r) for r in rows}:
            raise ValueError("当前版本与数据库不一致，请先核对清单。")
        sheets(folder,rows,ids)
        quality(folder,rows)
        explore(folder,db)
    save(folder/"版本清单.json",dict(version=VERSION,seed=SEED,count=len(rows),
        candidate_seed=SEED+1,dev_seed=SEED+2,audit_seed=SEED+3,
        sources=json.loads((folder/"采集范围.json").read_text("utf8")),
        decisions={p.name:fingerprint(p.read_text("utf8")) for p in
                   (folder/"复核排除.json",folder/"候选隔离.json") if p.exists()},
        data_sha256=fingerprint((folder/"脱敏反馈.json").read_text("utf8")),
        split_sha256=fingerprint((folder/"候选划分.json").read_text("utf8"))))
    log(folder,f"已导出并回读校验 {len(rows)} 条，质量报告和 SQL 分析已生成。")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder",type=Path,default=HOME)
    args=parser.parse_args()
    run(args.folder)
