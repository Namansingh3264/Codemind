"""Native Windows launcher. Owns one loopback API and one durable worker."""
import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from alembic import command
from alembic.config import Config
import uvicorn
from app.db import database


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stop", action="store_true")
    args = parser.parse_args()
    signal = database().with_name("stop.request")
    if args.stop:
        with socket.socket() as probe:
            probe.settimeout(1)
            if probe.connect_ex(("127.0.0.1",8000)) != 0:
                return
        signal.touch()
        for _ in range(200):
            if not signal.exists():
                return
            time.sleep(0.1)
        raise SystemExit("The launcher did not acknowledge stop. Check the process on port 8000.")
    if not (ROOT / "frontend/dist/index.html").exists():
        raise SystemExit("Build the frontend first. See docs/PHASE1.md.")
    hosted = bool(os.getenv("RENDER_EXTERNAL_HOSTNAME"))
    host = "0.0.0.0" if hosted else "127.0.0.1"
    port = int(os.environ["PORT"]) if hosted else 8000
    with socket.socket() as listener:
        option = socket.SO_EXCLUSIVEADDRUSE if os.name == "nt" else socket.SO_REUSEADDR
        listener.setsockopt(socket.SOL_SOCKET, option, 1)
        listener.bind((host,port))
        signal.unlink(missing_ok=True)
        command.upgrade(Config(str(ROOT / "backend/alembic.ini")), "head")
        server = uvicorn.Server(uvicorn.Config("app.main:app",host=host,port=port,access_log=False))
        worker = subprocess.Popen([sys.executable,"-m","app.worker"], cwd=ROOT / "backend",
                                  env=os.environ | {"CODEMIND_DATA_DIR":str(database().parent)})
        done = threading.Event()

        def monitor():
            while not done.wait(0.3):
                if signal.exists() or worker.poll() is not None:
                    server.should_exit = True
                    return

        threading.Thread(target=monitor,daemon=True).start()
        try:
            server.run(sockets=[listener])
        finally:
            done.set()
            if worker.poll() is None:
                worker.terminate()
            worker.wait()
            signal.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
