"""Signed updates, with small scripts in place of the real program and a separate test key."""

import contextlib
import hashlib
import http.server
import io
import json
import subprocess
import sys
import tarfile
import threading
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import IO, Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from launcher import launcher
from motordoktor.platform.installation import locked
from motordoktor.services import release_key, update, versions
from motordoktor.services.update import (
    Manifest,
    Offer,
    UpdateError,
    Updater,
    read_manifest,
    signed_manifest,
)
from motordoktor.services.versions import Installation
from motordoktor.storage.database import StorageError

KEY = Ed25519PrivateKey.generate()  # never accepted by a real version
PUBLIC_KEY = KEY.public_key().public_bytes_raw().hex()
WORKS = 'touch "${MOTORDOKTOR_STARTED:-/dev/null}"'


def package(version: str, script: str = WORKS, says: str | None = None) -> bytes:
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as archive:
        for name, text, mode in (
            ("package.json", json.dumps({"version": says or version, "launcher": 2}), 0o644),
            ("motordoktor", f"#!/bin/sh\n{script}\n", 0o755),
        ):
            member = tarfile.TarInfo(f"./{name}")
            member.size, member.mode = len(text), mode
            archive.addfile(member, io.BytesIO(text.encode()))
    return output.getvalue()


def manifest(version: str, content: bytes, **values: Any) -> Manifest:
    standard = Manifest(
        version, "linux-x86_64", 2, len(content), 1000, hashlib.sha256(content).hexdigest(), "New."
    )
    return replace(standard, **values)


def update_file(version: str, script: str = WORKS, **values: Any) -> bytes:
    content = package(version, script)
    return signed_manifest(manifest(version, content, **values), KEY) + content


def snapshot(directory: Path) -> dict[str, bytes]:
    """Everything that decides which version is used."""
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file() and "lock" not in path.name
    }


@pytest.fixture
def directory(tmp_path: Path) -> Path:
    """Where the launcher has put version 0.3.0."""
    folder = tmp_path / "opt"
    folder.mkdir()
    path = folder / "motordoktor-0.3.0-linux-x86_64.tar.gz"
    path.write_bytes(package("0.3.0"))
    installed = launcher.Versions(tmp_path / "share" / "motordoktor-app")
    launcher.prepare(installed, ("0.3.0", path))
    return installed.directory


@pytest.fixture
def installation(directory: Path) -> Installation:
    return Installation(directory, launcher.LAUNCHER_VERSION, running="0.3.0")


@pytest.fixture
def updater(installation: Installation) -> Updater:
    return Updater(installation, PUBLIC_KEY, lambda _: None)


def install(updater: Updater, offer: Offer) -> list[int]:
    progress: list[int] = []
    updater.install(offer, progress.append, lambda: False)
    return progress


def from_bytes(updater: Updater, content: bytes, tmp_path: Path) -> Offer:
    path = tmp_path / "chosen.update"
    path.write_bytes(content)
    return updater.from_file(path)


def test_the_launcher_and_the_program_agree(updater: Updater) -> None:
    assert versions.RESTART == launcher.RESTART
    assert update.UNFINISHED == launcher.UNFINISHED


def test_update_from_a_file(updater: Updater, directory: Path, tmp_path: Path) -> None:
    offer = from_bytes(updater, update_file("0.3.1"), tmp_path)
    assert (offer.manifest.version, offer.manifest.changes) == ("0.3.1", "New.")
    assert install(updater, offer)[-1] == 100
    installed = launcher.Versions(directory)
    assert (installed.current, installed.previous, installed.is_on_trial) == (
        "0.3.1", "0.3.0", True,
    )  # fmt: skip
    assert installed.installed() == ["0.3.0", "0.3.1"]
    assert not list((directory / "versions").glob(".*"))


def test_backup_is_made_right_before_the_switch(
    installation: Installation, directory: Path, tmp_path: Path
) -> None:
    made: list[tuple[str, str | None]] = []

    def back_up(version: str) -> None:
        made.append((version, launcher.Versions(directory).current))

    updater = Updater(installation, PUBLIC_KEY, back_up)
    with pytest.raises(UpdateError, match="start_test"):
        install(updater, from_bytes(updater, update_file("0.3.1", "exit 1"), tmp_path))
    assert made == []  # one that is refused does not push out an earlier backup
    install(updater, from_bytes(updater, update_file("0.3.1"), tmp_path))
    assert made == [("0.3.1", "0.3.0")]


@pytest.mark.parametrize("error", [OSError("full"), StorageError("failed")])
def test_no_update_without_a_backup(
    installation: Installation, directory: Path, tmp_path: Path, error: Exception
) -> None:
    def fail(_: str) -> None:
        raise error

    updater = Updater(installation, PUBLIC_KEY, fail)
    before = snapshot(directory)
    with pytest.raises(UpdateError, match="backup"):
        install(updater, from_bytes(updater, update_file("0.3.1"), tmp_path))
    assert snapshot(directory) == before


def test_go_back_and_update_again(updater: Updater, directory: Path, tmp_path: Path) -> None:
    offer = from_bytes(updater, update_file("0.3.1"), tmp_path)
    install(updater, offer)
    installed = launcher.Versions(directory)
    installed.confirm("0.3.1")

    newer = Installation(directory, 2, running="0.3.1")
    assert newer.can_go_back_to == "0.3.0"
    assert newer.go_back()
    assert (installed.current, installed.previous) == ("0.3.0", "0.3.1")
    installed.confirm("0.3.0")

    assert Installation(directory, 2, running="0.3.0").can_go_back_to is None  # not forward
    install(updater, offer)
    assert installed.current == "0.3.1"


def test_no_way_back_to_a_version_that_cannot_update(
    updater: Updater, directory: Path, tmp_path: Path
) -> None:
    install(updater, from_bytes(updater, update_file("0.3.1"), tmp_path))
    newer = Installation(directory, 2, running="0.3.1")
    assert newer.can_go_back_to == "0.3.0"
    old = directory / "versions" / "0.3.0" / "package.json"
    old.write_text('{"version": "0.3.0", "launcher": 1}')
    assert newer.can_go_back_to is None
    assert not newer.go_back()


def flip(content: bytes, position: int) -> bytes:
    changed = bytearray(content)
    changed[position] ^= 1
    return bytes(changed)


def signed_by_another(version: str) -> bytes:
    content = package(version)
    return signed_manifest(manifest(version, content), Ed25519PrivateKey.generate()) + content


GOOD = update_file("0.3.1")
FIRST, SECOND, _ = GOOD.split(b"\n", 2)


@pytest.mark.parametrize(
    ("content", "key"),
    [
        pytest.param(signed_by_another("0.3.1"), "signature", id="another key"),
        pytest.param(flip(GOOD, 15), "signature", id="changed description"),
        pytest.param(GOOD.replace(b"New.", b"Old.", 1), "signature", id="changed text"),
        pytest.param(FIRST + b"\n\n" + package("0.3.1"), "signature", id="no signature"),
        pytest.param(b"", "signature", id="empty"),
        pytest.param(b"\n\n", "signature", id="empty lines"),
        pytest.param(package("0.3.1"), "signature", id="only the package"),
        pytest.param(GOOD[:20], "signature", id="cut in the description"),
        pytest.param(update_file("0.3.0"), "not_newer", id="same version"),
        pytest.param(update_file("0.2.9"), "not_newer", id="older version"),
        pytest.param(update_file("0.3.1", launcher=3), "launcher", id="launcher too old"),
        pytest.param(update_file("0.3.1", system="windows"), "system", id="another system"),
        pytest.param(update_file("../../x"), "signature", id="unsafe version number"),
        pytest.param(flip(GOOD, len(GOOD) - 30), "damaged", id="changed package"),
        pytest.param(GOOD[:-30], "interrupted", id="cut in the package"),
        pytest.param(update_file("0.3.1", unpacked_size=10**15), "space", id="full disk"),
        pytest.param(update_file("0.3.1", "exit 1"), "start_test", id="does not start"),
        pytest.param(update_file("0.3.1", "kill -SEGV $$"), "start_test", id="crashes"),
    ],
)
def test_refused_update_changes_nothing(
    updater: Updater, directory: Path, tmp_path: Path, content: bytes, key: str
) -> None:
    before = snapshot(directory)
    with pytest.raises(UpdateError) as error:
        install(updater, from_bytes(updater, content, tmp_path))
    assert error.value.key == key
    assert snapshot(directory) == before


def test_package_with_another_version_inside(
    updater: Updater, directory: Path, tmp_path: Path
) -> None:
    content = package("0.3.1", says="0.3.2")
    file = signed_manifest(manifest("0.3.1", content), KEY) + content
    before = snapshot(directory)
    with pytest.raises(UpdateError, match="damaged"):
        install(updater, from_bytes(updater, file, tmp_path))
    assert snapshot(directory) == before


def test_missing_file(updater: Updater, tmp_path: Path) -> None:
    with pytest.raises(UpdateError, match="file"):
        updater.from_file(tmp_path / "missing.update")


def test_file_replaced_after_it_was_shown(
    updater: Updater, directory: Path, tmp_path: Path
) -> None:
    offer = from_bytes(updater, update_file("0.3.1"), tmp_path)
    (tmp_path / "chosen.update").write_bytes(update_file("0.3.2"))
    with pytest.raises(UpdateError, match="damaged"):
        install(updater, offer)
    assert launcher.Versions(directory).current == "0.3.0"


def test_unplugged_usb_drive(updater: Updater, directory: Path, tmp_path: Path) -> None:
    offer = from_bytes(updater, update_file("0.3.1"), tmp_path)

    class Unplugged(io.BytesIO):
        def read(self, size: int | None = -1, /) -> bytes:
            raise OSError(5, "Input/output error")

    before = snapshot(directory)
    with pytest.raises(UpdateError, match="interrupted"):
        install(updater, replace(offer, open=lambda: Unplugged(update_file("0.3.1"))))
    assert snapshot(directory) == before


@pytest.mark.parametrize("during", ["copying", "start test"])
def test_cancel(updater: Updater, directory: Path, tmp_path: Path, during: str) -> None:
    before = snapshot(directory)
    offer = from_bytes(updater, update_file("0.3.1", "exec sleep 60"), tmp_path)
    copied: list[int] = []
    with pytest.raises(UpdateError, match="cancelled"):
        updater.install(offer, copied.append, lambda: during == "copying" or bool(copied))
    assert bool(copied) == (during == "start test")
    assert snapshot(directory) == before


def test_start_test_that_hangs(
    updater: Updater, directory: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(update, "START_TEST_TIME", 0.2)
    with pytest.raises(UpdateError, match="start_test"):
        install(updater, from_bytes(updater, update_file("0.3.1", "exec sleep 60"), tmp_path))
    assert launcher.Versions(directory).current == "0.3.0"


def test_leftovers_from_a_power_cut_are_removed(
    updater: Updater, directory: Path, tmp_path: Path
) -> None:
    leftover = directory / "versions" / ".unpacking-x"
    leftover.mkdir()
    (leftover / "package.tar.gz").write_bytes(b"half")
    assert launcher.Versions(directory).installed() == ["0.3.0"]
    install(updater, from_bytes(updater, update_file("0.3.1"), tmp_path))
    assert not leftover.exists()


def test_another_window(updater: Updater, directory: Path, tmp_path: Path) -> None:
    offer = from_bytes(updater, update_file("0.3.1"), tmp_path)
    with locked(directory / "update-lock"), pytest.raises(UpdateError, match="busy"):
        install(updater, offer)
    install(updater, offer)
    with pytest.raises(UpdateError, match="busy"):  # this window still runs 0.3.0
        install(updater, from_bytes(updater, update_file("0.3.2"), tmp_path))
    assert launcher.Versions(directory).current == "0.3.1"


def test_no_key_accepts_nothing() -> None:
    with pytest.raises(UpdateError, match="signature"):
        read_manifest(io.BytesIO(GOOD), "")
    with pytest.raises(UpdateError, match="signature"):
        read_manifest(io.BytesIO(GOOD), release_key.RELEASE_KEY)


# The launcher, the program and the update together


PROGRAM = """
if [ "$1" = --start-test ]; then exit 0; fi
echo "{version}" >>"$XDG_DATA_HOME/starts"
{action}
"""


def test_update_restart_and_automatic_return(tmp_path: Path) -> None:
    """0.3.0 updates to 0.3.1, which updates to a broken 0.3.2, which returns to 0.3.1."""
    share = tmp_path / "share"
    folder = tmp_path / "opt"
    folder.mkdir()
    updating = f"""
touch "$MOTORDOKTOR_STARTED"
{sys.executable} {Path(__file__)} "$MOTORDOKTOR_VERSIONS" {{version}} {{new}} || exit 1
exit 10
"""
    works = 'touch "$MOTORDOKTOR_STARTED"; [ -e "$XDG_DATA_HOME/done" ] && exit 0\n'
    script = PROGRAM.format(version="0.3.0", action=updating.format(version="0.3.0", new="0.3.1"))
    (folder / "motordoktor-0.3.0-linux-x86_64.tar.gz").write_bytes(package("0.3.0", script))
    share.mkdir()
    last = works + 'touch "$XDG_DATA_HOME/done"' + updating.format(version="0.3.1", new="0.3.2")
    for version, action in (("0.3.1", last), ("0.3.2", "echo broken >&2; exit 1")):
        content = update_file(version, PROGRAM.format(version=version, action=action))
        (share / f"{version}.update").write_bytes(content)
    (share / "key").write_text(PUBLIC_KEY)
    (folder / "launcher.py").write_bytes(Path(launcher.__file__).read_bytes())
    process = subprocess.run(
        [sys.executable, folder / "launcher.py"],
        env={"XDG_DATA_HOME": str(share), "PATH": "/usr/bin:/bin", "HOME": str(share),
             "PYTHONPATH": ":".join(sys.path), "DISPLAY": "", "WAYLAND_DISPLAY": ""},
        capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    assert process.returncode == 0, process.stderr
    assert (share / "starts").read_text().split() == ["0.3.0", "0.3.1", "0.3.2", "0.3.1"]
    expected = launcher.TEXTS["nb"]["returned"].format(failed="0.3.2", version="0.3.1")
    assert expected in process.stderr
    assert (share / "motordoktor-app/failed-start.log").read_text() == "broken\n"
    installed = launcher.Versions(share / "motordoktor-app")
    assert installed.installed() == ["0.3.0", "0.3.1"]
    assert (installed.current, installed.previous) == ("0.3.1", "0.3.0")


# GitHub, with a server on this computer


class GitHub:
    """Answers like GitHub does. `sent` is how much of each file is sent before hanging up."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.tag = "v0.3.1"
        self.sent: int | None = None
        self.requests: list[str] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                outer.requests.append(self.path)
                name = self.path.removeprefix("/")
                content = outer.release() if name == "latest" else outer.files.get(name)
                if content is None or not outer.files:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                with contextlib.suppress(OSError):
                    self.wfile.write(content if name == "latest" else content[: outer.sent])

            def log_message(self, *_: object) -> None:
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def release(self) -> bytes:
        assets = [
            {"name": name, "browser_download_url": f"{self.address}/{name}"} for name in self.files
        ]
        return json.dumps({"tag_name": self.tag, "assets": assets}).encode()

    def publish(self, version: str, content: bytes) -> None:
        self.tag = f"v{version}"
        self.files = {f"motordoktor-{version}-linux-x86_64.update": content}

    def close(self) -> None:
        self.server.shutdown()  # can be repeated
        self.server.server_close()


@pytest.fixture
def github() -> Iterator[GitHub]:
    server = GitHub()
    yield server
    server.close()


def test_update_from_github(updater: Updater, directory: Path, github: GitHub) -> None:
    github.publish("0.3.1", update_file("0.3.1"))
    offer = updater.from_github(github.address + "/latest")
    assert offer
    install(updater, offer)
    assert launcher.Versions(directory).current == "0.3.1"


def test_nothing_newer_on_github(updater: Updater, github: GitHub) -> None:
    assert updater.from_github(github.address + "/latest") is None  # nothing published
    github.publish("0.3.0", update_file("0.3.0"))
    assert updater.from_github(github.address + "/latest") is None
    assert github.requests == ["/latest"] * 2


def test_unsigned_release_is_not_ready(updater: Updater, github: GitHub) -> None:
    github.publish("0.3.1", b"")
    github.files = {"motordoktor_0.3.1_amd64.deb": b"x"}
    with pytest.raises(UpdateError, match="not_ready"):
        updater.from_github(github.address + "/latest")


def test_interrupted_download_changes_nothing(
    updater: Updater, directory: Path, github: GitHub
) -> None:
    content = update_file("0.3.1")
    github.publish("0.3.1", content)
    offer = updater.from_github(github.address + "/latest")
    assert offer
    before = snapshot(directory)
    for sent in (0, 10, len(content) - 20):
        github.sent = sent
        with pytest.raises(UpdateError) as error:
            install(updater, offer)
        assert error.value.key in ("interrupted", "signature")
        assert snapshot(directory) == before
    github.close()
    with pytest.raises(UpdateError, match="interrupted"):
        install(updater, offer)
    assert snapshot(directory) == before


@pytest.mark.parametrize("answer", [b"", b"[]", b"{}", b'{"tag_name": 3}', b'{"tag_name": "x"}'])
def test_strange_answer(updater: Updater, monkeypatch: pytest.MonkeyPatch, answer: bytes) -> None:
    def reply(_: str) -> IO[bytes]:
        return io.BytesIO(answer)

    monkeypatch.setattr(update, "_open", reply)
    with pytest.raises(UpdateError, match="network"):
        updater.from_github()


def test_no_internet(updater: Updater) -> None:
    with pytest.raises(UpdateError, match="network"):
        updater.from_github("http://127.0.0.1:9/latest")


if __name__ == "__main__":  # the made-up program in the test above updates itself with this
    app, running, new = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    this = Updater(Installation(app, 2, running), (app.parent / "key").read_text(), print)
    install(this, this.from_file(app.parent / f"{new}.update"))
