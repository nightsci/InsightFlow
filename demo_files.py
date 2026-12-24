"""生成独立的模拟验收文件，不连接数据库，不含真实用户或评测样本。"""
import csv
import io
from pathlib import Path
from openpyxl import load_workbook
from openpyxl.styles import Alignment
from feedback_files import LABELS, template

TARGET = Path(__file__).resolve().parent / "local" / "模拟验收"


def samples():
    rows = [
        ["0001","  导入文档失败\r\n    Error: bad format  ","模拟客服","2026/12/01","模拟产品","导入错误",""],
        ["0002","搜索后没有结果","模拟社区","2026-12-02","模拟产品","搜索",""],
        ["0001","导入文档失败\n    Error: bad format","模拟客服","2026-12-01","","",""],
        ["0001","导入文件后一直等待","模拟客服","2026-12-01","","",""],
        ["0003","   ","模拟客服","","","",""],
        ["0004","点击保存没有反应","模拟客服","2026-02-30","","",""],
        ["0005","搜索后没有结果","模拟社区","2026-12-03","","",""],
        ["0001","帮助页面找不到","模拟社区","2026-12-04","","",""],
        ["","缺少来源和日期的模拟记录","","","","",""],
        ["","缺少来源和日期的模拟记录","","","","",""],
        ["0010","=1+1","模拟客服","无效日期","","",""],
    ]
    for i, text in enumerate(("设置页打不开","无法切换语言","标签顺序发生变化","希望增加快捷键","进度条不更新",
                              "文件名被截断","图片加载失败","希望支持撤回","链接无法复制","希望记住排序方式",
                              "弹窗遮挡按钮","导出状态不明确","刷新后丢失筛选条件","无法恢复历史版本","表格列宽无法调整"), 11):
        rows.append([f"{i:04}",text,"模拟客服",f"2026-12-{i-5:02}","模拟产品","模拟验收",""])
    return rows


def generate(folder=TARGET):
    folder.mkdir(parents=True, exist_ok=True)
    base = folder / "模拟验收_非真实反馈"
    rows = samples()
    with base.with_suffix(".csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(LABELS.values())
        # 模拟文件也不生成可执行的电子表格公式。
        writer.writerows([["'"+v if v.startswith("=") else v for v in row] for row in rows])
    book = load_workbook(io.BytesIO(template("xlsx")))
    sheet = book.active
    sheet.title = "模拟验收数据"
    for row in rows:
        sheet.append([v.replace("\r\n", "\n") for v in row])
        text = sheet.cell(sheet.max_row,2)
        text.data_type = "s"
        text.alignment = Alignment(wrap_text=True,vertical="center")
        sheet.row_dimensions[sheet.max_row].height = 36 if "\n" in text.value else 22
    extra = book.create_sheet("模拟英文表头")
    extra.append(["ticket_id","content","channel","date"])
    extra.append(["X-001","模拟英文表头工作表的反馈","模拟邮件","2026-12-06"])
    for col, width in zip("ABCD",[20,50,22,18]):
        extra.column_dimensions[col].width = width
    book.save(base.with_suffix(".xlsx"))
    return base


if __name__ == "__main__":
    print(generate())
