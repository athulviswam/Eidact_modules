"""Pitot as a desktop app: double-click and it runs, nothing else to install.

What happens when it opens:
  1. A private Postgres starts inside the app, with its data in ~/Library/Pitot
     (or ~/.pitot elsewhere). Nothing is shared with any other program.
  2. The first time, it creates the demo client with the demo accounts and
     builds the demo data (about a minute).
  3. The web server and the worker start inside the app, on this computer only.
  4. Pitot opens in its own window. Closing the window stops everything.

Run from source:   python desktop/pitot_app.py
Open in a browser: PITOT_BROWSER=1 python desktop/pitot_app.py
"""
import logging
import os
import socket
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

APP = "Pitot"
if not getattr(sys, "frozen", False):           # run from source: the eidact package sits one folder up
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def data_root() -> Path:
    home = Path.home()
    root = home / "Library" / APP if sys.platform == "darwin" else home / ".pitot"
    if " " in str(root):          # the embedded database can't use a folder with spaces
        root = Path("/tmp") / f"pitot-{os.getuid()}"
    return Path(os.environ.get("PITOT_HOME", root))


ROOT = data_root()
ROOT.mkdir(parents=True, exist_ok=True)
LOG = ROOT / "pitot.log"
logging.basicConfig(filename=LOG, level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("pitot")
if getattr(sys, "frozen", False):          # no Terminal behind a packaged app: everything goes to the log
    sys.stdout = sys.stderr = open(LOG, "a", buffering=1, encoding="utf-8")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_database() -> tuple[object, str]:
    import pgserver
    import psycopg
    srv = pgserver.get_server(ROOT / "db", cleanup_mode="stop")
    with psycopg.connect(srv.get_uri(), autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname = 'eidact'").fetchone():
            c.execute("CREATE DATABASE eidact")
    return srv, srv.get_uri("eidact")


def worker_loop(stop: threading.Event):
    from eidact import worker
    from eidact.settings import TIMEZONE
    from zoneinfo import ZoneInfo
    last = 0.0
    while not stop.is_set():
        try:
            if time.time() - last > 60:
                worker.queue_nightly(__import__("datetime").datetime.now(ZoneInfo(TIMEZONE)))
                last = time.time()
            if worker.run_one():
                continue
        except Exception:
            log.error("worker: %s", traceback.format_exc())
        stop.wait(2)


def main():
    log.info("starting %s, data in %s", APP, ROOT)
    srv, url = start_database()
    os.environ.update({
        "DATABASE_URL": url,
        "EIDACT_DATA": str(ROOT / "data"),
        "EIDACT_ENV": "local",               # a private app on one computer: demo accounts on, HTTPS cookie off
        "EIDACT_SECURE_COOKIES": "0",
        "EIDACT_SEED_DEMO": os.environ.get("EIDACT_SEED_DEMO", "1"),
        "EIDACT_SHOW_DEMO_LOGINS": os.environ.get("EIDACT_SHOW_DEMO_LOGINS", "1"),
    })
    import uvicorn
    from eidact import tenants
    from eidact.api import app
    from eidact.pg import close, migrate

    migrate()
    if os.environ["EIDACT_SEED_DEMO"] == "1":
        tenants.ensure_demo()                # first run only: demo client, accounts, files, first build

    stop = threading.Event()
    threading.Thread(target=worker_loop, args=(stop,), daemon=True, name="worker").start()

    port = int(os.environ.get("PITOT_PORT") or free_port())
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on"))
    threading.Thread(target=server.run, daemon=True, name="web").start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    address = f"http://127.0.0.1:{port}/"
    log.info("ready at %s", address)

    def shutdown():
        stop.set()
        server.should_exit = True
        time.sleep(0.5)
        close()
        try:
            srv.cleanup()
        except Exception:
            pass
        log.info("stopped")

    window = None
    if not os.environ.get("PITOT_BROWSER"):
        try:
            import webview
            webview.settings["ALLOW_DOWNLOADS"] = True      # the CSV for the ERP team
            window = webview.create_window(APP, address, width=1440, height=920, min_size=(1000, 680))
        except Exception:
            log.warning("no app window available, using the browser: %s", traceback.format_exc())
    if window is not None:
        webview.start()                      # returns when the window closes
        shutdown()
        return
    print(f"Pitot is running at {address}  (Ctrl+C to stop)", flush=True)
    if not os.environ.get("PITOT_NO_OPEN"):
        webbrowser.open(address)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        shutdown()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log.error("could not start: %s", traceback.format_exc())
        raise
