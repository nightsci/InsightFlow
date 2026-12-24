"""仅使用临时教学库。禁止联网，浏览器只访问本地测试服务。"""
import os
from pathlib import Path
import subprocess
import threading
from tempfile import TemporaryDirectory
from unittest.mock import patch

import app
import core
import lab
from test_annotation import exercise, example


def main():
    out=core.ROOT/"local"/"v04"/"实验验收"
    out.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as tmp, patch.dict(os.environ,INSIGHTFLOW_LIVE="NO"), \
            patch("model.completion",side_effect=AssertionError("禁止联网")) as provider:
        path=Path(tmp)/"lab.db"
        with core.connect(path) as db:
            core.initialize(db)
            exercise(db)
            lab.seed(db,{str(i):example(db,i) for i in lab.dev(db)})
        with app.server(dbfile=path) as srv:
            thread=threading.Thread(target=srv.serve_forever,daemon=True)
            thread.start()
            try:
                subprocess.run([os.environ.get("NODE_EXE","node"),"browser_lab.cjs",
                                "http://"+srv.hoststring,str(out)],check=True,timeout=90)
            finally:
                srv.shutdown()
                thread.join()
        provider.assert_not_called()
        with core.connect(path) as db:
            assert db.execute("SELECT count(*) FROM annotation_event").fetchone()[0]==0
            assert db.execute("SELECT count(*) FROM dev_advice WHERE confirmed").fetchone()[0]==1
            assert db.execute("SELECT count(*) FROM lab_call WHERE status='通过' AND result IS NULL").fetchone()[0]==21
            assert db.execute("SELECT count(*) FROM dev_access").fetchone()[0]==20


if __name__=="__main__":
    main()
