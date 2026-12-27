"""Tests for the private-data check.

The VIN and registration number are made up. They are put together here, and never written in
full, because the check would otherwise stop this file.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tools.check_private_data import read_private_list, scan_text

ROOT = Path(__file__).parents[2]
VIN = "ZZZ" + "ABCDE" + "9" + "X" + "0" * 4 + "123"
PLATE = "ZZ" + "00123"
NOREPLY = "1+test@users.noreply.github.com"

V = [f"{ord(c):02X}" for c in VIN]
H = " ".join

# Formats of the same reply. PAD is a valid VIN character, and a common CAN filler.
CODED = {
    "hex": "".join(V),
    "lower case": "".join(V).lower(),
    "spaced": H(V),
    "python": "".join(f"\\x{b}" for b in V),
    "array": ", ".join(f"0x{b}" for b in V),
    "can": f"014\n0: 49 02 01 {H(V[:3])}\n1: {H(V[3:10])}\n2: {H(V[10:])}",
    "can compact": f"014\r0:490201{''.join(V[:3])}\r1:{''.join(V[3:10])}\r2:{''.join(V[10:])}",
    "can headers": (f"7E8 10 14 49 02 01 {H(V[:3])}\n7E8 21 {H(V[3:10])}\n7E8 22 {H(V[10:])}"),
    "can headers compact": (
        f"7E81014490201{''.join(V[:3])}\n7E821{''.join(V[3:10])}\n7E822{''.join(V[10:])}"
    ),
    "can 29-bit": (
        f"18 DA F1 10 10 14 49 02 01 {H(V[:3])}\n"
        f"18 DA F1 10 21 {H(V[3:10])}\n18 DA F1 10 22 {H(V[10:])}"
    ),
    "two control units": (
        f"7E8 10 14 49 02 01 {H(V[:3])}\n7E9 10 14 49 02 01 {H(V[:3])}\n"
        f"7E8 21 {H(V[3:10])}\n7E9 21 {H(V[3:10])}\n"
        f"7E8 22 {H(V[10:])}\n7E9 22 {H(V[10:])}"
    ),
    "older protocol": "\n".join(
        f"48 6B 10 49 02 {i + 1:02X} {H((['00'] * 3 + V)[i * 4 : i * 4 + 4])} C{i}"
        for i in range(5)
    ),
    "log": "\n".join(
        f'{{"t": {i}.25, "dir": "rx", "text": "{line}\\r"}}'
        for i, line in enumerate([f"0: 49 02 01 {H(V[:3])}", f"1: {H(V[3:10])}", f"2: {H(V[10:])}"])
    ),
    "log on one line": (
        f'{{"text": "014\\r0:490201{"".join(V[:3])}\\r1:{"".join(V[3:10])}'
        f'\\r2:{"".join(V[10:])}\\r\\r>"}}'
    ),
}


@pytest.mark.parametrize("text", [VIN, VIN.lower(), f'{{"vin":"{VIN}"}}', f"car_{VIN}.log"])
def test_plain_vin(text: str) -> None:
    assert scan_text(text, [])


def test_utf16_vin() -> None:
    assert scan_text(VIN.encode("utf-16-le").decode(), [])


@pytest.mark.parametrize("text", CODED.values(), ids=CODED.keys())
def test_coded_vin(text: str) -> None:
    assert scan_text(f"before\n{text}\nafter", [])


@pytest.mark.parametrize(
    "text",
    [
        "internationalised words and 12345678901234567",
        "sha256:" + "0f1e2d3c4b5a69788796a5b4c3d2e1f0" * 2,
        "0: 49 02 01 00 00 00\n1: 00 00 00 00 00 00 00",
        "41 0C 1A F8\n41 0D 00\n43 01 03 01 04 20",
        "",
    ],
)
def test_ordinary_text_passes(text: str) -> None:
    assert scan_text(text, []) == []


@pytest.mark.parametrize(
    "text",
    [PLATE, PLATE.lower(), f"{PLATE[:2]} {PLATE[2:]}", f"x_{PLATE}_y", PLATE.encode().hex()],
)
def test_private_list(text: str) -> None:
    assert scan_text(text, []) == []
    assert scan_text(text, [PLATE])


def test_private_list_ignores_part_of_longer_word() -> None:
    assert scan_text(f"a{PLATE}4", [PLATE]) == []


def test_reads_private_list(tmp_path: Path) -> None:
    path = tmp_path / "list.txt"
    path.write_text(f"# comment\n\n{PLATE[:2].lower()} {PLATE[2:]}\n", encoding="utf-8")
    assert read_private_list(path) == [PLATE]


def test_line_number() -> None:
    assert scan_text(f"a\nb\n{VIN}\n", [])[0].line == 3


class Repo:
    """A temporary repository that uses the real hooks."""

    def __init__(self, path: Path) -> None:
        self.path = path / "repo"
        self.private_list = path / "config" / "motordoktor" / "private-data.txt"
        self.private_list.parent.mkdir(parents=True)
        self.private_list.write_text(PLATE, encoding="utf-8")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env |= {
            "XDG_CONFIG_HOME": str(path / "config"),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        shutil.copytree(ROOT / "tools", self.path / "tools")
        self.git("init", "-q")
        self.git("config", "core.hooksPath", "tools/hooks")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", NOREPLY)

    def git(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *arguments], cwd=self.path, env=self.env, capture_output=True, text=True
        )

    def commit(self, text: str, message: str = "Test") -> subprocess.CompletedProcess[str]:
        (self.path / "file.txt").write_text(text, encoding="utf-8")
        self.git("add", "-A")
        return self.git("commit", "-m", message)

    def has_commits(self) -> bool:
        return self.git("rev-parse", "--verify", "HEAD").returncode == 0


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo(tmp_path)


def test_ordinary_commit_is_accepted(repo: Repo) -> None:
    result = repo.commit("Nothing private")
    assert result.returncode == 0, result.stderr
    assert repo.has_commits()


@pytest.mark.parametrize("text", [VIN, CODED["can"], PLATE], ids=["plain", "coded", "plate"])
def test_commit_is_stopped(repo: Repo, text: str) -> None:
    result = repo.commit(text)
    assert result.returncode != 0
    assert "file.txt:" in result.stderr
    assert VIN not in result.stderr and PLATE not in result.stderr
    assert not repo.has_commits()


def test_commit_message_is_checked(repo: Repo) -> None:
    result = repo.commit("Nothing private", message=f"Read {VIN}")
    assert "commit message:1" in result.stderr
    assert not repo.has_commits()


def test_file_name_is_checked(repo: Repo) -> None:
    (repo.path / f"{VIN}.txt").write_text("", encoding="utf-8")
    assert "a file name" in repo.commit("Nothing private").stderr
    assert not repo.has_commits()


def test_staged_content_is_checked_not_the_file_on_disk(repo: Repo) -> None:
    file = repo.path / "file.txt"
    file.write_text(VIN, encoding="utf-8")
    repo.git("add", "-A")
    file.write_text("Nothing private", encoding="utf-8")
    assert "file.txt:1" in repo.git("commit", "-m", "Test").stderr
    assert not repo.has_commits()


def test_other_email_is_stopped(repo: Repo) -> None:
    repo.git("config", "user.email", "someone@example.com")
    assert "noreply" in repo.commit("Nothing private").stderr
    assert not repo.has_commits()


def test_missing_private_list_is_stopped(repo: Repo) -> None:
    repo.private_list.unlink()
    assert "private list is missing" in repo.commit("Nothing private").stderr
    assert not repo.has_commits()


def test_history_finds_a_removed_vin(repo: Repo) -> None:
    check = ["python3", "tools/check_private_data.py", "history"]
    repo.commit("Nothing private")
    assert subprocess.run(check, cwd=repo.path, env=repo.env).returncode == 0

    (repo.path / "file.txt").write_text(VIN, encoding="utf-8")
    repo.git("commit", "-a", "--no-verify", "-m", "Add")
    (repo.path / "file.txt").write_text("Removed", encoding="utf-8")
    repo.git("commit", "-a", "--no-verify", "-m", "Remove")
    result = subprocess.run(check, cwd=repo.path, env=repo.env, capture_output=True, text=True)
    assert result.returncode == 1
    assert "file.txt:1" in result.stderr
