"""在独立目录准备审核过的静态文件，不上传任何内容。"""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parent
SITE = {"index.html", "style.css", "data.js", "demo.js", "report.html", "report.pdf", "report.md", ".nojekyll"}


def stage():
    config = json.loads((ROOT / "pages.json").read_text("utf8"))
    if set(config["files"]) != SITE or (config["branch"], config["path"]) != ("gh-pages", "/"):
        raise ValueError("站点配置超出范围")
    content = {}
    for name, expected in config["files"].items():
        source = ROOT / "demo" / name
        if source.resolve() != source:
            raise ValueError("不接受链接文件")
        data = source.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"请先审核变更并更新指纹 {name}")
        content[name] = data
    dest = ROOT / "local" / "pages"
    if dest.resolve() != dest or (dest.exists() and any(dest.iterdir())):
        raise ValueError("请为发布准备空目录 local/pages")
    dest.mkdir(parents=True, exist_ok=True)
    for name, data in content.items():
        (dest / name).write_bytes(data)
    return len(content)


if __name__ == "__main__":
    print("已核验并暂存", stage(), "份静态文件")
