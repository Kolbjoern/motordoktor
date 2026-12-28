"""Build the program package that the launcher unpacks and starts.

    python tools/build_package.py

The result is in dist/, together with the launcher. A package built here may not start on older
systems. Packages for others must be built on Ubuntu 22.04.
"""

import json
import shutil
import subprocess
import sys
import sysconfig
import tarfile
from importlib.metadata import distribution, version
from pathlib import Path

from motordoktor import __version__
from motordoktor.diagnostics import code_texts
from motordoktor.services.release_key import RELEASE_KEY

ROOT = Path(__file__).parents[1]
BUILD = ROOT / "build"
DIST = ROOT / "dist"
OLDEST_LAUNCHER = 2  # raise this when the program needs something new from the launcher


SYSTEM_LIBRARIES = Path("/usr/lib/x86_64-linux-gnu")
COMMON_LICENCES = Path("/usr/share/common-licenses")

NOTICE = """\
Motordoktor {program} is made available under the MIT licence, in motordoktor.txt.

The package also contains these programs and libraries, each under its own licence:

- Qt {qt} and Qt for Python (PySide6, Shiboken) {qt}, used under the GNU Lesser General Public
  License version 3 (LGPL-3 and GPL-3). They are unchanged. You may replace them with your own
  versions: they are ordinary files in _internal/PySide6 and _internal/shiboken6.
  Source code: https://download.qt.io/official_releases/qt/
  and https://download.qt.io/official_releases/QtForPython/pyside6/
  Qt itself contains other components, listed with their licences here:
  https://doc.qt.io/qt-6/licenses-used-in-qt.html
- Python {python} (python.txt)
- pyserial {pyserial} (pyserial.txt)
- cryptography {cryptography}, which contains OpenSSL, under the Apache License 2.0
  (cryptography-*.txt), and cffi {cffi}, which it uses (cffi-*.txt)
- Descriptions of fault codes from OBDex, https://github.com/{obdex}, version {commit} of
  {date}, dedicated to the public domain (CC0 1.0, obdex.txt). Shortened and changed: only general
  descriptions are used. OBDex and its contributors have not approved this program.
- The start program from PyInstaller {pyinstaller} (pyinstaller.txt)
- Libraries from Ubuntu, unchanged. Each has its copyright file in the folder ubuntu.
  Source code: https://packages.ubuntu.com/
"""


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


def add_licences(program: Path) -> None:
    folder = program / "licenses"
    folder.mkdir()
    texts = code_texts.source()
    notice = NOTICE.format(
        program=__version__,
        qt=version("PySide6-Essentials"),
        python=sysconfig.get_python_version(),
        pyserial=version("pyserial"),
        cryptography=version("cryptography"),
        cffi=version("cffi"),
        pyinstaller=version("pyinstaller"),
        obdex=texts.source.removeprefix("https://github.com/"),
        commit=texts.commit[:7],
        date=texts.date,
    )
    (folder / "README.txt").write_text(notice, encoding="utf-8")
    shutil.copy(ROOT / "LICENSE", folder / "motordoktor.txt")
    for name in ("pyserial", "obdex"):
        shutil.copy(ROOT / "packaging" / "licenses" / f"{name}.txt", folder)
    for name in ("cryptography", "cffi"):
        source = distribution(name).locate_file(f"{name}-{version(name)}.dist-info/licenses")
        for file in Path(str(source)).iterdir():
            shutil.copy(file, folder / f"{name}-{file.name}.txt")
    pyinstaller = distribution("pyinstaller").locate_file(
        f"pyinstaller-{version('pyinstaller')}.dist-info/licenses/COPYING.txt"
    )
    shutil.copy(str(pyinstaller), folder / "pyinstaller.txt")
    if not shutil.which("dpkg-query"):
        print("The licences are incomplete. Build with packaging/linux/build.sh for others.")
        return

    shutil.copy(Path(sysconfig.get_path("stdlib")) / "LICENSE.txt", folder / "python.txt")
    for name in ("LGPL-2", "LGPL-2.1", "LGPL-3", "GPL-2", "GPL-3", "Apache-2.0"):
        shutil.copy(COMMON_LICENCES / name, folder / f"{name}.txt")
    (folder / "ubuntu").mkdir()
    for library in (program / "_internal").glob("*.so*"):
        if library.is_symlink() or library.name.startswith(("libpython", "_cffi_backend")):
            continue  # a link to a part of Qt, Python itself, or cffi. All are covered above
        owner = find_ubuntu_package(library.name)
        source = Path("/usr/share/doc") / owner / "copyright"
        shutil.copy(source, folder / "ubuntu" / f"{owner}.txt")


def find_ubuntu_package(library: str) -> str:
    """Return the package a library came from. Stops the build if it is unknown."""
    for folder in (SYSTEM_LIBRARIES, Path("/lib/x86_64-linux-gnu")):
        found = subprocess.run(
            ["dpkg-query", "--search", str(folder / library)], capture_output=True, text=True
        )
        if found.returncode == 0:
            return found.stdout.split(":")[0]
    raise SystemExit(f"Unknown origin, so the licence is unknown: {library}")


def make_package(program: Path, directory: Path, number: str) -> Path:
    content = {"version": number, "launcher": OLDEST_LAUNCHER}
    (program / "package.json").write_text(json.dumps(content) + "\n", encoding="utf-8")
    add_licences(program)
    directory.mkdir(exist_ok=True)
    package = directory / f"motordoktor-{number}-linux-x86_64.tar.gz"
    with tarfile.open(package, "w:gz") as archive:
        archive.add(program, arcname=".")
    return package


def main() -> None:
    if not RELEASE_KEY:
        raise SystemExit("The program has no public key. Run: python -m tools.signing_key create")
    package = make_package(build_program(), DIST, __version__)
    shutil.copy(ROOT / "launcher" / "launcher.py", DIST)
    print(f"{package.relative_to(ROOT)}: {package.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
