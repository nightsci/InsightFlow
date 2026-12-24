"""业务反馈文件解析与映射。仅解析值，不执行工作簿中的公式或链接。"""
import csv
import datetime as dt
import io
import re
import zipfile
from urllib.parse import urlsplit

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLS = 64
LABELS = {
    "external_id": "工单编号", "feedback_text": "反馈内容", "source": "来源",
    "feedback_date": "反馈日期", "product": "产品", "title": "标题", "source_url": "原始链接"
}
ALIASES = {
    "external_id": "外部工单编号 外部编号 订单编号 编号 工单号 issue_id ticket_id order_id id",
    "feedback_text": "用户反馈 问题描述 反馈 反馈原文 用户反馈原文 内容 content text summary description feedback",
    "source": "渠道 来源渠道 反馈来源 来源平台 channel platform",
    "feedback_date": "反馈时间 提交时间 创建日期 创建时间 日期 时间 date time opened_date created_at submitted_at",
    "product": "产品名称 所属产品 product_name",
    "title": "问题标题 反馈标题 subject",
    "source_url": "原帖链接 链接 原始来源 网址 url link",
}


def match(headers):
    def key(s):
        return re.sub(r"[\s_-]+", "", s.casefold())
    mapping = {}
    for name, label in LABELS.items():
        aliases = {key(x) for x in [name, label, *ALIASES[name].split()]}
        mapping[name] = next((i for i, h in enumerate(headers) if key(h) in aliases), None)
    return mapping


def template(kind):
    if kind == "csv":
        return (",".join(LABELS.values()) + "\r\n").encode("utf-8-sig")
    wb = Workbook()
    ws = wb.active
    ws.title = "反馈导入"
    ws.append(list(LABELS.values()))
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 24
    for cell, width in zip(ws[1], (22, 65, 18, 20, 20, 30, 45)):
        cell.fill = PatternFill("solid", fgColor="126755")
        cell.font = Font(name="Microsoft YaHei", bold=True, color="FFFFFF", size=11)
        ws.column_dimensions[cell.column_letter].width = width
    ws.column_dimensions["A"].number_format = "@"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def csv_rows(data):
    if b"\x00" in data or data.startswith(b"PK\x03\x04"):
        raise ValueError("文件不是文本 CSV，请检查文件类型。")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("gb18030")
        except UnicodeDecodeError:
            raise ValueError("无法识别 CSV 编码，请使用 UTF-8 或 GB18030。") from None
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    line = 1
    try:
        for values in reader:
            yield line, values, []
            line = reader.line_num + 1
    except csv.Error as e:
        raise ValueError(f"第 {line} 行 CSV 引号或字段长度异常。") from e


def cell_text(cell):
    value = cell.value
    if value is None:
        return ""
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    if isinstance(value, int) and re.fullmatch(r"0{2,64}", cell.number_format or ""):
        return str(value).zfill(len(cell.number_format))
    return str(value)


def excel_rows(ws):
    # 忽略仅由格式形成的尾部空行，保留数据中间的空行及真实行号。
    ws.reset_dimensions()
    last = 0
    for n, cells in enumerate(ws.iter_rows(), 1):
        if n > MAX_ROWS + 1 or len(cells) > MAX_COLS:
            raise ValueError("工作表超过 5000 行数据或 64 列，请分批导入。")
        values = [cell_text(c) for c in cells]
        if not any(values):
            continue
        for blank in range(last + 1, n):
            yield blank, [], []
        errors = [f"第 {i} 列含公式或错误值，请粘贴为值"
                  for i, c in enumerate(cells, 1) if c.data_type in ("f", "e")]
        yield n, values, errors
        last = n


def collect(rows, excel):
    headers, records, size = None, [], 0
    for line, values, errors in rows:
        size += sum(map(len, values))
        if len(values) > MAX_COLS or len(records) >= MAX_ROWS or size > 6_000_000:
            raise ValueError("每批最多 5000 条、64 列、600 万字符，请拆分文件。")
        if headers is None:
            while excel and values and not values[-1].strip():
                values.pop()
            if errors or not any(v.strip() for v in values) or any(len(v) > 150 for v in values):
                raise ValueError("首行应为有效的短表头，不可使用公式。")
            headers = values
            continue
        if excel and len(values) < len(headers):
            values += [""] * (len(headers) - len(values))
        if values and len(values) != len(headers) and (not excel or any(values[len(headers):])):
            errors.append("数据列数与表头不一致")
        records.append((line, values, errors))
    if not headers:
        raise ValueError("文件或工作表为空。")
    return headers, records


def parse(filename, data, sheet=0):
    if not data or len(data) > MAX_BYTES:
        raise ValueError("文件为空或大于 5 MiB。")
    if not filename or len(filename) > 255 or any(c in filename for c in "\0/\\\r\n"):
        raise ValueError("文件名无效。")
    if filename.lower().endswith(".csv"):
        return [], *collect(csv_rows(data), False)
    if not filename.lower().endswith(".xlsx"):
        raise ValueError("仅支持 .csv 和 .xlsx 文件。")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 1000 or sum(e.file_size for e in entries) > 32 * 1024**2:
                raise ValueError("工作簿解压后超过 32 MiB 或条目过多。")
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
        try:
            names = [ws.title for ws in wb.worksheets]
            if type(sheet) is not int or not 0 <= sheet < len(names):
                raise ValueError("工作表不存在。")
            try:
                return names, *collect(excel_rows(wb.worksheets[sheet]), True)
            except ValueError as e:
                if len(names) > 1:
                    raise SheetError(str(e), names) from e
                raise
        finally:
            wb.close()
    except (ValueError, SheetError):
        raise
    except Exception as exc:
        raise ValueError("工作簿无法读取，请检查是否损坏、加密或格式不符。") from exc


class SheetError(ValueError):
    def __init__(self, message, sheets):
        self.sheets = sheets
        super().__init__(message)


def normalize_date(text):
    if not text:
        return ""
    s = text.replace("年", "-").replace("月", "-").replace("日", "").replace("/", "-")
    m = re.fullmatch(r"(\d{4})[-.](\d{1,2})[-.](\d{1,2})([T ].+)?", s)
    if m:
        year, month, day, suffix = m.groups()
        s = f"{year}-{int(month):02}-{int(day):02}" + (suffix or "")
    if re.fullmatch(r"\d{8}", s):
        return dt.datetime.strptime(s, "%Y%m%d").date().isoformat()
    if not re.match(r"^\d{4}-\d{2}-\d{2}($|[T ])", s):
        raise ValueError
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).date().isoformat()


def clean(raw):
    item = {k: v.strip() for k, v in raw.items()}
    errors = []
    item["feedback_text"] = item["feedback_text"].replace("\r\n", "\n").replace("\r", "\n")
    if not item["feedback_text"]:
        errors.append("反馈内容为空")
    for key, limit in zip(LABELS, (200, 20000, 100, 64, 200, 500, 2048)):
        if len(item[key]) > limit:
            errors.append(f"{LABELS[key]}超过 {limit} 字符")
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", item[key]):
            errors.append(f"{LABELS[key]}含异常控制字符")
    item["source"] = item["source"] or "未知来源"
    try:
        item["feedback_date"] = normalize_date(item["feedback_date"])
    except ValueError:
        errors.append("无效日期，请使用 YYYY-MM-DD")
    if item["source_url"]:
        try:
            url = urlsplit(item["source_url"])
            if (url.scheme not in ("http", "https") or not url.hostname or url.username
                    or re.search(r"[\s\\]", item["source_url"])):
                raise ValueError
            _ = url.port
        except ValueError:
            errors.append("原始链接须为有效的 HTTP 或 HTTPS 地址")
    return item, errors
