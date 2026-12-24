"""可选的真实浏览器验收。需要 Node.js、Playwright 与 Chrome；只启动临时数据库服务。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import threading
import os

import app
import demo_files


def main():
    out = Path("local/验收截图").resolve()
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder:
        base = demo_files.generate(Path(folder))
        with app.server(dbfile=Path(folder)/"browser.sqlite3") as srv:
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                subprocess.run([os.environ.get("NODE_EXE","node"),"browser_check.cjs",
                                "http://"+srv.hoststring, str(base), str(out)],check=True,timeout=150)
            finally:
                srv.shutdown()
                t.join()


if __name__ == "__main__":
    main()
