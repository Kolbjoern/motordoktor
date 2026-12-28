"""A small made-up adapter that answers over TCP, for replies the emulator cannot give."""

import contextlib
import json
import socket
import threading
from pathlib import Path
from typing import Any

from motordoktor.diagnostics.codes import CodesByUnit
from motordoktor.diagnostics.results import Failure
from motordoktor.services.session import Session


def frame(digits: str, unit: str = "7E8") -> str:
    """A short answer as the adapter shows it. Written whole, some look like a VIN to the check."""
    return f"{unit}{len(digits) // 2:02X}{digits}"


SETUP_REPLIES = {
    "ATZ": "\r\rELM327 v1.5\r\r>",
    "ATE0": "ATE0\rOK\r\r>",
    "0100": "SEARCHING...\r7E8064100BE3FA81300\r\r>",
    "ATDPN": "A6\r\r>",
    "ATI": "ELM327 v1.5\r\r>",
    "ATRV": "12.4V\r\r>",
    "STDI": "?\r\r>",
    "0120": "7E80641200000000000\r\r>",
    "0900": "7E80649000000000000\r\r>",  # no VIN
    "07": "7E8024700\r\r>",
    "0101": f"{frame('4101000EA100')}\r\r>",  # a diesel without codes, and every test finished
    "020200": "7E8054202000000\r\r>",  # no freeze frame
    "0A": "7E8024A00\r\r>",
}
CONNECTING = [
    "ATZ", "ATE0", "ATL0", "ATS0", "ATM0", "ATH1", "ATSP0", "STDI", "ATRV", "0100", "ATDPN",
]  # fmt: skip
SILENCE = ""  # receive the command and never answer
HANG_UP = None  # close the connection instead of answering


class FakeAdapter:
    def __init__(self, replies: dict[str, str | None] | None = None) -> None:
        self.replies: dict[str, str | None] = SETUP_REPLIES | (replies or {})
        self.received: list[str] = []
        self._server = socket.create_server(("127.0.0.1", 0))
        self.port: int = self._server.getsockname()[1]
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while True:
            try:
                client, _ = self._server.accept()
            except OSError:
                return
            with client:
                self._serve(client)

    def _serve(self, client: socket.socket) -> None:
        waiting = b""
        while True:
            try:
                data = client.recv(1024)
            except OSError:
                return
            if not data:
                return
            waiting += data
            while b"\r" in waiting:
                line, _, waiting = waiting.partition(b"\r")
                command = line.decode()
                self.received.append(command)
                reply = self.replies.get(command, "OK\r\r>")
                if reply is None:
                    return
                # First, so that the next question cannot come before a change made there
                self.answered(command)
                client.sendall(reply.encode("latin-1"))

    def answered(self, command: str) -> None:
        """Something a test may want to happen between two questions."""

    def close(self) -> None:
        # Closing alone does not wake the thread, which would keep the port open.
        with contextlib.suppress(OSError):
            self._server.shutdown(socket.SHUT_RDWR)
        self._server.close()
        self._thread.join(5)


def read_stored(session: Session) -> CodesByUnit | Failure:
    return session.read_codes()["stored"]


def read_log(directory: Path) -> list[dict[str, Any]]:
    """Return the records from the only log in the directory."""
    (path,) = directory.glob("*/*.jsonl")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def sent(records: list[dict[str, Any]]) -> list[str]:
    return [r["text"].removesuffix("\r") for r in records if r.get("dir") == "tx"]
