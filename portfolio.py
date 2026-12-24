"""把经核对的作品集 Markdown 渲染为可打印的静态报告。"""
import re
from pathlib import Path
from html import escape

def build():
    blocks=Path("demo/report.md").read_text("utf8").strip().split("\n\n")
    html=['''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAzMCAzMCI+PHJlY3Qgd2lkdGg9IjMwIiBoZWlnaHQ9IjMwIiByeD0iNiIgZmlsbD0iIzE0NmM2MyIvPjxwYXRoIGQ9Ik03IDloMTZNNyAxNWgxMU03IDIxaDciIHN0cm9rZT0id2hpdGUiIHN0cm9rZS13aWR0aD0iMyIvPjwvc3ZnPg=="><title>InsightFlow · 产品洞察报告</title>
<style>@page{size:A4;margin:16mm 17mm}
body{margin:auto;padding:28px;max-width:840px;font:15px/1.85 "Microsoft YaHei",sans-serif;color:#203748}
h1{font-size:26px}h2{border-top:1px solid #b6cbc8;padding-top:12px;font-size:19px;color:#10665e}
p{margin:10px 0}a{color:#146779}small{color:#47726e;letter-spacing:1px}
@media print{body{font-size:10.3pt;padding:0;line-height:1.68}h1{font-size:18pt}h2{font-size:13pt;margin:13px 0 6px;padding-top:6px}p{margin:6px 0}a{text-decoration:none}.next{break-before:page}}
</style></head><body><small>INSIGHTFLOW　/　产品决策研究</small>''']
    for block in blocks:
        if block.startswith("## Dify"):
            html.append('<div class="next"><small>INSIGHTFLOW　/　产品改进与验收</small></div>')
        tag="h2" if block.startswith("##") else "h1" if block.startswith("#") else "p"
        line=escape(block.lstrip("# "))
        line=re.sub(r'\[([^]]+)\]\((https://github.com/[\w/-]+)\)',r'<a href="\2">\1</a>',line)
        html.append(f"<{tag}>{line}</{tag}>")
    Path("demo/report.html").write_text("\n".join(html)+"</body></html>",encoding="utf8")


if __name__=="__main__":
    build()
