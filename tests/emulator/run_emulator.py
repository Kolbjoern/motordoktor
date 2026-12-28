"""Starts ELM327-emulator with chosen fault codes. For development only.

    python tests/emulator/run_emulator.py [--car NAME] [--port 35000] [--delay SECONDS] [CODE ...]

Codes are written as they are sent, so 0133 is P0133 and C100 is U0100. Without codes, the
emulated car has none. The delay makes reading codes slow, to try stopping it halfway. The cars have
made-up VINs, and the car called no-vin does not give any.
"""

import argparse
import socket
import threading
import time
from typing import Any

from elm import Elm, obd_message

# Made up, and with only letters. The first three say who made the car. The emulator's own VINs are
# not used: it answers with one of two at random, as if the car was changed all the time.
CARS = {
    "toyota": "JTM" + "MADEUPTESTCAR" + "A",
    "caddy-2014": "WV2" + "MADEUPTESTCAR" + "B",
    "caddy-2016": "WV2" + "MADEUPTESTCAR" + "C",
    "volvo": "YV1" + "MADEUPTESTCAR" + "D",
    "no-vin": None,
}


def is_listening(server: socket.socket | None) -> bool:
    try:
        return bool(server and server.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN))
    except OSError:  # closed again, because the port was not free
        return False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=35000)
    parser.add_argument("--delay", type=float, default=0)
    parser.add_argument("--car", choices=CARS, default="toyota")
    parser.add_argument("codes", nargs="*")
    options = parser.parse_args()

    obd_message.DTC_STORED[:] = options.codes
    vin = CARS[options.car]
    for scenario in obd_message.ObdMessage.values():
        if vin is None:
            scenario.pop("VIN", None)
        elif "VIN" in scenario:
            scenario["VIN"]["Response"] = obd_message.PA(f"01 {vin.encode().hex(' ').upper()}")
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
        what = f"Codes: {options.codes or 'none'}. Car: {options.car}."
        print(f"Emulator on 127.0.0.1:{options.port}. {what}")
        print("Stop with Ctrl+C.", flush=True)
        threading.Event().wait()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
