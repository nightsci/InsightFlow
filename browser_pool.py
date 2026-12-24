"""Playwright 只改临时副本，不在正式库上保存验收动作。"""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import threading
from unittest.mock import patch

import app
import core
import demand


def main(source):
    out=core.ROOT/"local"/"v051"/"截图"
    out.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory() as folder, patch.dict(os.environ,INSIGHTFLOW_LIVE="NO"), \
            patch("model.completion",side_effect=AssertionError("禁止联网")) as provider:
        path=Path(folder)/"browser.db"
        with closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True)) as src,core.connect(path) as dst:
            src.backup(dst)
            core.initialize(dst)
            original=demand.latest(dst)
            assert original and demand.dispatch(dst,{"op":"home"})["items"]
        with app.server(dbfile=path) as srv:
            thread=threading.Thread(target=srv.serve_forever,daemon=True)
            thread.start()
            try:
                subprocess.run([os.environ.get("NODE_EXE","node"),"browser_pool.cjs",
                                "http://"+srv.hoststring,str(out)],check=True,timeout=120)
            finally:
                srv.shutdown()
                thread.join()
        provider.assert_not_called()
        with core.connect(path) as db:
            assert demand.latest(db)==original+6
            assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=Path,default=core.DATABASE)
    main(p.parse_args().source)
