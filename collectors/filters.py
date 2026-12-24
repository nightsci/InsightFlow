"""筛选顺序决定互斥排除原因。命中主题仅决定是否纳入，不作为分类标签。"""
import re
from .cleaner import clean, redact, language, utc

PRODUCTS = {"langgenius/dify":"Dify", "infiniflow/ragflow":"RAGFlow", "labring/FastGPT":"FastGPT"}
VERSION = "AI产品公开反馈数据集 v1.0"
TOPIC = re.compile(
    r"upload|pars(?:e|ing)|document|pdf|file|chunk|embed|knowledge|dataset|vector|index|retriev|rag\b|"
    r"search|recall|rerank|citation|reference|hallucinat|answer|response|provider|llm|model|api\b|"
    r"token|agent|tool|workflow|chat|context|memory|conversation|node|pipeline|trigger|plugin|mcp\b|"
    r"error|fail|crash|unable|timeout|slow|latency|performance|support|feature|request|suggest|allow|"
    r"import|export|config|permission|role|access|login|account|auth|workspace|webapp|interface|"
    r"button|display|editor|page|panel|screen|dashboard|frontend|ui\b|ux\b|bug\b|image|audio|video|"
    r"上传|解析|文档|文件|分段|切片|索引|知识|向量|检索|搜索|召回|引用|回答|模型|接口|智能体|工具|工作流|"
    r"编排|节点|对话|聊天|上下文|记忆|交互|界面|页面|报错|错误|失败|无法|异常|卡顿|耗时|性能|超时|"
    r"功能|希望|建议|支持|导入|导出|配置|权限|登录|账号|应用|参数|插件|数据集|调用|响应|图片|显示", re.I)
SECURITY = re.compile(r"\b(?:CVE-\d|XSS|SSRF|RCE|CSRF|PoC\b|exploit|vulnerabilit|SQL injection|arbitrary code|remote code execution|privilege escalation|path traversal|auth(?:entication)? bypass)|漏洞|利用链|越权|绕过鉴权|任意文件读取|命令注入",re.I)
SENSITIVE = re.compile(r"PRIVATE KEY|身份证|护照号|银行卡号|家庭住址|social security number|BEGIN CERTIFICATE|data:image/[^;]+;base64",re.I)
NOISE = re.compile(r"(?i)^(\[?(?:release|chore|ci|build|bump|deps|refactor|docs-only)\b|v?\d+\.\d+\.\d+\s*$|发布公告|版本发布|招聘|加群推广)|casino|博彩|buy followers")
HEADER = re.compile(r"(?mi)^#+[^\n]*|^\s*(?:self hosted.*|cloud|docker(?: compose)?|v?\d+(?:\.\d+)+|main|latest|other|windows|linux|macos|\[[^]]+已隐去\])\s*$")


def parse_issue(item, repo, collected, start, end):
    number = item.get("number")
    if "pull_request" in item:
        return "合并请求",None
    url = f"https://github.com/{repo}/issues/{number}"
    if type(number) is not int or number<1 or item.get("html_url","").lower()!=url.lower():
        return "来源异常",None
    title = (item.get("title") or "").strip()
    body = item.get("body") or ""
    if not title or not body.strip():
        return "空标题或正文",None
    if (item.get("user") or {}).get("type")=="Bot" or NOISE.search(title):
        return "机器人或非反馈",None
    labels = [x["name"] for x in item.get("labels",[]) if isinstance(x,dict) and x.get("name")]
    if SECURITY.search("\n".join([title,*labels,body])) or any(x.lower()=="security" for x in labels):
        return "安全相关",None
    if SENSITIVE.search(title+"\n"+body):
        return "隐私风险",None
    try:
        created,updated = utc(item["created_at"]),utc(item["updated_at"])
        if not start<=created[:10]<=end or updated<created or item["state"] not in ("open","closed"):
            raise ValueError
        comments = int(item["comments"])
        if comments<0:
            raise ValueError
    except (KeyError,TypeError,AttributeError,ValueError):
        return "日期或元数据异常",None
    raw = redact(body)
    text = clean(raw)
    title = redact(title)
    prose = HEADER.sub("",text)
    info = re.sub(r"\[[^\]]*隐去\]|[\W_0-9]","",prose)
    if not text:
        return "空标题或正文",None
    if len(info)<22 and len(re.findall(r"[\u4e00-\u9fff]", info))<10:
        return "信息不足",None
    if not TOPIC.search(title+"\n"+prose):
        return "主题不匹配",None
    return "通过初筛",dict(repo=repo,product=PRODUCTS[repo],external_id=str(number),title=title,
        raw_text=raw,feedback_text=text,created_at=created,updated_at=updated,state=item["state"],
        source_url=url,labels=[redact(x) for x in labels],comments=comments,collected_at=collected,
        source="GitHub公开Issue",dataset=VERSION,language=language(text),is_long=len(text)>6000,
        is_short=len(info)<60,redacted=body!=raw or title!=item["title"])
