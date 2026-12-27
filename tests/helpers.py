"""A small made-up adapter that answers over TCP, for replies the emulator cannot give."""

import contextlib
import json
import socket
import threading
from pathlib import Path
from typing import Any

SETUP_REPLIES = {
    "ATZ": "\r\rELM327 v1.5\r\r>",
    "ATE0": "ATE0\rOK\r\r>",
    "0100": "SEARCHING...\r7E8064100BE3FA813\r\r>",
    "ATDPN": "A6\r\r>",
}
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
                client.sendall(reply.encode("latin-1"))

    def close(self) -> None:
        # Closing alone does not wake the thread, which would keep the port open.
        with contextlib.suppress(OSError):
            self._server.shutdown(socket.SHUT_RDWR)
        self._server.close()
        self._thread.join(5)


def read_log(directory: Path) -> list[dict[str, Any]]:
    """Return the records from the only log in the directory."""
    (path,) = directory.glob("*/*.jsonl")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def sent(records: list[dict[str, Any]]) -> list[str]:
    return [r["text"].removesuffix("\r") for r in records if r.get("dir") == "tx"]
