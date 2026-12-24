"""本机实验专用启动器。启动后仍需网页预览并确认才能请求模型。"""
import getpass
import os
import sys
import warnings

import app


def enable():
    if not os.environ.get("DEEPSEEK_API_KEY","").strip():
        if not sys.stdin.isatty():
            raise SystemExit("请在本机终端运行，不接受管道输入。")
        with warnings.catch_warnings():
            warnings.simplefilter("error",getpass.GetPassWarning)
            secret=getpass.getpass("请粘贴 DeepSeek API Key，输入不回显，回车确认，空值取消。").strip()
        if not secret:
            raise SystemExit("已取消。")
        os.environ["DEEPSEEK_API_KEY"]=secret
        del secret
    os.environ["INSIGHTFLOW_LIVE"]="YES"


def main():
    enable()
    with app.server(8767) as srv:
        print("请打开 http://127.0.0.1:8767/lab 。仅在网页核对并确认后请求。Ctrl+C 退出。",flush=True)
        srv.serve_forever()


if __name__=="__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError,getpass.GetPassWarning,EOFError,ValueError):
        raise SystemExit("无法启动。请检查本地终端、密钥格式或 8767 端口。")
