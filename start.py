"""Set up the project's Python environment and open the original workbench."""

import hashlib
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQUIREMENTS = ROOT / "requirements.txt"


def prepare() -> int:
    if sys.version_info < (3, 10):
        raise RuntimeError("Please install Python 3.10 or newer.")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    directory = Path(os.getenv("REFERENCE_BOARD_ENV_DIR") or ROOT / ".venv").resolve()
    python = directory / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        print("Creating the local Python environment…", flush=True)
        venv.EnvBuilder(with_pip=True).create(directory)
    stamp = directory / "refboard-requirements.sha256"
    digest = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()
    if not stamp.is_file() or stamp.read_text(encoding="ascii").strip() != digest:
        print("Installing dependencies. This runs on the first start…", flush=True)
        subprocess.run(
            [str(python), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(REQUIREMENTS)],
            check=True,
        )
        stamp.write_text(digest + "\n", encoding="ascii")
    return subprocess.call([str(python), str(Path(__file__)), "--serve", *sys.argv[1:]], cwd=ROOT)


def bound_socket() -> socket.socket:
    for port in range(8000, 8021):
        local = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            local.bind(("127.0.0.1", port))
            local.listen(128)
            return local
        except OSError:
            local.close()
    raise RuntimeError("All local ports from 8000 to 8020 are in use.")


def open_workbench(address: str) -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    until = time.monotonic() + 30
    while time.monotonic() < until:
        try:
            with opener.open(address, timeout=1):
                webbrowser.open(address)
                return
        except (OSError, urllib.error.URLError):
            time.sleep(0.3)


def serve() -> None:
    import uvicorn

    with bound_socket() as local:
        port = local.getsockname()[1]
        address = f"http://127.0.0.1:{port}/"
        print(f"Reference Board Finder: {address}", flush=True)
        if "--no-browser" not in sys.argv:
            threading.Thread(target=open_workbench, args=(address,), daemon=True).start()
        config = uvicorn.Config("app.main:app", host="127.0.0.1", port=port)
        uvicorn.Server(config).run(sockets=[local])


if __name__ == "__main__":
    try:
        if "--serve" in sys.argv:
            serve()
        else:
            raise SystemExit(prepare())
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        print(f"Startup failed: {error}", file=sys.stderr)
        raise SystemExit(1)
