"""仅用临时教学库、离线响应和真实 Chrome 验证 V3 界面。"""
import os
import subprocess
import threading
from unittest.mock import patch

import app
import test_v3


def run():
    case=test_v3.ThirdVersion("test_three_way")
    case.setUpClass()
    try:
        case.setUp()
        # 测试夹具已替换模型与网络方法。模拟三版已有响应，页面仅允许模拟运行。
        for v in ("V1","V2","V3"):
            case.run_one(prompt=v)
        with patch.dict(os.environ,INSIGHTFLOW_LIVE="NO"),app.server(dbfile=case.file) as srv:
            thread=threading.Thread(target=srv.serve_forever,daemon=True)
            thread.start()
            try:
                subprocess.run([os.environ.get("NODE_EXE","node"),"browser_v3.cjs",
                                "http://"+srv.hoststring],check=True,timeout=90)
            finally:
                srv.shutdown()
                thread.join()
        assert case.provider.call_count==3
    finally:
        case.doCleanups()
        case.tearDownClass()


if __name__=="__main__":
    run()
