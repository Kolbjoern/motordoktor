"""Build the program package that the launcher unpacks and starts.

    python tools/build_package.py

The result is in dist/, together with the launcher. A package built here may not start on older
systems. Packages for others must be built on Ubuntu 22.04.
"""

import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

from motordoktor import __version__

ROOT = Path(__file__).parents[1]
BUILD = ROOT / "build"
DIST = ROOT / "dist"
OLDEST_LAUNCHER = 1  # raise this when the program needs something new from the launcher


def build_program() -> Path:
    subprocess.run(
        [
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level=WARN",
            "--onedir", "--windowed", "--noupx", "--name=motordoktor",
            "--collect-data=motordoktor", f"--paths={ROOT / 'src'}",
            f"--specpath={BUILD}", f"--workpath={BUILD / 'work'}",
            f"--distpath={BUILD / 'program'}",
            str(ROOT / "packaging" / "start.py"),
        ],
        check=True,
    )  # fmt: skip
    return BUILD / "program" / "motordoktor"


def make_package(program: Path, directory: Path, version: str) -> Path:
    content = {"version": version, "launcher": OLDEST_LAUNCHER}
    (program / "package.json").write_text(json.dumps(content) + "\n", encoding="utf-8")
    shutil.copy(ROOT / "LICENSE", program)
    directory.mkdir(exist_ok=True)
    package = directory / f"motordoktor-{version}-linux-x86_64.tar.gz"
    with tarfile.open(package, "w:gz") as archive:
        archive.add(program, arcname=".")
    return package


def main() -> None:
    package = make_package(build_program(), DIST, __version__)
    shutil.copy(ROOT / "launcher" / "launcher.py", DIST)
    print(f"{package.relative_to(ROOT)}: {package.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
