"""对 v0.6 实际快照临时副本进行纯离线模拟，禁止启用外部调用。"""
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


def run():
    out=core.ROOT/"local"/"v07"
    out.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory() as folder, patch.dict(os.environ,INSIGHTFLOW_LIVE="NO"), \
            patch("model.completion",side_effect=AssertionError("禁止外部请求")) as provider:
        path=Path(folder)/"snapshot.db"
        with closing(sqlite3.connect(core.DATABASE.as_uri()+"?mode=ro",uri=True)) as src,core.connect(path) as db:
            src.backup(db)
            assert db.execute("SELECT count(*) FROM lab_run").fetchone()[0]==0
            old=[tuple(r) for r in db.execute("SELECT * FROM annotation_event")]
        with app.server(dbfile=path) as srv:
            thread=threading.Thread(target=srv.serve_forever,daemon=True)
            thread.start()
            try:
                subprocess.run([os.environ.get("NODE_EXE","node"),"browser_preflight.cjs",
                                "http://"+srv.hoststring,str(out)],check=True,timeout=150)
            finally:
                srv.shutdown()
                thread.join()
        provider.assert_not_called()
        with core.connect(path) as db:
            assert db.execute("SELECT count(*) FROM lab_call WHERE status='通过' AND result IS NULL").fetchone()[0]==290
            assert not db.execute("SELECT * FROM lab_response").fetchone()
            assert not db.execute("SELECT * FROM dev_access").fetchone()
            assert old==[tuple(r) for r in db.execute("SELECT * FROM annotation_event")]
            assert db.execute("SELECT frozen_at FROM annotation_plan").fetchone()[0] is None


if __name__=="__main__":
    run()
