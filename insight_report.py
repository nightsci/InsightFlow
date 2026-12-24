"""八段报告由同一份筛选快照渲染。生成器仅供将来显式注入，默认不联网。"""
from html import escape
import re
from annotation import DATA
from rubric import DIMS
from priority import NAMES


def pct(n,total):
    return f"{100*n/total:.1f}%" if total else "暂无数据"


def sections(x,rows,needs,generator=None):
    if generator:
        return generator(x)
    from analytics import pairs
    f=x["filters"]
    def dist(k):
        return "、".join(f"{b['label']} {b['n']} 条" for b in x["charts"][k]) or "暂无数据"
    version="V"+str(x["rev"]) if x["rev"] else "暂无匹配快照"
    days=sorted(r["day"] for r in rows.values())
    scope=" · ".join([f["product"] or "所有产品",f["language"] or "所有语言",f["source"] or "所有分类状态",
                      (f["start"] or "不限起日")+" 至 "+(f["end"] or "不限止日")])
    source=[scope,f"{DATA}，公开反馈 {x['public']} 条，可分析 {x['eligible']} 条，本次筛选 {x['n']} 条。需求池 {version}。",
            "产品分布　"+dist("product")]
    if days:
        source.append(f"命中日期 {days[0]} 至 {days[-1]}。月度按首次发布日汇总，时点以采集快照为准。")
    structure=[f"已分类 {x['classified']} / {x['n']} 条。来源分布　"+dist("source")]
    structure.extend(v+"　"+dist(k) for k,v in DIMS.items())
    problems=[]
    def cite(i):
        r=rows[i]
        q=r["quote"]
        if q:
            q=re.split(r"(?<=[。！？])|(?<=\.)\s",q,maxsplit=1)[0]
        return dict(text=f"{r['product']} #{r['number']} · {r['day']}　"+(q or "正文证据待补"),url=r["url"])
    def key(d):
        return (d["impact"] not in ("S0","S1"),-d["freq"],-d["completeness"],d["within"] or 10**9)
    ordered=sorted(needs,key=key)
    cases=[]
    for item in ordered:
        if all(item["product"]!=old["product"] for old in cases):
            cases.append(item)
    cases=(cases+[d for d in ordered if d not in cases])[:3]
    if cases:
        problems.append("按产品优先各选一例，优先核查高影响、重复出现及信息较全的需求。案例顺序不代表跨产品排名。")
    for d in cases:
        impact=d["impact"]+"（"+d["impact_source"]+"）" if d["impact"]!="未知" else "待核实"
        problems.append(f"{d['product']} #{d['id']} · {d['name']}（{d['source']}）。关联 {d['count']} 张工单，去重 {d['freq']} 条，影响{impact}。")
        problems.extend(cite(i) for i in d["ids"][:2])
    cross=pairs(rows,True)
    if cross:
        problems.append(f"跨产品候选 · 最高 TF-IDF 余弦相似度 {cross[0]['score']:.3f}。需分别复现，不能据此断言同一根因。")
        problems.extend(cite(i) for i in cross[0]["ids"])
    if not cases:
        problems.append("没有可引用的需求案例，证据不足。")
    priority=[f"本次 {len(needs)} 项需求，五项信息齐全 {x['full']} 项，维度完整度 {x['fields']} / {x['possible']}（{pct(x['fields'],x['possible'])}）。"
              f"影响未知 {x['unknown']} 项，投入未知 {x['unestimated']} 项。",
              "评分权重　"+"、".join(f"{v} {x['weights'][k]}" for k,v in NAMES.items())+"。缺失项不计权，仅在相同可用维度内排名。"]
    for d in cases:
        tier="齐全" if d["complete"] else "暂估"
        result=f"{d['points']:.2f} 分" if d["points"] is not None else "待评估"
        priority.append(f"{d['product']} · 需求 #{d['id']}　{tier} {result}，维度完整度 {d['completeness']:g}%，按未知项最低和最高档补齐为 {d['lower']:.2f}–{d['upper']:.2f} 分。")
    proposals=[f"{d['product']} · 需求 #{d['id']}　{d['plan']}" for d in cases]
    if cross:
        proposals.append("跨产品候选建议用相同的最小输入在两个产品中分别复现，再核实各自的版本条件与修复路径。")
    return [
        ("分析背景与目标","口径",["从公开工单识别可复现问题，选择需要补充证据和评估投入的候选。本文由本地统计模板生成。"]),
        ("数据来源及样本范围","事实",source),
        ("用户反馈结构","统计",structure),
        ("核心问题与典型案例","工单与推断",problems),
        ("需求优先级分析","试算",priority),
        ("产品改进建议","建议",proposals or ["先补齐可追溯证据，再决定方案。"]),
        ("建议验证指标","待验证",["在相同版本和环境下记录复现成功次数与尝试次数，再比较改动前后的任务完成率、重试次数及响应时长。当前无线上基线，不设虚构目标。"]),
        ("数据限制与后续计划","边界",[f"需求引文逐字可追溯 {x['trace']} / {x['n']} 条（{pct(x['trace'],x['n'])}）。定额抽样无法推算市场份额、用户规模或真实投诉量。GitHub 关闭状态不能代表问题解决。",
            "辅助稿和规则推断待核实，未知影响及投入未补写。建议先独立核实案例、复核相似工单，再邀请研发估算工作量。"]) ]


def render(sections):
    html=[]
    md=["# InsightFlow · 产品洞察报告"]
    for n,(title,tag,lines) in enumerate(sections,1):
        heading=f"{n}. {title}"
        html.append(f"<section><h2>{escape(heading)} <small>{escape(tag)}</small></h2>")
        md.append(f"## {heading} · {tag}")
        for v in lines:
            link=isinstance(v,dict)
            text=v["text"] if link else v
            safe=re.sub(r"([\\\x60*_\[\]<>#|])",r"\\\1",text.replace("\n"," "))
            if link:
                html.append(f'<blockquote>{escape(text)} <a href="{escape(v["url"])}" target="_blank" rel="noreferrer">原工单 ↗</a></blockquote>')
                md.append(f'> {safe} [原工单]({v["url"]})')
            else:
                html.append("<p>"+escape(text)+"</p>")
                md.append(safe)
        html.append("</section>")
    body="".join(html)
    css="""body{max-width:880px;margin:32px auto;padding:0 24px;color:#20343e;font:15px/1.8 "Microsoft YaHei",sans-serif}
    h1{font-size:25px}h2{font-size:18px;border-top:1px solid #dce4e7;padding-top:14px;break-after:avoid}
    small,a{color:#116557}blockquote,p{overflow-wrap:anywhere;margin:8px 0;break-inside:avoid}
    blockquote{border-left:3px solid #42877e;padding-left:12px} @media print{body{margin:0;font-size:11pt}}"""
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>InsightFlow · 产品洞察报告</title><style>'+css+'</style><body><h1>InsightFlow · 产品洞察报告</h1>'+body+'</body></html>'
    return dict(body=body,html=page,md="\n\n".join(md)+"\n")
