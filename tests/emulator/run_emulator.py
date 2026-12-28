"""Starts ELM327-emulator with chosen fault codes. For development only.

    python tests/emulator/run_emulator.py [--car NAME] [--port 35000] [--delay SECONDS] [CODE ...]

Codes are written as they are sent, so 0133 is P0133 and C100 is U0100. Without codes, the
emulated car has none. The first code gets a freeze frame, unless
--no-freeze-frame is used. The delay makes reading codes slow, to try stopping it halfway. The cars
have made-up VINs, and the car called no-vin does not give any.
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


# Made up: load, coolant, engine speed, road speed and fuel rail pressure, with what is supported
FREEZE_FRAME = {"00": "1818 0001", "04": "8C", "05": "7E", "0C": "2328", "0D": "50"}
FREEZE_FRAME |= {"20": "2000 0000", "23": "1770"}


def use_freeze_frame(code: str) -> None:
    """The emulator has only an empty one, and refuses the questions about it."""
    answers = {"02": code} | (FREEZE_FRAME if code != "0000" else {})
    for scenario in obd_message.ObdMessage.values():
        for name in [n for n, e in scenario.items() if str(e.get("Request")).startswith("^02")]:
            del scenario[name]
        for number, digits in answers.items():
            data = bytes.fromhex(f"42{number}00{digits}")
            scenario[f"FREEZE_{number}"] = {
                "Request": f"^02{number}00$",
                "Descr": "Freeze frame",
                "Response": obd_message.HD(obd_message.ECU_R_ADDR_E)
                + obd_message.SZ(f"{len(data):02X}")
                + obd_message.DT(data.hex(" ").upper()),
            }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=35000)
    parser.add_argument("--delay", type=float, default=0)
    parser.add_argument("--car", choices=CARS, default="toyota")
    parser.add_argument("--no-freeze-frame", action="store_true")
    parser.add_argument("codes", nargs="*")
    options = parser.parse_args()

    obd_message.DTC_STORED[:] = options.codes
    vin = CARS[options.car]
    for scenario in obd_message.ObdMessage.values():
        if vin is None:
            scenario.pop("VIN", None)
        elif "VIN" in scenario:
            scenario["VIN"]["Response"] = obd_message.PA(f"01 {vin.encode().hex(' ').upper()}")
    has_frame = bool(options.codes) and not options.no_freeze_frame
    use_freeze_frame(options.codes[0] if has_frame else "0000")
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
