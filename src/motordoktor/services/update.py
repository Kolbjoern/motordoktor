"""Signed updates, from GitHub or a file. Works without a window.

An update is one file: a line of JSON that describes the version, a line with the signature of
that line, and the package. The description contains the checksum of the package, so the signature
covers everything. Only the first two lines are needed to show what the update is.
"""

import base64
import binascii
import hashlib
import http.client
import json
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import IO

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from motordoktor.platform.installation import SYSTEM, BusyError, clean_environment, locked
from motordoktor.services.versions import Installation, is_newer
from motordoktor.storage.database import StorageError

LATEST_RELEASE = "https://api.github.com/repos/Kolbjoern/motordoktor/releases/latest"
VERSION = re.compile(r"\d{1,6}\.\d{1,6}\.\d{1,6}", re.ASCII)
PURPOSE = b"motordoktor update 1\n"  # signed too, so that a signature cannot be used elsewhere
LONGEST_LINE = 100_000
CHUNK = 256 * 1024
NETWORK_TIMEOUT = 10.0
START_TEST_TIME = 60.0
SPARE_SPACE = 100_000_000
UNFINISHED = ".unpacking-"  # the launcher removes these too


class UpdateError(Exception):
    """Nothing has been changed. The key says which text to show."""

    def __init__(self, key: str, detail: str = "") -> None:
        super().__init__(f"{key}: {detail}")
        self.key = key


@dataclass(frozen=True)
class Manifest:
    version: str
    system: str
    launcher: int  # the oldest one it works with
    size: int
    unpacked_size: int
    sha256: str
    changes: str


@dataclass(frozen=True)
class Offer:
    """An update with a correct signature that this computer can use."""

    manifest: Manifest
    open: Callable[[], IO[bytes]]


def signed_manifest(manifest: Manifest, key: Ed25519PrivateKey) -> bytes:
    """Return the first two lines of an update file."""
    line = json.dumps(asdict(manifest)).encode()
    return line + b"\n" + base64.b64encode(key.sign(PURPOSE + line)) + b"\n"


def read_manifest(file: IO[bytes], public_key: str) -> Manifest:
    """Read the first two lines. Nothing in them is used before the signature is checked."""
    line = file.readline(LONGEST_LINE).removesuffix(b"\n")
    signature = file.readline(LONGEST_LINE).removesuffix(b"\n")
    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key))
        key.verify(base64.b64decode(signature, validate=True), PURPOSE + line)
        manifest = Manifest(**json.loads(line))
    except (InvalidSignature, binascii.Error, ValueError, TypeError) as error:
        raise UpdateError("signature", repr(error)) from error
    if not VERSION.fullmatch(manifest.version):
        raise UpdateError("signature", "invalid version number")
    return manifest


class Updater:
    def __init__(
        self, installation: Installation, public_key: str, back_up: Callable[[str], object]
    ) -> None:
        """`back_up` gets the number of the new version, and is called right before the switch."""
        self._installation = installation
        self._public_key = public_key
        self._back_up = back_up

    def from_file(self, path: Path) -> Offer:
        try:
            return self._offer(lambda: open(path, "rb"))
        except OSError as error:
            raise UpdateError("file", str(error)) from error

    def from_github(self, address: str = LATEST_RELEASE) -> Offer | None:
        """Return None if there is nothing newer."""
        try:
            with _open(address) as reply:
                release = json.load(reply)
            version = release["tag_name"].removeprefix("v")
            if not VERSION.fullmatch(version):
                raise ValueError("unknown kind of release")
            if not is_newer(version, self._installation.running):
                return None
            name = f"motordoktor-{version}-{SYSTEM}.update"
            urls = [a["browser_download_url"] for a in release["assets"] if a["name"] == name]
            if not urls:
                raise UpdateError("not_ready", name)
            return self._offer(lambda: _open(urls[0]))
        except urllib.error.HTTPError as error:
            if error.code == 404 and error.url == address:
                return None  # nothing has been published
            raise UpdateError("network", str(error)) from error
        except (OSError, http.client.HTTPException) as error:
            raise UpdateError("network", str(error)) from error
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise UpdateError("network", f"unexpected answer: {error!r}") from error

    def _offer(self, open_file: Callable[[], IO[bytes]]) -> Offer:
        with open_file() as file:
            manifest = read_manifest(file, self._public_key)
        if manifest.system != SYSTEM:
            raise UpdateError("system", manifest.system)
        if not is_newer(manifest.version, self._installation.running):
            raise UpdateError("not_newer", manifest.version)
        if manifest.launcher > self._installation.launcher:
            raise UpdateError("launcher", str(manifest.launcher))
        return Offer(manifest, open_file)

    def install(
        self,
        offer: Offer,
        progress: Callable[[int], None],
        is_cancelled: Callable[[], bool],
    ) -> None:
        """Install next to the running version, which is not touched. Then restart to use it.

        Reports the progress of the copying in percent, and then 100 while the rest is done.
        """
        try:
            with locked(self._installation.directory / "update-lock", wait=False):
                for leftover in self._installation.versions.glob(UNFINISHED + "*"):
                    shutil.rmtree(leftover, ignore_errors=True)
                needed = offer.manifest.size + offer.manifest.unpacked_size + SPARE_SPACE
                if shutil.disk_usage(self._installation.versions).free < needed:
                    raise UpdateError("space")
                with tempfile.TemporaryDirectory(
                    prefix=UNFINISHED, dir=self._installation.versions, ignore_cleanup_errors=True
                ) as name:
                    self._install(offer, Path(name), progress, is_cancelled)
        except BusyError as error:
            raise UpdateError("busy") from error
        except OSError as error:
            raise UpdateError("disk", str(error)) from error

    def _install(
        self,
        offer: Offer,
        folder: Path,
        progress: Callable[[int], None],
        is_cancelled: Callable[[], bool],
    ) -> None:
        package = folder / "package.tar.gz"
        self._fetch(offer, package, progress, is_cancelled)
        program = folder / "program"
        try:
            with tarfile.open(package, "r:gz") as archive:
                archive.extractall(program, filter="data")
            content = json.loads((program / "package.json").read_text("utf-8"))
        except (EOFError, tarfile.TarError, ValueError) as error:
            raise UpdateError("damaged", str(error)) from error
        expected = (offer.manifest.version, offer.manifest.launcher)
        if (content.get("version"), content.get("launcher")) != expected:
            raise UpdateError("damaged", "the package is not what the description says")
        _start_test(program / "motordoktor", is_cancelled)
        try:
            self._back_up(offer.manifest.version)
        except (OSError, StorageError) as error:
            raise UpdateError("backup", str(error)) from error
        if not self._installation.add(program, offer.manifest.version):
            raise UpdateError("busy")

    def _fetch(
        self,
        offer: Offer,
        target: Path,
        progress: Callable[[int], None],
        is_cancelled: Callable[[], bool],
    ) -> None:
        """Copy the package to this disk, and check it."""
        manifest = offer.manifest
        checksum = hashlib.sha256()
        copied = 0
        with open(target, "wb") as output:
            try:
                source = offer.open()
            except (OSError, http.client.HTTPException) as error:
                raise UpdateError("interrupted", str(error)) from error
            with source:
                try:
                    if read_manifest(source, self._public_key) != manifest:
                        raise UpdateError("damaged", "the file was changed after it was checked")
                except (OSError, http.client.HTTPException) as error:
                    raise UpdateError("interrupted", str(error)) from error
                while copied < manifest.size:
                    if is_cancelled():
                        raise UpdateError("cancelled")
                    try:
                        data = source.read(min(CHUNK, manifest.size - copied))
                    except (OSError, http.client.HTTPException) as error:
                        raise UpdateError("interrupted", str(error)) from error
                    if not data:
                        raise UpdateError("interrupted", f"{copied} of {manifest.size} bytes")
                    checksum.update(data)
                    output.write(data)
                    copied += len(data)
                    progress(copied * 100 // manifest.size)
        if checksum.hexdigest() != manifest.sha256:
            raise UpdateError("damaged", "wrong checksum")


def _open(address: str) -> http.client.HTTPResponse:
    request = urllib.request.Request(address, headers={"User-Agent": "motordoktor"})
    reply = urllib.request.urlopen(request, timeout=NETWORK_TIMEOUT)
    assert isinstance(reply, http.client.HTTPResponse)
    return reply


def _start_test(program: Path, is_cancelled: Callable[[], bool]) -> None:
    """Start the new version without showing it. It must open its window and then stop."""
    with tempfile.TemporaryFile() as output:
        process = subprocess.Popen(
            [program, "--start-test"],
            env=clean_environment() | {"QT_QPA_PLATFORM": "offscreen"},
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=output,
        )
        deadline = time.monotonic() + START_TEST_TIME
        try:
            while (code := process.poll()) is None:
                if is_cancelled():
                    raise UpdateError("cancelled")
                if time.monotonic() > deadline:
                    raise UpdateError("start_test", "no result in time")
                time.sleep(0.05)
        finally:
            process.kill()
            process.wait()
        if code:
            output.seek(0)
            text = output.read().decode(errors="replace")
            raise UpdateError("start_test", f"exit code {code}\n{text}")
