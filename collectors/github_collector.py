"""GitHub 官方 REST 搜索。按月缓存脱敏页，串行请求，失败后重跑同一命令即可。"""
import argparse
import calendar
from datetime import date, datetime, timezone
import json
from pathlib import Path
import socket
import time
from urllib import request, parse, error
from .filters import PRODUCTS, parse_issue

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / "local" / "public-v1"
DEFAULT = {"Dify":150,"RAGFlow":100,"FastGPT":100}
API = "https://api.github.com/search/issues"
RULE = "1.0"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")


def save(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=1),encoding="utf-8")
    tmp.replace(path)


def log(folder, message):
    line = f"{now()} {message}"
    print(line,flush=True)
    folder.mkdir(parents=True,exist_ok=True)
    with (folder/"采集.log").open("a",encoding="utf-8") as f:
        f.write(line+"\n")


def windows(start,end):
    current=date.fromisoformat(start)
    stop=date.fromisoformat(end)
    if stop<current:
        raise ValueError("结束日期早于起始日期")
    while current<=stop:
        last=min(stop,current.replace(day=calendar.monthrange(current.year,current.month)[1]))
        yield str(current),str(last)
        current=date.fromordinal(last.toordinal()+1)


class Client:
    def __init__(self,folder=HOME,sleep=time.sleep,open_url=request.urlopen):
        self.folder,self.sleep,self.open_url=folder,sleep,open_url
        self.wait_until=0

    def get(self, query, page=1, order="desc"):
        url=API+"?"+parse.urlencode(dict(q=query,sort="created",order=order,per_page=100,page=page))
        req=request.Request(url, headers={"User-Agent":"InsightFlow-public-issues","Accept":"application/vnd.github+json"})
        for attempt in range(4):
            delay=self.wait_until-time.time()
            if delay>0:
                self.sleep(delay)
            self.wait_until=time.time()+7
            try:
                with self.open_url(req,timeout=45) as r:
                    result=json.load(r)
                    if r.headers.get("X-RateLimit-Remaining")=="0":
                        self.wait_until=max(self.wait_until,int(r.headers["X-RateLimit-Reset"])+2)
                    if result.get("incomplete_results") or not isinstance(result.get("items"),list):
                        raise OSError("搜索结果不完整")
                    return result
            except error.HTTPError as exc:
                if exc.code in (403,429):
                    wait=max(int(exc.headers.get("Retry-After") or 0),
                             int(exc.headers.get("X-RateLimit-Reset") or 0)+2-time.time())
                    if wait<=0:
                        wait=60*(2**attempt)
                    log(self.folder,f"访问受限 HTTP {exc.code}，按响应头等待 {int(wait)+1} 秒")
                    self.wait_until=max(self.wait_until,time.time()+wait+1)
                elif 500<=exc.code<600:
                    log(self.folder,f"暂时性 HTTP {exc.code}，准备重试")
                    self.wait_until=max(self.wait_until,time.time()+2**(attempt+1))
                else:
                    raise RuntimeError(f"GitHub HTTP {exc.code}，请检查仓库及查询参数") from None
            except (OSError,socket.timeout,ValueError) as exc:
                log(self.folder,f"请求或解析未完成 {type(exc).__name__}，第 {attempt+1} 次")
                self.wait_until=max(self.wait_until,time.time()+2**(attempt+1))
        raise RuntimeError("本页暂时不可用。已完成页保留，稍后重跑。")


def collect(repo,start,end,goal,folder=HOME,pages=1,refresh=False,client=None):
    product=PRODUCTS[repo]
    client=client or Client(folder)
    paths=[]
    for left,right in windows(start,end):
        query=f"repo:{repo} is:issue created:{left}..{right}"
        for page in range(1,pages+1):
            path=folder/"cache"/product/f"{left}_{right}_{page}.json"
            if path.exists() and not refresh:
                data=json.loads(path.read_text("utf-8"))
                if data.get("rule")!=RULE:
                    raise ValueError("缓存规则版本不同，请使用 --refresh")
            else:
                result=client.get(query,page)
                stamp=now()
                entries=[]
                for item in result["items"]:
                    reason,row=parse_issue(item,repo,stamp,left,right)
                    entries.append(dict(number=item.get("number"),reason=reason,row=row))
                data=dict(query=query,page=page,rule=RULE,stamp=stamp,available=result["total_count"],entries=entries)
                save(path,data)
                log(folder,f"{product} {left}..{right} 第 {page} 页，返回 {len(entries)}，初筛通过 {sum(bool(e['row']) for e in entries)}，目标 {goal}")
            paths.append(path)
            if page*100>=min(1000,data["available"]) or len(data["entries"])<100:
                break
    return paths


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo",choices=PRODUCTS)
    parser.add_argument("--start",default="2026-01-01")
    parser.add_argument("--end",default=str(date.today()))
    parser.add_argument("--target",type=int)
    parser.add_argument("--pages",type=int,choices=range(1,11),default=1,help="每月最多请求页数")
    parser.add_argument("--refresh",action="store_true",help="重取指定时间区间内的数据页")
    parser.add_argument("--folder",default="public-v1")
    a=parser.parse_args()
    if not a.folder.isascii() or not a.folder.replace("-","").replace("_","").isalnum():
        parser.error("目录名仅允许英文、数字、下划线和短横线")
    if a.target is not None and a.target<1:
        parser.error("目标数量必须为正数")
    folder=ROOT/"local"/a.folder
    manifest=folder/"采集范围.json"
    config=json.loads(manifest.read_text("utf-8")) if manifest.exists() else {}
    client=Client(folder)
    for repo in ([a.repo] if a.repo else PRODUCTS):
        goal=a.target or DEFAULT[PRODUCTS[repo]]
        files=collect(repo,a.start,a.end,goal,folder,a.pages,a.refresh,client)
        previous=config.get(repo,{}).get("files",[])
        # 按月替换本次覆盖的页，其他月份仍保留。局部月份更新时应提供完整月份。
        months={p.name[:7] for p in files}
        paths=[p for p in previous if Path(p).name[:7] not in months]+[p.relative_to(folder).as_posix() for p in files]
        config[repo]={"goal":goal,"files":sorted(paths)}
        save(manifest,config)
    log(folder,"下载完成。执行 python -m collectors.dataset_builder 进行定额抽样与质量检查。")


if __name__=="__main__":
    main()
