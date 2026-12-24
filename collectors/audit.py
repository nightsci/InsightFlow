"""按产品随机回查 GitHub；用独立的按日升序查询核对月度降序样本。"""
from collections import defaultdict
import json
import random
from .github_collector import HOME, Client, log, save, now
from .dataset_builder import SEED, key, fingerprint
from .cleaner import redact, utc, clean


def draw(rows):
    groups=defaultdict(list)
    for r in rows:
        groups[r["repo"]].append(r)
    rng=random.Random(SEED+3)
    return [r for repo in sorted(groups) for r in rng.sample(sorted(groups[repo],key=key), min(7,len(groups[repo])))]


def check(r, item):
    return {"编号":str(item["number"])==r["external_id"] and item["html_url"].lower()==r["source_url"].lower(),
            "标题":redact(redact(item["title"].strip()))==r["title"],
            "日期":utc(item["created_at"])==r["created_at"],
            "正文":redact(redact(item["body"] or ""))==r["raw_text"] and clean(redact(redact(item["body"] or "")))==r["feedback_text"]}


def audit(folder=HOME, client=None):
    client=client or Client(folder)
    rows=json.loads((folder/"脱敏反馈.json").read_text("utf8"))
    path=folder/"抽查结果.json"
    existing=json.loads(path.read_text("utf8")) if path.exists() else {}
    chosen=draw(rows)
    result={}
    for r in chosen:
        name=key(r)
        digest=fingerprint(json.dumps(r,sort_keys=True))
        if existing.get(name,{}).get("digest")==digest and existing[name].get("pass"):
            result[name]=existing[name]
            continue
        query=f"repo:{r['repo']} is:issue created:{r['created_at'][:10]}"
        item=None
        for page in range(1,11):
            data=client.get(query,page,order="asc")
            item=next((i for i in data["items"] if str(i["number"])==r["external_id"]),None)
            if item or data["total_count"]<=page*100:
                break
        flags=check(r,item) if item else {}
        good=bool(flags) and all(flags.values())
        result[name]=dict(digest=digest,flags=flags,checked_at=now(),**{"pass":good})
        log(folder,f"独立回查 {name} {'一致' if good else '待核实'}")
        save(path,{**existing,**result})
    save(path,result)
    lines=["# GitHub 原始 Issue 抽查","",f"固定种子 {SEED+3}，按仓库分别随机抽取 7 条。独立按创建日升序重新请求 GitHub 官方搜索接口。核对仓库与编号、脱敏标题、UTC 创建时间、脱敏原文及清洗正文全文。未用评论数、标签或状态作判断。","",
           "|工单|创建日期|编号|标题|日期|正文|核对时间 UTC|","|---|---|---|---|---|---|---|"]
    for r in chosen:
        x=result[key(r)]
        checks="|".join("一致" if x["flags"].get(k) else "待核实" for k in ("编号","标题","日期","正文"))
        lines.append(f"|[{key(r)}]({r['source_url']})|{r['created_at'][:10]}|{checks}|{x['checked_at']}|")
    lines+=["",f"通过 {sum(x['pass'] for x in result.values())}/{len(result)}。核查只验证采集内容与源记录的一致性，不能证明反馈已复现、问题已解决或样本有总体代表性。"]
    (folder/"来源抽查.md").write_text("\n".join(lines),encoding="utf8")
    if not all(x["pass"] for x in result.values()):
        raise ValueError("存在待核实记录，暂停导入。")


if __name__=="__main__":
    import argparse
    from pathlib import Path
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder",type=Path,default=HOME)
    audit(parser.parse_args().folder)
