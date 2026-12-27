"""Put the program package, the launcher and the system files in a .deb.

    python tools/build_deb.py

Used by packaging/linux/build.sh, after tools/build_package.py. Needs dpkg-deb. There are no
scripts in the package, so removing it can never touch the user's data.
"""

import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[1]
FILES = ROOT / "packaging" / "linux"
DIST = ROOT / "dist"
TREE = ROOT / "build" / "deb"


def main() -> None:
    (package,) = DIST.glob("motordoktor-*-linux-x86_64.tar.gz")
    match = re.fullmatch(r"motordoktor-([\d.]+)-linux-x86_64\.tar\.gz", package.name)
    assert match
    version = match.group(1)

    shutil.rmtree(TREE, ignore_errors=True)
    for source, folder in (
        (package, "opt/motordoktor"),
        (ROOT / "launcher" / "launcher.py", "opt/motordoktor"),
        (FILES / "motordoktor.desktop", "usr/share/applications"),
        (FILES / "motordoktor.svg", "usr/share/icons/hicolor/scalable/apps"),
        (FILES / "70-motordoktor.rules", "usr/lib/udev/rules.d"),
        (ROOT / "LICENSE", "usr/share/doc/motordoktor"),
    ):
        target = TREE / folder / ("copyright" if source.name == "LICENSE" else source.name)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    shutil.copytree(
        ROOT / "build" / "program" / "motordoktor" / "licenses",
        TREE / "usr/share/doc/motordoktor/licenses",
    )
    size = sum(path.stat().st_size for path in TREE.rglob("*") if path.is_file()) // 1024
    control = (FILES / "control").read_text(encoding="utf-8").format(version=version, size=size)
    (TREE / "DEBIAN").mkdir()
    (TREE / "DEBIAN" / "control").write_text(control, encoding="utf-8")
    for path in [TREE, *TREE.rglob("*")]:
        path.chmod(0o755 if path.is_dir() else 0o644)

    # gzip, because older systems cannot read Ubuntu's default compression.
    deb = DIST / f"motordoktor_{version}_amd64.deb"
    command = ["dpkg-deb", "--root-owner-group", "-Zgzip", "--build", str(TREE), str(deb)]
    subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
