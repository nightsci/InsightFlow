"""按已选报告范围生成可选的模型解释，默认离线预览。"""
import argparse
from contextlib import closing
import sqlite3
import analytics
import core
import lab
import live_lab
import preflight
import validation


def preview(filters):
    with closing(sqlite3.connect(core.DATABASE.as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        db.execute("BEGIN")
        _,rows,_=analytics.scope(db,filters)
    if not rows:
        raise ValueError("样本为空，不能生成模型建议。")
    data=validation.facts(rows)
    req=validation.body(data)
    reserve=preflight.reserve(req,lab.PRICES[req["model"]])
    print("样本",len(rows),"仅发送产品、类型、模块、影响四组计数，单次预留",reserve,"元。")
    if validation.report_path(req).exists():
        print("已登记过本次请求，禁止重复调用。", "有可用建议。" if validation.lookup(rows) else "请使用本地模板。")
        return
    if reserve>.10:
        raise ValueError("超出报告单次限额。")
    return data,rows


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in analytics.FILTERS:
        p.add_argument("--"+k,default="")
    p.add_argument("--request",action="store_true",help="启用本机交互确认")
    opts=vars(p.parse_args())
    request=opts.pop("request")
    plan=preview(opts)
    if not plan or not request:
        return
    data,rows=plan
    if input("将产生额外费用。输入 YES 确认发送一次，不重试，其他输入取消。").strip()!="YES":
        return
    live_lab.enable()
    validation.generate(data,scoped=True)
    print("请刷新对应范围的分析报告并选择模型建议。" if validation.lookup(rows) else "无合规建议，使用本地模板。")


if __name__=="__main__":
    try:
        main()
    except (ValueError,sqlite3.Error,OSError,EOFError,KeyboardInterrupt):
        raise SystemExit("未获得有效建议，请检查本地数据与筛选范围，使用模板报告。")
