"""The launcher, with small scripts in place of the real program."""

import io
import json
import os
import subprocess
import sys
import tarfile
from collections.abc import Callable
from pathlib import Path

import pytest

from launcher import launcher
from launcher.launcher import (
    LAUNCHER_VERSION,
    TEXTS,
    LauncherError,
    Versions,
    find_package,
    prepare,
)

type MakePackage = Callable[..., Path]


@pytest.fixture
def versions(tmp_path: Path) -> Versions:
    return Versions(tmp_path / "share" / "motordoktor-app")


@pytest.fixture
def make_package(tmp_path: Path) -> MakePackage:
    def make(version: str, *, script: str = "exit 0", content: object = None) -> Path:
        folder = tmp_path / "opt"
        folder.mkdir(exist_ok=True)
        package = folder / f"motordoktor-{version}-linux-x86_64.tar.gz"
        details = content or {"version": version, "launcher": LAUNCHER_VERSION}
        with tarfile.open(package, "w:gz") as archive:
            for name, text, mode in (
                ("package.json", json.dumps(details), 0o644),
                ("motordoktor", f"#!/bin/sh\n{script}\n", 0o755),
            ):
                member = tarfile.TarInfo(f"./{name}")
                member.size, member.mode = len(text), mode
                archive.addfile(member, io.BytesIO(text.encode()))
            link = tarfile.TarInfo("./link")
            link.type, link.linkname = tarfile.SYMTYPE, "motordoktor"
            archive.addfile(link)
        return folder

    return make


def names(versions: Versions) -> list[str]:
    return sorted(path.name for path in (versions.directory / "versions").iterdir())


def test_first_start_unpacks_the_package(versions: Versions, make_package: MakePackage) -> None:
    assert prepare(versions, find_package(make_package("0.2.0"))) == "0.2.0"
    assert versions.current == "0.2.0"
    assert names(versions) == ["0.2.0"]
    assert os.access(versions.program("0.2.0"), os.X_OK)
    assert versions.program("0.2.0").with_name("link").is_symlink()


def test_second_start_does_not_need_the_package(
    versions: Versions, make_package: MakePackage
) -> None:
    prepare(versions, find_package(make_package("0.2.0")))
    assert prepare(versions, None) == "0.2.0"


def test_newer_package_is_used_and_older_is_not(
    versions: Versions, make_package: MakePackage
) -> None:
    prepare(versions, find_package(make_package("0.9.0")))
    assert prepare(versions, find_package(make_package("0.10.0"))) == "0.10.0"
    assert names(versions) == ["0.10.0", "0.9.0"]
    old = make_package("0.1.0") / "motordoktor-0.1.0-linux-x86_64.tar.gz"
    assert prepare(versions, ("0.1.0", old)) == "0.10.0"


def test_a_chosen_older_version_is_respected(versions: Versions, make_package: MakePackage) -> None:
    folder = make_package("0.2.0")
    prepare(versions, find_package(folder))
    make_package("0.3.0")
    prepare(versions, find_package(folder))
    versions.switch("0.2.0", "0.3.0", trial=False)
    assert prepare(versions, find_package(folder)) == "0.2.0"


@pytest.mark.parametrize("state", ["", "{", "[]", '{"current": "../../x"}', '{"current": 3}'])
def test_damaged_state_uses_the_newest(
    versions: Versions, make_package: MakePackage, state: str
) -> None:
    prepare(versions, find_package(make_package("0.2.0")))
    (versions.directory / "state.json").write_text(state)
    assert prepare(versions, None) == "0.2.0"
    assert versions.current == "0.2.0"


def test_damaged_version_is_unpacked_again(versions: Versions, make_package: MakePackage) -> None:
    folder = make_package("0.2.0")
    prepare(versions, find_package(folder))
    versions.program("0.2.0").unlink()
    assert prepare(versions, find_package(folder)) == "0.2.0"
    assert versions.program("0.2.0").exists()


def test_leftovers_are_removed(versions: Versions, make_package: MakePackage) -> None:
    (versions.directory / "versions" / ".unpacking-x").mkdir()
    prepare(versions, find_package(make_package("0.2.0")))
    assert names(versions) == ["0.2.0"]


@pytest.mark.parametrize("damage", ["cut", "empty", "wrong version", "new launcher"])
def test_unusable_package_changes_nothing(
    versions: Versions, make_package: MakePackage, damage: str
) -> None:
    contents = {
        "wrong version": {"version": "0.4.0", "launcher": 1},
        "new launcher": {"version": "0.3.0", "launcher": LAUNCHER_VERSION + 1},
    }
    folder = make_package("0.3.0", content=contents.get(damage))
    package = folder / "motordoktor-0.3.0-linux-x86_64.tar.gz"
    if damage in ("cut", "empty"):
        package.write_bytes(package.read_bytes()[: 100 if damage == "cut" else 0])
    with pytest.raises(LauncherError) as error:
        prepare(versions, find_package(folder))
    assert error.value.key == ("launcher_too_old" if damage == "new launcher" else "unpack")
    assert names(versions) == []

    good = make_package("0.2.0") / "motordoktor-0.2.0-linux-x86_64.tar.gz"
    prepare(versions, ("0.2.0", good))
    assert prepare(versions, ("0.3.0", package)) == "0.2.0"
    assert names(versions) == ["0.2.0"]


def start(folder: Path, share: Path, *arguments: str) -> "subprocess.Popen[str]":
    """Start the launcher the way the menu does, without any way to show a window."""
    (folder / "launcher.py").write_bytes(Path(launcher.__file__).read_bytes())
    return subprocess.Popen(
        [sys.executable, str(folder / "launcher.py"), *arguments],
        env={"XDG_DATA_HOME": str(share), "PATH": "", "HOME": str(share)},
        stderr=subprocess.PIPE,
        text=True,
    )


def test_starts_the_program(make_package: MakePackage, tmp_path: Path) -> None:
    share = tmp_path / "share"
    process = start(make_package("0.2.0", script='echo "got $1"'), share, "hello")
    assert process.communicate(timeout=20)[1] == ""
    assert process.returncode == 0
    assert (share / "motordoktor-app" / "last-start.log").read_text() == "got hello\n"


def test_two_at_once(make_package: MakePackage, tmp_path: Path) -> None:
    folder = make_package("0.2.0")
    processes = [start(folder, tmp_path / "share") for _ in range(4)]
    assert [p.communicate(timeout=20)[1] for p in processes] == [""] * 4
    assert [p.returncode for p in processes] == [0] * 4


@pytest.mark.parametrize(("chosen", "language"), [(None, "nb"), ("en", "en"), ("xx", "nb")])
def test_a_crash_is_explained(
    make_package: MakePackage, tmp_path: Path, chosen: str | None, language: str
) -> None:
    share = tmp_path / "share"
    if chosen:
        (share / "motordoktor").mkdir(parents=True)
        (share / "motordoktor" / "settings.json").write_text(json.dumps({"language": chosen}))
    process = start(make_package("0.2.0", script="echo reason >&2; exit 3"), share)
    message = process.communicate(timeout=20)[1]
    assert process.returncode == 1
    assert TEXTS[language]["stopped"] in message
    assert (share / "motordoktor-app" / "last-start.log").read_text() == "reason\n"


def test_logging_out_is_not_a_crash(make_package: MakePackage, tmp_path: Path) -> None:
    process = start(make_package("0.2.0", script="kill -TERM $$"), tmp_path / "share")
    assert process.communicate(timeout=20)[1] == ""


def test_nothing_to_start_is_explained(tmp_path: Path) -> None:
    folder = tmp_path / "opt"
    folder.mkdir()
    process = start(folder, tmp_path / "share")
    assert TEXTS["nb"]["nothing"] in process.communicate(timeout=20)[1]
    assert process.returncode == 1


# A program that says that its window has opened, like the real one does.
OPENS = ': >"$MOTORDOKTOR_STARTED"; '


def state(share: Path) -> dict[str, object]:
    content: dict[str, object] = json.loads((share / "motordoktor-app/state.json").read_text())
    return content


def run(folder: Path, share: Path) -> str:
    process = start(folder, share)
    message = process.communicate(timeout=20)[1]
    assert process.returncode == 0
    return message


def folders(share: Path) -> list[str]:
    return sorted(path.name for path in (share / "motordoktor-app/versions").iterdir())


def test_new_version_is_confirmed_and_the_oldest_removed(
    make_package: MakePackage, tmp_path: Path
) -> None:
    share = tmp_path / "share"
    for version in ("0.3.0", "0.3.1", "0.3.2"):
        assert run(make_package(version, script=OPENS + "exit 0"), share) == ""
    assert folders(share) == ["0.3.1", "0.3.2"]
    assert state(share) == {
        "current": "0.3.2", "previous": "0.3.1", "trial": False, "failed": None,
    }  # fmt: skip


@pytest.mark.parametrize("script", ["echo reason >&2; exit 3", "exit 0", "kill -SEGV $$"])
def test_broken_version_returns_to_the_previous(
    make_package: MakePackage, tmp_path: Path, script: str
) -> None:
    share = tmp_path / "share"
    for version in ("0.3.0", "0.3.1"):
        run(make_package(version, script=OPENS + f"echo {version}"), share)
    folder = make_package("0.3.2", script=script)
    message = run(folder, share)
    assert TEXTS["nb"]["returned"].format(failed="0.3.2", version="0.3.1") in message
    assert (share / "motordoktor-app/last-start.log").read_text() == "0.3.1\n"
    assert folders(share) == ["0.3.0", "0.3.1"]
    assert state(share)["previous"] == "0.3.0"
    # The broken package is still in /opt, and must not be tried again.
    assert run(folder, share) == ""
    assert folders(share) == ["0.3.0", "0.3.1"]


def test_version_that_hangs_is_stopped(
    versions: Versions, make_package: MakePackage, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepare(versions, find_package(make_package("0.3.0")))
    prepare(versions, find_package(make_package("0.3.1", script="exec sleep 60")))
    monkeypatch.setattr(launcher, "START_TIME", 0.3)
    with pytest.raises(launcher.NotStartedError):
        launcher.run(versions, "0.3.1", [])
    assert versions.give_up("0.3.1") == "0.3.0"


def test_logging_out_during_a_trial_keeps_it(make_package: MakePackage, tmp_path: Path) -> None:
    share = tmp_path / "share"
    run(make_package("0.3.0", script=OPENS + "exit 0"), share)
    assert run(make_package("0.3.1", script="kill -TERM $$"), share) == ""
    assert state(share)["trial"] is True
    assert state(share)["current"] == "0.3.1"


def test_a_later_crash_does_not_return(make_package: MakePackage, tmp_path: Path) -> None:
    """The version has worked, so going back is the user's choice."""
    share = tmp_path / "share"
    run(make_package("0.3.0", script=OPENS + "exit 0"), share)
    process = start(make_package("0.3.1", script=OPENS + "exit 3"), share)
    assert TEXTS["nb"]["stopped"] in process.communicate(timeout=20)[1]
    assert state(share)["current"] == "0.3.1"


def test_a_version_from_before_updates_still_works(
    make_package: MakePackage, tmp_path: Path
) -> None:
    """0.2.0 never says that it has started, and its state file has only one value."""
    share = tmp_path / "share"
    folder = make_package("0.2.0", script="echo old")
    run(folder, share)
    (share / "motordoktor-app/state.json").write_text('{"current": "0.2.0"}')
    assert run(folder, share) == ""
    assert "0.2.0" in run(make_package("0.3.0", script="exit 1"), share)
    assert run(folder, share) == ""
    assert (share / "motordoktor-app/last-start.log").read_text() == "old\n"


def test_languages_have_the_same_texts() -> None:
    assert TEXTS["nb"].keys() == TEXTS["en"].keys()
