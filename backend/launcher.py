import ctypes
import argparse
import json
import logging
import os
import socket
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path


APP_NAME = "HuaguangRobot"
PORT = 8000
HOST = "0.0.0.0"
VERSION = "10.0.0"

LOCAL_URL = "http://127.0.0.1:8000"
HEALTH_URL = LOCAL_URL + "/api/health"


def get_app_root():
    if os.getenv("RBIDE_DATA_DIR"):
        return Path(os.environ["RBIDE_DATA_DIR"])
    local_appdata = os.environ.get("LOCALAPPDATA")

    if local_appdata:
        return Path(local_appdata) / APP_NAME

    return Path.home() / "AppData" / "Local" / APP_NAME


def prepare_environment():
    root = get_app_root()

    data_dir = root / "data"
    log_dir = root / "logs"

    data_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)

    os.environ["DATABASE_PATH"] = str(
        data_dir / "projects.sqlite3"
    )

    return root, log_dir


def setup_logging(log_dir):
    log_file = log_dir / "startup.log"

    logging.basicConfig(
        filename=str(log_file),
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )

    return log_file


def message_box(text, title="华光智能机器人编程平台"):
    try:
        ctypes.windll.user32.MessageBoxW(
            0,
            text,
            title,
            0x10,
        )
    except Exception:
        pass


def port_is_used():
    sock = socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM,
    )

    sock.settimeout(0.5)

    try:
        result = sock.connect_ex(
            ("127.0.0.1", PORT)
        )

        return result == 0

    finally:
        sock.close()


def hg_server_is_running():
    try:
        with urllib.request.urlopen(
            HEALTH_URL,
            timeout=1.5,
        ) as response:

            raw = response.read().decode("utf-8")
            data = json.loads(raw)

        return (data.get("status") == "ok"
                and data.get("version") == VERSION
                and data.get("sim_reset_revision") == "V10.4")

    except Exception:
        return False


def open_browser():
    if os.getenv("HG_NO_BROWSER") == "1":
        return

    for _ in range(80):

        if hg_server_is_running():

            logging.info(
                "Opening browser: %s",
                LOCAL_URL,
            )

            webbrowser.open(LOCAL_URL)
            return

        time.sleep(0.5)

    logging.warning(
        "Server did not become ready in time."
    )


def main():

    root, log_dir = prepare_environment()

    log_file = setup_logging(log_dir)

    logging.info(
        "RBIDEPRO V10 starting"
    )

    logging.info(
        "User data root: %s",
        root,
    )

    if hg_server_is_running():

        logging.info(
            "Existing HuaguangRobot server found."
        )

        if os.getenv("HG_NO_BROWSER") != "1":
            webbrowser.open(LOCAL_URL)

        return

    if port_is_used():

        message_box(
            "端口 8000 已被其他程序占用。\n\n"
            "请关闭占用该端口的软件，然后重新打开"
            "“华光智能机器人编程平台”。"
        )

        return

    threading.Thread(
        target=open_browser,
        daemon=True,
    ).start()

    import uvicorn
    from app.main import app

    logging.info(
        "Starting FastAPI on configured host, port %s",
        PORT,
    )

    uvicorn.run(
        app,
        host=HOST,
        port=PORT,
        log_level="warning",
        access_log=False,
        log_config=None,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--data-dir")
    args = parser.parse_args()
    PORT, HOST = args.port, args.host
    LOCAL_URL = f"http://127.0.0.1:{PORT}"
    HEALTH_URL = LOCAL_URL + "/api/health"
    if args.no_browser:
        os.environ["HG_NO_BROWSER"] = "1"
    if args.data_dir:
        os.environ["RBIDE_DATA_DIR"] = args.data_dir
    if args.self_test:
        from app.models.ir import RobotIR
        from app.main import _HG_FRONTEND_DIR
        index = _HG_FRONTEND_DIR / "index.html"
        if not index.is_file():
            raise SystemExit(2)
        import re
        for asset in re.findall(r'/assets/[^"\s]+', index.read_text(encoding="utf-8")):
            if not (_HG_FRONTEND_DIR / asset.lstrip("/")).is_file():
                raise SystemExit(3)
        raise SystemExit(0)

    try:
        main()

    except Exception as exc:

        try:
            _, log_dir = prepare_environment()
            setup_logging(log_dir)

            logging.exception(
                "Fatal startup error"
            )

        except Exception:
            pass

        message_box(
            "软件启动失败。\n\n"
            "错误信息：\n"
            f"{exc}\n\n"
            "请联系技术人员检查：\n"
            "%LOCALAPPDATA%\\HuaguangRobot\\logs\\startup.log"
        )

        traceback.print_exc()
