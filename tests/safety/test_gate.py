import ast
from pathlib import Path

import pytest

from motordoktor.adapter.elm327 import SETUP, Elm327
from motordoktor.connection.log import CommunicationLog
from motordoktor.connection.port import TcpConnection
from motordoktor.safety.gate import ADAPTER_COMMANDS, ApprovedCommand, BlockedCommandError
from tests.helpers import FakeAdapter, read_log, sent

SOURCE = Path(__file__).parents[2] / "src" / "motordoktor"


@pytest.mark.parametrize(
    "text", ["03", "07", "0A", "0100", "010C", "020200", "0902", "ATI", "ATRV", "STDI"]
)
def test_reading_is_approved(text: str) -> None:
    assert ApprovedCommand(text).text == text


@pytest.mark.parametrize(
    "text",
    [
        "04",  # clear codes
        "0 4", "04 ", "\t04", "04\r", "04\n", "03\r04", "03\n", "\r", "", " ",
        "05", "06", "08", "0800", "10", "1003", "11", "14FFFFFF", "2701", "2E1234", "22F190",
        "2F", "31", "34", "3E00", "2101", "85",
        "01", "0100 ", "010", "01000C", "0a", "09", "031",
        "ATPP00SV01", "ATSP00", "ATSP6", "ATSH7E0", "ATM1", "ATBRD23", "AT@3X", "ATMA", "atz",
        "AT Z", "STI", "STSN", "STSBR9600", "ATBRD23\r", "\uff10\uff13",
    ],
)  # fmt: skip
def test_everything_else_is_blocked(text: str) -> None:
    with pytest.raises(BlockedCommandError):
        ApprovedCommand(text)


def test_every_short_request_outside_the_list_is_blocked() -> None:
    allowed = {"03", "07", "0A"} | {f"{s}{p:02X}" for s in ("01", "09") for p in range(256)}
    texts = [f"{n:02X}" for n in range(0x100)] + [f"{n:04X}" for n in range(0x10000)]
    for text in texts:
        try:
            ApprovedCommand(text)
        except BlockedCommandError:
            assert text not in allowed
        else:
            assert text in allowed


def test_setup_uses_approved_commands_only() -> None:
    assert set(SETUP) < ADAPTER_COMMANDS


def test_blocked_request_never_reaches_the_connection(tmp_path: Path) -> None:
    server = FakeAdapter()
    connection = TcpConnection("127.0.0.1", server.port, CommunicationLog(tmp_path, "test"))
    adapter = Elm327(connection, lambda: False)
    adapter.set_up()
    assert adapter.find_car() is None
    before = list(server.received)
    with pytest.raises(BlockedCommandError):
        adapter.request("04")
    with pytest.raises(TypeError):
        connection.send("04")  # type: ignore[arg-type]
    adapter.request("03")
    connection.close()
    server.close()

    assert server.received == [*before, "03"]
    records = read_log(tmp_path)
    assert "04" not in sent(records)
    assert [r["text"] for r in records if r.get("event") == "blocked"] == ["04"]


def test_only_the_connection_layer_can_reach_a_port() -> None:
    """`_write` sends without a check, so only the checked and logged `send` may use it."""
    for path in SOURCE.rglob("*.py"):
        if path.parent.name == "connection":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            elif isinstance(node, ast.Attribute):
                assert node.attr not in ("_write", "_port", "__setattr__"), path
                continue
            else:
                continue
            assert not {n.split(".")[0] for n in names} & {"serial", "socket"}, path


def test_lower_layers_do_not_need_a_window() -> None:
    for path in SOURCE.rglob("*.py"):
        if path.parent.name != "ui" and path.name not in ("app.py", "__main__.py"):
            assert "PySide6" not in path.read_text(encoding="utf-8"), path
