"""The tools for the signing key and for signing. Only made-up keys."""

import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from motordoktor.services import release_key
from motordoktor.services.update import read_manifest
from tools import signing_key
from tools.sign_update import changes_for, describe, sign
from tools.signing_key import PaperError, paper_lines, public_key, read_line

ROOT = Path(__file__).parents[2]
KEY = bytes(range(32))


def test_paper_has_groups_of_four_and_check_characters() -> None:
    lines = paper_lines(KEY)
    assert len(lines) == 4
    assert lines[0].startswith("0001 0203 0405 0607   ")
    typed = [read_line(number, line) for number, line in enumerate(lines, start=1)]
    assert bytes.fromhex("".join(typed)) == KEY
    assert read_line(1, lines[0].upper().replace(" ", "")) == typed[0]


def test_typing_errors_are_found() -> None:
    first, second, *_ = paper_lines(KEY)
    for wrong in ("", first[:-1], first + "0", first.replace("0", "O", 1), second):
        with pytest.raises(PaperError):
            read_line(1, wrong)
    # One wrong character is found almost always. The rest is found by comparing the whole key.
    missed = 0
    for position in range(16):
        for character in "0123456789abcdef":
            line = first.replace(" ", "")
            changed = line[:position] + character + line[position + 1 :]
            if changed != line:
                try:
                    read_line(1, changed)
                    missed += 1
                except PaperError:
                    pass
    assert missed <= 5  # of 240


@pytest.fixture
def key_module(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of release_key.py, so that the real one is never changed."""
    path = tmp_path / "release_key.py"
    path.write_text('"""Text."""\n\nRELEASE_KEY = ""\n')
    monkeypatch.setattr(release_key, "__file__", str(path))
    monkeypatch.setattr(release_key, "RELEASE_KEY", "")
    return path


def test_create_confirm_and_restore(
    key_module: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    path = tmp_path / "config" / "signing.key"
    paper: list[str] = []

    def person(question: str) -> str:
        """Writes down what is on the screen, and types it back."""
        shown = capsys.readouterr().out
        for line in shown.splitlines():
            if line.startswith("  Line") and ":  " in line:
                paper.append(line.partition(":  ")[2])
        number = question.partition("Line ")[2][:1]
        return paper[int(number) - 1] if number else ""

    monkeypatch.setattr("builtins.input", person)
    signing_key.create(path)
    key = path.read_bytes()
    assert path.stat().st_mode & 0o077 == 0
    assert f'RELEASE_KEY = "{public_key(key)}"' in key_module.read_text()
    assert key.hex() not in capsys.readouterr().out

    with pytest.raises(SystemExit, match="already a key"):
        signing_key.create(path)
    monkeypatch.setattr(release_key, "RELEASE_KEY", public_key(key))
    signing_key.confirm_or_restore(path, restore=False)
    with pytest.raises(SystemExit, match="already exists"):
        signing_key.confirm_or_restore(path, restore=True)
    path.unlink()
    signing_key.confirm_or_restore(path, restore=True)
    assert path.read_bytes() == key

    paper[:] = paper_lines(KEY)
    with pytest.raises(SystemExit, match="NOT the key"):
        signing_key.confirm_or_restore(path, restore=False)


@pytest.mark.parametrize("tool", [["signing_key", "create"], ["sign_update", "x"]])
def test_refuses_to_run_where_the_output_is_recorded(tmp_path: Path, tool: list[str]) -> None:
    result = subprocess.run(
        [sys.executable, "-m", f"tools.{tool[0]}", *tool[1:]],
        cwd=ROOT, env=os.environ | {"XDG_CONFIG_HOME": str(tmp_path)},
        stdin=subprocess.DEVNULL, capture_output=True, text=True,
    )  # fmt: skip
    assert result.returncode == 1
    assert "own terminal" in result.stderr
    assert not list(tmp_path.iterdir())


def test_sign_a_package(tmp_path: Path) -> None:
    folder = tmp_path / "program"
    folder.mkdir()
    (folder / "package.json").write_text(json.dumps({"version": "0.3.1", "launcher": 2}))
    (folder / "motordoktor").write_bytes(b"x" * 1000)
    package = tmp_path / "motordoktor-0.3.1-linux-x86_64.tar.gz"
    with tarfile.open(package, "w:gz") as archive:
        archive.add(folder, arcname=".")
    changelog = "# Changelog\n\n## 0.3.1 (today)\n\n- New.\n\n## 0.3.0\n\n- Old.\n"
    manifest = describe(package, changelog)
    assert (manifest.version, manifest.launcher, manifest.changes) == ("0.3.1", 2, "- New.")
    assert manifest.unpacked_size > 1000
    key = Ed25519PrivateKey.from_private_bytes(KEY)
    update = sign(package, manifest, key)
    assert update.name == "motordoktor-0.3.1-linux-x86_64.update"
    with open(update, "rb") as file:
        assert read_manifest(file, public_key(KEY)) == manifest
        assert file.read() == package.read_bytes()


def test_wrong_key_is_not_used(tmp_path: Path) -> None:
    path = tmp_path / "signing.key"
    path.write_bytes(KEY)
    with pytest.raises(SystemExit, match="does not belong"):
        signing_key.load_key(path)


def test_changes_must_be_described() -> None:
    changelog = "## 0.3.10\n\n- Ten.\n\n## 0.3.1\n\n- One,\n  continued.\n- Two.\n"
    assert changes_for("0.3.1", changelog) == "- One, continued.\n- Two."
    with pytest.raises(SystemExit):
        changes_for("0.3.2", changelog)
