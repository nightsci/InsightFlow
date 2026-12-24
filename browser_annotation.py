"""Chrome 写入只针对教学演练库。只读截图使用本地快照的临时副本。"""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import threading

import app
import core
from test_annotation import exercise


def run():
    out=core.ROOT/"local"/"v04"/"截图"
    out.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory() as folder:
        for mode in ["exercise","snapshot"]:
            path=Path(folder)/(mode+".db")
            if mode=="exercise":
                with core.connect(path) as db:
                    core.initialize(db)
                    exercise(db)
            else:
                if not core.DATABASE.exists():
                    continue
                with closing(sqlite3.connect(core.DATABASE.as_uri()+"?mode=ro",uri=True)) as src,closing(sqlite3.connect(path)) as dst:
                    src.backup(dst)
                with core.connect(path) as db:
                    if not db.execute("SELECT count(*) FROM sample_candidate").fetchone()[0]:
                        continue
                    before=db.execute("SELECT COUNT(*) FROM annotation_event").fetchone()[0] if db.execute(
                        "SELECT name FROM sqlite_master WHERE name='annotation_event'").fetchone() else 0
            with app.server(dbfile=path) as srv:
                t=threading.Thread(target=srv.serve_forever,daemon=True)
                t.start()
                try:
                    subprocess.run([os.environ.get("NODE_EXE","node"),"browser_annotation.cjs",
                                    "http://"+srv.hoststring,str(out),mode],check=True,timeout=120)
                finally:
                    srv.shutdown()
                    t.join()
            with core.connect(path) as db:
                events=db.execute("SELECT count(*) FROM annotation_event").fetchone()[0]
                if mode=="snapshot":
                    assert events==before
                else:
                    assert events>0
                print(mode,"临时库事件数",events)


if __name__=="__main__":
    run()
