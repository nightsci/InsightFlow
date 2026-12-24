"""运行 python app.py 后在本机浏览器操作。"""
import argparse
import json
import secrets
import webbrowser
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import sqlite3
from urllib.parse import parse_qsl, unquote, urlsplit
import core
import feedback_files
import imports
import annotation
import evaluation
import demand
import analytics


class App(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self, body, mime="application/json", status=200, filename=None):
        if not isinstance(body,bytes):
            body = json.dumps(body,ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
        self.send_header("Referrer-Policy","no-referrer")
        if filename or mime == "text/csv":
            self.send_header("Content-Disposition",f'attachment; filename="{filename or "InsightFlow.csv"}"')
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def valid(self):
        return self.headers.get("Host")==self.server.hoststring

    def do_GET(self):
        if not self.valid():
            return self.reply({},status=403)
        files = {"/manage.js":("manage.js","text/javascript"),"/manage.css":("manage.css","text/css"),"/feedback":("index.html","text/html"),"/ui.js":("ui.js","text/javascript"),"/style.css":("style.css","text/css")}
        files.update({"/annotate":("annotate.html","text/html"),"/annotate.js":("annotate.js","text/javascript"),
                      "/annotate.css":("annotate.css","text/css")})
        files.update({"/lab":("lab.html","text/html"),"/lab.js":("lab.js","text/javascript")})
        files.update({"/pool":("pool.html","text/html"),"/pool.js":("pool.js","text/javascript"),
                      "/pool.css":("pool.css","text/css")})
        screens={"/":"overview","/overview":"overview","/insights":"insights","/reports":"reports"}
        files.update({url:("dashboard.html","text/html") for url in screens})
        files.update({"/dashboard.js":("dashboard.js","text/javascript"),"/dashboard.css":("dashboard.css","text/css")})
        if self.path=="/lab/home":
            with core.connect(self.server.dbfile) as db:
                db.execute("BEGIN")
                return self.reply(evaluation.home(db))
        if self.path in files:
            filename,mime = files[self.path]
            body=(core.ROOT/"ui"/filename).read_bytes().replace(b"__TOKEN__",self.server.token.encode())
            if mime=="text/html":
                root=core.ROOT/"ui"
                active="/" if self.path=="/overview" else self.path
                nav=(root/"navigation.html").read_text("utf8")
                home=' id="home"' if active in ("/lab","/annotate") else ""
                nav=nav.replace('<a href="'+active+'"><svg','<a aria-current="page"'+home+' href="'+active+'"><svg')
                style="<style>"+(root/"shared.css").read_text("utf8")+"</style>"
                body=body.replace(b"<!--NAV-->",nav.encode()).replace(b"</head>",style.encode()+b"</head>")
                body=body.replace(b"__SCREEN__",screens.get(self.path,"").encode())
            if mime=="text/html" and self.server.dbfile is not None:
                body=body.replace(b"<!--MODE-->",'<div class="sandbox">临时演练库 · 数据与正式库隔离，关闭服务后清空</div>'.encode())
            return self.reply(body,mime)
        if self.path=="/favicon.ico":
            return self.reply(b'',"image/x-icon",204)
        parts = urlsplit(self.path)
        params = dict(parse_qsl(parts.query))
        if parts.path in ("/annotation/home","/annotation/item","/annotation/export"):
            try:
                with core.connect(self.server.dbfile) as db:
                    db.execute("BEGIN")
                    if parts.path=="/annotation/home":
                        return self.reply(annotation.overview(db))
                    if parts.path=="/annotation/item":
                        return self.reply(annotation.detail(db,params["id"]))
                    data,mime,name=annotation.export(db,params.get("team"),params["kind"])
                    return self.reply(data,mime,filename=name)
            except (KeyError,TypeError,ValueError) as e:
                return self.reply({"error":str(e) if isinstance(e,ValueError) else "参数无效"},status=400)
        if parts.path in ("/template.csv","/template.xlsx"):
            kind = parts.path.split(".")[-1]
            mime = "text/csv" if kind=="csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            return self.reply(feedback_files.template(kind),mime,filename="InsightFlow_template."+kind)
        if parts.path in ("/manage","/report","/exceptions.csv"):
            try:
                with core.connect(self.server.dbfile) as db:
                    db.execute("BEGIN")
                    if parts.path=="/manage":
                        return self.reply(imports.manage(db,params))
                    batch = core.issue_number(params["batch"])
                    if parts.path=="/report":
                        return self.reply(imports.report(db,batch))
                    return self.reply(imports.exceptions(db,batch),"text/csv",filename=f"exceptions_{batch}.csv")
            except (KeyError,TypeError,ValueError,sqlite3.Error):
                return self.reply({"error":"请检查筛选条件、日期范围或批次编号。"},status=400)
        with core.connect(self.server.dbfile) as db:
            if self.path=="/state":
                return self.reply(core.state(db))
            if self.path=="/export.csv":
                return self.reply(core.csv_output(db),"text/csv")
        self.reply({},status=404)

    def upload(self, length):
        if not 0 < length <= feedback_files.MAX_BYTES:
            return self.reply({"error":"文件为空或超过 5 MiB。"},status=413)
        name = unquote(self.headers.get("X-Filename",""))
        options = json.loads(self.headers.get("X-Options","{}"))
        data = self.rfile.read(length)
        if len(data) != length or not isinstance(options, dict):
            raise ValueError("上传内容不完整。")
        with core.connect(self.server.dbfile) as db:
            result = imports.process(db,self.path.split("/")[-1],name,data,options,self.server.import_secret)
        self.reply(result)

    def discard_body(self):
        # Windows 关闭有未读数据的连接可能丢失错误响应。只限时丢弃小请求，不解析或写入。
        try:
            size=int(self.headers.get("Content-Length","0"))
            if 0<size<=1048576:
                self.connection.settimeout(2)
                self.rfile.read(size)
        except (ValueError,OSError):
            pass

    def do_POST(self):
        upload = self.path in ("/feedback/parse","/feedback/preview","/feedback/confirm")
        mime = "application/octet-stream" if upload else "application/json"
        if (not self.valid() or self.headers.get("X-Local-Token")!=self.server.token
                or self.headers.get_content_type()!=mime):
            self.discard_body()
            return self.reply({"error":"请刷新后重试。"},status=403)
        try:
            length=int(self.headers.get("Content-Length","0"))
            if upload:
                return self.upload(length)
            if not 0 < length <= 300000:
                self.discard_body()
                raise ValueError("文件不能超过 300 KB。")
            body=json.loads(self.rfile.read(length))
            if self.path=="/analytics":
                with core.connect(self.server.dbfile) as db:
                    result=analytics.dispatch(db,body)
                return self.reply(result)
            if self.path=="/pool/action":
                with core.connect(self.server.dbfile) as db:
                    result=demand.dispatch(db,body)
                if isinstance(result,bytes):
                    return self.reply(result,"text/csv",filename="InsightFlow_demands.csv")
                return self.reply(result)
            if self.path=="/lab/action":
                with core.connect(self.server.dbfile) as db:
                    result=evaluation.dispatch(db,body)
                return self.reply(result)
            if self.path=="/annotation/save":
                with core.connect(self.server.dbfile) as db:
                    result=annotation.write(db,body)
                return self.reply(result)
            with core.connect(self.server.dbfile) as db:
                msg="已保存"
                if self.path=="/review":
                    core.review(db,body)
                elif self.path=="/choice":
                    core.save_choice(db,body)
                elif self.path=="/import":
                    msg="已导入 %d 条新标注"%core.import_old(db,body['csv'])
                else:
                    return self.reply({},status=404)
                result=core.state(db)
            self.reply({"msg":msg,"data":result})
        except feedback_files.SheetError as e:
            self.reply({"error":str(e),"sheets":e.sheets},status=400)
        except ValueError as e:
            self.reply({"error":str(e)},status=400)
        except (KeyError,TypeError,AttributeError,sqlite3.Error,OverflowError,RecursionError):
            self.reply({"error":"无法保存，请检查文件字段及本地数据库。"},status=400)


def server(port=0,dbfile=None):
    with core.connect(dbfile) as db:
        core.initialize(db)
    s=ThreadingHTTPServer(("127.0.0.1",port),App)
    s.dbfile=dbfile
    s.hoststring="127.0.0.1:"+str(s.server_port)
    s.token=secrets.token_hex(24)
    s.import_secret=secrets.token_hex(32)
    return s


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=0)
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--demo",action="store_true",help="使用临时数据库，关闭后自动清空")
    args=parser.parse_args()
    with ExitStack() as stack:
        dbfile = Path(stack.enter_context(TemporaryDirectory()))/"demo.db" if args.demo else None
        httpd = stack.enter_context(server(args.port,dbfile))
        url="http://"+httpd.hoststring+"/"
        print("InsightFlow   "+url+"\n请保持窗口打开，按 Ctrl+C 停止服务。",flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
