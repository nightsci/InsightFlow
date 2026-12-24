"""浏览器端到端测试，只运行临时快照，拒绝模型调用。"""
from contextlib import ExitStack,closing
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
import sqlite3
import os
import subprocess

import app
import core


def run():
    out=core.ROOT/"local"/"final"
    out.mkdir(exist_ok=True,parents=True)
    with ExitStack() as ctx:
        path=Path(ctx.enter_context(TemporaryDirectory()))/"qa.db"
        ctx.enter_context(patch.dict(os.environ,INSIGHTFLOW_LIVE="NO"))
        mock=ctx.enter_context(patch("model.completion",side_effect=AssertionError("禁止联网")))
        with closing(sqlite3.connect(core.DATABASE.as_uri()+"?mode=ro",uri=True)) as src,core.connect(path) as db:
            src.backup(db)
        srv=ctx.enter_context(app.server(dbfile=path))
        demo=ctx.enter_context(ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory="demo")))
        for server in (srv,demo):
            Thread(target=server.serve_forever,daemon=True).start()
            ctx.callback(server.shutdown)
        subprocess.run([os.environ.get("NODE_EXE","node"),"browser_final.cjs","http://"+srv.hoststring,
                        "http://127.0.0.1:"+str(demo.server_port),str(out)],check=True,timeout=160)
        mock.assert_not_called()


if __name__=="__main__":
    run()
