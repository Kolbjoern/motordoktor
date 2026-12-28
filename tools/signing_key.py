"""Create and look after the key that updates are signed with.

    python -m tools.signing_key create     make the key, write it on paper, and type it back
    python -m tools.signing_key confirm    check that the paper copy is still right
    python -m tools.signing_key restore    make the key file again from the paper

Run it in your own terminal. The key is shown on the screen, so the tool refuses to run where the
output is recorded, such as in a Claude conversation. Anyone with the key can make updates that
every installed Motordoktor accepts.
"""

import argparse
import hashlib
import os
import re
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from motordoktor.services import release_key

LINES = 4
LINE_LENGTH = 16  # hexadecimal characters, in groups of four
CHECK_LENGTH = 2


class PaperError(Exception):
    """What was typed is not what was written down."""


def key_path() -> Path:
    config = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(config) / "motordoktor" / "signing.key"


def check_characters(number: int, line: str) -> str:
    """The line number is included, so that swapped lines are found too."""
    return hashlib.sha256(f"{number}:{line}".encode()).hexdigest()[:CHECK_LENGTH]


def paper_lines(key: bytes) -> list[str]:
    text = key.hex()
    lines = [text[i : i + LINE_LENGTH] for i in range(0, len(text), LINE_LENGTH)]
    return [
        " ".join(re.findall("....", line)) + f"   {check_characters(number, line)}"
        for number, line in enumerate(lines, start=1)
    ]


def read_line(number: int, typed: str) -> str:
    """Return the part of the key in one line from the paper."""
    characters = re.sub(r"[\s-]", "", typed).lower()
    if not re.fullmatch(rf"[0-9a-f]{{{LINE_LENGTH + CHECK_LENGTH}}}", characters):
        raise PaperError(f"expected {LINE_LENGTH + CHECK_LENGTH} characters, 0-9 and a-f")
    line, check = characters[:LINE_LENGTH], characters[LINE_LENGTH:]
    if check != check_characters(number, line):
        raise PaperError("the check characters do not match")
    return line


def public_key(key: bytes) -> str:
    return Ed25519PrivateKey.from_private_bytes(key).public_key().public_bytes_raw().hex()


def load_key(path: Path) -> Ed25519PrivateKey:
    """Return the key, if it is the one that the program accepts."""
    key = path.read_bytes()
    if len(key) != 32 or public_key(key) != release_key.RELEASE_KEY:
        raise SystemExit(f"{path} does not belong to the public key in release_key.py.")
    return Ed25519PrivateKey.from_private_bytes(key)


def save_key(key: bytes, path: Path) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Fails if the file exists, so a key is never overwritten.
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(key)
        file.flush()
        os.fsync(file.fileno())


def save_public_key(key: bytes, path: Path) -> None:
    text, count = re.subn(
        r'^RELEASE_KEY = ".*"$',
        f'RELEASE_KEY = "{public_key(key)}"',
        path.read_text(encoding="utf-8"),
        flags=re.MULTILINE,
    )
    assert count == 1
    path.write_text(text, encoding="utf-8")


def type_from_paper() -> bytes:
    print("Type the key from the paper, one line at a time. Spaces do not matter.\n")
    lines: list[str] = []
    while len(lines) < LINES:
        number = len(lines) + 1
        try:
            lines.append(read_line(number, input(f"  Line {number}: ")))
        except PaperError as error:
            print(f"  Line {number} is not right: {error}. Compare it with the paper.")
    return bytes.fromhex("".join(lines))


class PrivateScreen:
    """A separate screen that leaves nothing to scroll back to."""

    def __enter__(self) -> None:
        print("\033[?1049h\033[2J\033[H", end="", flush=True)

    def __exit__(self, *_: object) -> None:
        print("\033[2J\033[H\033[?1049l", end="", flush=True)


def create(path: Path) -> None:
    if path.exists() or release_key.RELEASE_KEY:
        raise SystemExit(
            "There is already a key. A new one would mean that every computer must be "
            "installed again by hand.\nTo make the file again from the paper, use: restore"
        )
    key = Ed25519PrivateKey.generate().private_bytes_raw()
    with PrivateScreen():
        while True:
            print("Write this on paper, with the two check characters at the end of each line.")
            print("The characters are only 0-9 and a-f.\n")
            for number, line in enumerate(paper_lines(key), start=1):
                print(f"  Line {number}:  {line}")
            input("\nPress Enter when it is written down. The key is then hidden.")
            print("\033[2J\033[H", end="")
            if type_from_paper() == key:
                break
            input("\nThis is another key. Press Enter to see the right one again.")
            print("\033[2J\033[H", end="")
    save_key(key, path)
    assert release_key.__file__
    save_public_key(key, Path(release_key.__file__))
    print("The paper copy is right, and the key is saved. Keep the paper away from the computer.")
    print(f"Key file: {path}")
    print(f"Public key, now in release_key.py: {public_key(key)}")


def confirm_or_restore(path: Path, *, restore: bool) -> None:
    if not release_key.RELEASE_KEY:
        raise SystemExit("There is no key yet. Use: create")
    if restore and path.exists():
        raise SystemExit(f"The key file already exists: {path}")
    with PrivateScreen():
        key = type_from_paper()
    if public_key(key) != release_key.RELEASE_KEY:
        raise SystemExit("This is NOT the key that the program accepts.")
    if restore:
        save_key(key, path)
        print(f"The key file is made again: {path}")
    else:
        print("The paper copy is right.")


def require_own_terminal() -> None:
    if "CLAUDECODE" in os.environ or not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise SystemExit("Run this in your own terminal window, not through Claude.")


def main() -> None:
    parser = argparse.ArgumentParser(description="The key that updates are signed with.")
    parser.add_argument("command", choices=("create", "confirm", "restore"))
    command = parser.parse_args().command
    require_own_terminal()
    try:
        if command == "create":
            create(key_path())
        else:
            confirm_or_restore(key_path(), restore=command == "restore")
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("\nStopped. Nothing was saved.") from None


if __name__ == "__main__":
    main()
