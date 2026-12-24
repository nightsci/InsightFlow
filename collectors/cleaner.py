"""只处理字符串。正文、标题和标签不触发链接访问或命令执行。"""
import re
from datetime import datetime, timezone

RULES = [
    (r"(?is)-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----", "[私钥已隐去]"),
    (r"(?i)\b(?:gh[pousr]_|github_pat_|sk[-_]|xox[baprs]-|AKIA|AIza)[a-z0-9_.-]{8,}", "[密钥已隐去]"),
    (r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", "[令牌已隐去]"),
    (r"""(?im)(?:bearer\s+|(?:authorization|(?:api|access|secret)[_-]?key|(?:access[_-]?|refresh[_-]?)?token|password|passwd|secret|cookie|密钥|密码|令牌)["' ]*\s*[:=]\s*["' ]*)(?:bearer +)?[^\s,;，}\]"']+""", "[凭据已隐去]"),
    (r"(?i)\b(?:https?|ftp|sftp|wss?|redis|postgresql|postgres|mysql|mongodb|ssh|file)://[^\s<>()\]，。]+", "[链接已隐去]"),
    (r"(?i)(?<![\w.+%-])[\w.+%-]+@[\w.-]+\.[a-z]{2,}", "[邮箱已隐去]"),
    (r"(?i)(?:[A-Z]:[\\/]Users[\\/]|/(?:home|Users)/)[^\\/\s]+", "[个人目录]"),
    (r"(?i)(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?(?![\d.])|(?:[\w-]+\.)+(?:local|lan|internal|corp|intranet|localdomain)\b|localhost(?::\d+)?", "[地址已隐去]"),
    (r"(?i)(?<!\w)(?:[0-9a-f]{1,4}:){3,}[0-9a-f:]+|(?:[0-9a-f]{1,4}:){1,4}:[a-f0-9:]+", "[地址已隐去]"),
    (r"(?i)(?<![\w.])(?:[a-z0-9-]{1,64}\.)+[a-z]{2,}(?::\d{2,5})(?!\w)", "[主机已隐去]"),
    (r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)|(?<!\d)\d{17}[\dxX](?!\d)|(?<!\d)(?!\d{4}-\d\d-\d\d\b)\+?\d[\d ()-]{8,}\d(?!\d)", "[号码已隐去]"),
    (r"(?i)(?<!\w)@[a-z0-9_-]+|(?:姓名|联系人|身份证|手机号|微信|real name|full name|user[_ -]?name)\s*[:：=]\s*[^\n,，;]+", "[身份已隐去]"),
    (r"(?i)\b[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}\b|[a-zA-Z0-9_+/=-]{36,}", "[长标识已隐去]"),
]
RULES += [
    (r"(?i)[a-z0-9_+.-]{1,90}@[a-z0-9_.-]+\.[a-z0-9]+", "[账号已隐去]"),
    (r"(?i)(?<![a-z0-9_-])(?:[a-z0-9_-]{1,64}\.)+(?:net|org|com|cn|io|cloud|dev|corp|local|internal|lan|ai|top|xyz|tech|site|vip|me)(?![a-z0-9_-])", "[域名已隐去]"),
    (r"(?i)[a-z][a-z0-9+.-]{1,15}://[^\s<>]*", "[链接已隐去]"),
    (r"(?im)(?:server_addr|host(?:name)?|private_ip|base_url|endpoint)[ '\"\t]*[:=][ '\"\t]*[a-z0-9_.-]+(?::\d+)?", "[主机已隐去]"),
]
RULES += [
    (r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)", "[地址已隐去]"),
    (r"(?i)(?:[a-z0-9_-]{1,64}\.)+(?:com|org|net|cn|local|lan|internal|corp)(?![a-z0-9_-])", "[域名已隐去]"),
    (r"\S*://[^\s]*", "[链接已隐去]"),
]
MASKS = [(re.compile(pattern), replacement) for pattern, replacement in RULES]


def redact(value):
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value or "")
    for regex, replacement in MASKS:
        text = regex.sub(replacement, text)
    return text


def clean(text):
    text = re.sub(r"<!--.*?-->", "", text.replace("\r\n","\n").replace("\r","\n"), flags=re.S)
    text = re.sub(r"!\[[^\]\n]*\]\(\[链接已隐去\]\)", "", text)
    text = re.sub(r"\[([^\]\n]+)\]\(\[链接已隐去\]\)",r"\1",text)
    text = re.sub(r"(?i)<img\b[^>]*>","",text)
    text = re.sub(r"(?im)^ *```\w* *\n\s*``` *$", "", text)
    text = re.sub(r"(?m)^\s*\[//\]:.*$|^\s*\*\*例行检查\*\*\s*$", "", text)
    text = re.sub(r"(?m)^[ \t]*\*\*([^\n*]{1,40})\*\*[ \t]*$", r"### \1", text)
    lines = []
    code = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(("~~~","```")):
            code = not code
        if not code and re.match(r"(?i)^(?:[-*] +)?\[[ xX]\]|^#+\s*(?:self checks?|checklist|自检|前置检查|确认事项)\s*$",s):
            continue
        if not code and re.fullmatch(r"(?i)(?:_?no response_?|none|n/?a|not applicable|无|暂无|请在此处填写.*|a clear and concise description.*|please (?:describe|provide|enter|fill) .{0,150})[.。]?",s):
            continue
        if not code and (not s or re.fullmatch(r"(?:\[链接已隐去\]\s*)+",s)):
            if not lines or lines[-1]=="":
                continue
            line = ""
        lines.append(line.rstrip() if not code else line)
    # 删除相邻的空模板章节，不改写预期行为和实际行为正文。
    return re.sub(r"(?m)^#{2,6} [^\n]*\n(?:[ \t]*\n)*(?=^#{2,6} |\Z)", "", "\n".join(lines)+"\n").strip()


def language(text):
    prose = re.sub(r"(?ms)^#+[^\n]*|```.*?```|\[[^]]*已隐去\]", "", text)
    prose = re.sub(r"(?m)^.*(?:Traceback|File \"|node_modules|^\\s+at |sourceMappingURL).*$","",prose)
    zh = len(re.findall(r"[\u4e00-\u9fff]",prose))
    en = len(re.findall(r"\b[a-zA-Z]{2,}\b",prose))
    return "中文" if zh>=8 and zh>=en/3 else "英文" if en>=5 else "其他/不明"


def utc(s):
    d = datetime.fromisoformat(s.replace("Z","+00:00"))
    if d.tzinfo is None:
        raise ValueError("时间缺少时区")
    return d.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")
