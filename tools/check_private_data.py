"""Stop VINs and registration numbers from reaching the public repository.

Usage:
    check_private_data.py staged          everything in the Git index, and the commit identity
    check_private_data.py message FILE    a commit message
    check_private_data.py history         every file and message reachable from HEAD

The owner's real VINs and registration numbers are read from a private list outside the
repository. Findings never show the value itself, because output may end up in public logs.

Uses only the standard library, so the Git hooks work without the virtual environment.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

VIN_LENGTH = 17
VIN_CHARACTERS = frozenset(b"ABCDEFGHJKLMNPRSTUVWXYZ0123456789")  # never I, O or Q
PLAIN_VIN = re.compile(r"(?<![A-Z0-9])[A-HJ-NPR-Z0-9]{17}(?![A-Z0-9])", re.IGNORECASE)

# Start of an OBD-II reply containing the VIN (service 09, value 02). A reply is split over
# several lines, with frame numbers, headers and checksums between the parts of the VIN. The
# window has room for these in the longest format.
VIN_REPLY = b"\x49\x02"
VIN_REPLY_WINDOW = 64

ESCAPE = re.compile(r"\\x|0x|\\[rnt]", re.IGNORECASE)
HEX_TOKEN = re.compile(r"(?<![0-9A-Za-z])[0-9A-Fa-f]{2,}(?![0-9A-Za-z])")

NOREPLY_DOMAIN = "@users.noreply.github.com"


class Finding(NamedTuple):
    line: int
    reason: str


def private_list_path() -> Path:
    config = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(config) / "motordoktor" / "private-data.txt"


def read_private_list(path: Path) -> list[str]:
    """Return the entries without spaces and punctuation. Lines starting with # are comments."""
    lines = path.read_text(encoding="utf-8").splitlines()
    entries = (re.sub(r"[\W_]", "", line) for line in lines if not line.lstrip().startswith("#"))
    return [entry.upper() for entry in entries if entry]


def _looks_like_vin(characters: bytes) -> bool:
    return (
        len(characters) >= VIN_LENGTH
        and any(c >= ord("A") for c in characters)
        and any(c <= ord("9") for c in characters)
    )


def _coded_bytes(text: str) -> tuple[bytes, list[int]]:
    """Return all hexadecimal bytes in the text, and the line number of each."""
    data = bytearray()
    lines: list[int] = []
    for number, line in enumerate(text.split("\n"), start=1):
        for match in HEX_TOKEN.finditer(ESCAPE.sub(" ", line)):
            token = match.group()
            # An odd length means an 11-bit CAN header such as 7E8, alone or in front of data.
            decoded = bytes.fromhex(token[len(token) % 2 :])
            data += decoded
            lines += [number] * len(decoded)
    return bytes(data), lines


def _coded_vins(data: bytes) -> Iterator[int]:
    """Yield the position of each coded VIN."""
    start = 0
    for position in range(len(data) + 1):
        if position == len(data) or data[position] not in VIN_CHARACTERS:
            if _looks_like_vin(data[start:position]):
                yield start
            start = position + 1

    position = data.find(VIN_REPLY)
    while position != -1:
        first = position + len(VIN_REPLY)
        window = data[first : first + VIN_REPLY_WINDOW]
        if _looks_like_vin(bytes(c for c in window if c in VIN_CHARACTERS)):
            yield position
        position = data.find(VIN_REPLY, first)


def scan_text(text: str, private: list[str]) -> list[Finding]:
    text = text.replace("\0", "")  # makes UTF-16 readable
    findings: set[Finding] = set()

    def add(offset: int, reason: str) -> None:
        findings.add(Finding(text.count("\n", 0, offset) + 1, reason))

    for match in PLAIN_VIN.finditer(text):
        if _looks_like_vin(match.group().upper().encode()):
            add(match.start(), "looks like a VIN")

    data, lines = _coded_bytes(text)
    for position in _coded_vins(data):
        findings.add(Finding(lines[position], "looks like a VIN in coded form"))

    for entry in private:
        spaced = r"[\W_]*".join(map(re.escape, entry))
        for match in re.finditer(rf"(?<![^\W_]){spaced}(?![^\W_])", text, re.IGNORECASE):
            add(match.start(), "is on the private list")
        position = data.upper().find(entry.encode())
        if position != -1:
            findings.add(Finding(lines[position], "is on the private list, in coded form"))

    return sorted(findings)


def _git(*arguments: str, stdin: bytes | None = None) -> bytes:
    return subprocess.run(
        ["git", *arguments], input=stdin, stdout=subprocess.PIPE, check=True
    ).stdout


def _read_objects(names: dict[str, str]) -> Iterator[tuple[str, str, bytes]]:
    """Yield name, type and content for each Git object ID in `names`."""
    output = _git("cat-file", "--batch", stdin="".join(f"{i}\n" for i in names).encode())
    position = 0
    for name in names.values():
        end = output.index(b"\n", position)
        header = output[position:end].decode().split()
        position = end + 1
        if header[-1] == "missing":  # a submodule, whose content is not in this repository
            continue
        size = int(header[2])
        yield name, header[1], output[position : position + size]
        position += size + 1


def staged_texts() -> Iterator[tuple[str, str]]:
    names: dict[str, str] = {}
    root = _git("rev-parse", "--show-toplevel").decode().rstrip("\n")
    for entry in _git("-C", root, "ls-files", "--stage", "-z").split(b"\0")[:-1]:
        details, _, raw_path = entry.partition(b"\t")
        path = os.fsdecode(raw_path)
        yield "file name", path
        names[details.split()[1].decode()] = path
    for name, _, content in _read_objects(names):
        yield name, content.decode("utf-8", errors="replace")


def history_texts() -> Iterator[tuple[str, str]]:
    names: dict[str, str] = {}
    for line in _git("-c", "core.quotePath=false", "rev-list", "--objects", "HEAD").splitlines():
        object_id, _, raw_path = line.partition(b" ")
        path = os.fsdecode(raw_path)
        if path:
            yield "file name", path
        names[object_id.decode()] = path or f"commit {object_id.decode()[:10]}"
    for name, kind, content in _read_objects(names):
        if kind == "commit":
            content = content.partition(b"\n\n")[2]
        elif kind != "blob":
            continue
        yield name, content.decode("utf-8", errors="replace")


def identity_problems() -> list[str]:
    problems = []
    for role in ("AUTHOR", "COMMITTER"):
        identity = _git("var", f"GIT_{role}_IDENT").decode(errors="replace")
        email = identity[identity.index("<") + 1 : identity.index(">")]
        if not email.endswith(NOREPLY_DOMAIN):
            problems.append(
                f"{role.lower()} email is not a GitHub noreply address. "
                "Set it with: git config user.email <address from GitHub's email settings>"
            )
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Look for VINs and registration numbers.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("staged")
    commands.add_parser("message").add_argument("file", type=Path)
    commands.add_parser("history")
    options = parser.parse_args()

    problems: list[str] = []
    private: list[str] = []
    path = private_list_path()
    if path.exists():
        private = read_private_list(path)
        if not private:
            print(f"Warning: the private list is empty: {path}", file=sys.stderr)
    elif options.command == "history":
        print("No private list here. Only the general check is run.", file=sys.stderr)
    else:
        problems.append(f"the private list is missing. Create it, one value per line: {path}")

    if options.command == "staged":
        problems += identity_problems()
        texts = staged_texts()
    elif options.command == "history":
        texts = history_texts()
    else:
        message = options.file.read_text(encoding="utf-8", errors="replace")
        texts = iter([("commit message", message)])

    for name, text in texts:
        for finding in scan_text(text, private):
            shown = "a file name" if name == "file name" else f"{name}:{finding.line}"
            problems.append(f"{shown} {finding.reason}")

    for problem in problems:
        print(f"Private-data check: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
