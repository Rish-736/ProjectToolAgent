"""Starts the application and opens it in the browser."""

import logging
import os
import socket
import sys
import threading
import webbrowser

import uvicorn

HOST = "127.0.0.1"


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    port = int(os.environ.get("PTA_PORT", "8765"))
    address = f"http://{HOST}:{port}"
    with socket.socket() as probe:
        if probe.connect_ex((HOST, port)) == 0:
            sys.exit(
                f"Port {port} is already in use. ProjectToolAgent may already be running: open {address}\n"
                "To use another port in PowerShell, run:  $env:PTA_PORT=8770; python -m app"
            )
    print(f"\nProjectToolAgent is running at {address}\nTo stop it, press Ctrl+C in this window.\n")
    if os.environ.get("PTA_NO_BROWSER") != "1":
        threading.Timer(1.5, webbrowser.open, [address]).start()
    uvicorn.run("app.main:app", host=HOST, port=port, log_level="warning")


if __name__ == "__main__":
    main()
