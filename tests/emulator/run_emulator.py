"""Starts ELM327-emulator with chosen fault codes. For development only.

    python tests/emulator/run_emulator.py [--port 35000] [--delay SECONDS] [CODE ...]

Codes are written as they are sent, so 0133 is P0133 and C100 is U0100. Without codes, the
emulated car has none. The delay makes reading codes slow, to try stopping it halfway.
"""

import argparse
import socket
import threading
import time
from typing import Any

from elm import Elm, obd_message


def is_listening(server: socket.socket | None) -> bool:
    try:
        return bool(server and server.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN))
    except OSError:  # closed again, because the port was not free
        return False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=35000)
    parser.add_argument("--delay", type=float, default=0)
    parser.add_argument("codes", nargs="*")
    options = parser.parse_args()

    obd_message.DTC_STORED[:] = options.codes
    original = obd_message.dtc_frames

    def slow_frames(*arguments: Any) -> Any:
        time.sleep(options.delay)
        return original(*arguments)

    obd_message.dtc_frames = slow_frames
    with Elm(net_port=options.port, batch_mode=True) as emulator:
        emulator.set_sorted_obd_msg("car")
        deadline = time.monotonic() + 10
        while not is_listening(emulator.sock_inet):
            if time.monotonic() > deadline:
                raise SystemExit(f"Could not use port {options.port}. Is it already in use?")
            time.sleep(0.02)
        print(f"Emulator on 127.0.0.1:{options.port}. Codes: {options.codes or 'none'}")
        print("Stop with Ctrl+C.", flush=True)
        threading.Event().wait()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
