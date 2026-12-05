"""Start the review page without Docker, on Linux, macOS and Windows: sap-parse --page"""

import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

HOST = "127.0.0.1"  # only this computer can open the page

def _freePort(first):
    """The first free port from here on, or None after 20 of them."""
    for port in range(first, min(first + 21, 65536)):
        with socket.socket() as probe:
            if os.name != "nt":  # on Windows this option would allow a port that is in use
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

            try:
                probe.bind((HOST, port))
            except (OSError, OverflowError):
                continue

            return port

    return None

def _openWhenReady(server, address):
    while not server.started:
        if server.should_exit:
            return

        time.sleep(0.1)

    print(f"sap2data is on: {address}   (Ctrl+C turns it off)   Saved results: {os.environ['SAP_PARSE_OUT']}", file=sys.stderr)
    webbrowser.open(address)

def openPage(first=8000):
    """Serve the page until Ctrl+C. Results go to output/ in the current folder."""
    port = _freePort(first)
    if port is None:
        print(f"error: no free port from {first} on", file=sys.stderr)
        return 1

    out = Path(os.environ.setdefault("SAP_PARSE_OUT", str(Path.cwd() / "output")))
    try:
        out.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"error: the folder {out} could not be made ({type(e).__name__})", file=sys.stderr)
        return 1

    import uvicorn

    from .check_page import app

    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, log_level="warning"))
    threading.Thread(target=_openWhenReady, args=(server, f"http://localhost:{port}"), daemon=True).start()
    try:
        server.run()
    except KeyboardInterrupt:  # uvicorn has already shut down
        pass

    return 0
