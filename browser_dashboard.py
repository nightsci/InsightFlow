"""对当前真实快照的临时副本进行端到端验收，打印和下载结果仅写入 local。"""
from contextlib import closing
from pathlib import Path
import os
import sqlite3
import subprocess
import threading
from tempfile import TemporaryDirectory
from unittest.mock import patch

import app
import core


def run():
    out=core.ROOT/"local"/"v06"
    out.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory() as tmp, patch.dict(os.environ,INSIGHTFLOW_LIVE="NO"), \
            patch("model.completion",side_effect=AssertionError("禁止外部调用")) as provider:
        path=Path(tmp)/"snapshot.db"
        with closing(sqlite3.connect(core.DATABASE.as_uri()+"?mode=ro",uri=True)) as src,core.connect(path) as db:
            src.backup(db)
            before=[tuple(r) for r in db.execute("SELECT * FROM annotation_event")]
        with app.server(dbfile=path) as srv:
            worker=threading.Thread(target=srv.serve_forever,daemon=True)
            worker.start()
            try:
                subprocess.run([os.environ.get("NODE_EXE","node"),"browser_dashboard.cjs",
                                "http://"+srv.hoststring,str(out)],check=True,timeout=150)
            finally:
                srv.shutdown()
                worker.join()
        provider.assert_not_called()
        with core.connect(path) as db:
            assert before==[tuple(r) for r in db.execute("SELECT * FROM annotation_event")]
            assert db.execute("SELECT frozen_at FROM annotation_plan").fetchone()[0] is None


if __name__=="__main__":
    run()
