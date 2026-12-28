"""Turn a program package into a signed update file. This is the approval of a release.

    python -m tools.sign_update dist/motordoktor-0.3.1-linux-x86_64.tar.gz

Run it in your own terminal. The text shown to the user is the version's part of CHANGELOG.md.
The update is written next to the package.
"""

import argparse
import hashlib
import json
import re
import shutil
import tarfile
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from motordoktor.platform.installation import SYSTEM
from motordoktor.services.update import Manifest, read_manifest, signed_manifest
from tools.signing_key import key_path, load_key, require_own_terminal

ROOT = Path(__file__).parents[1]


def changes_for(version: str, changelog: str) -> str:
    match = re.search(
        rf"^## {re.escape(version)}\b[^\n]*\n(.*?)(?=^## |\Z)", changelog, re.MULTILINE | re.DOTALL
    )
    if not match or not match.group(1).strip():
        raise SystemExit(f"CHANGELOG.md says nothing about {version}.")
    text = match.group(1).strip()
    return re.sub(r"\n +", " ", text)  # one line per point, the window wraps them


def describe(package: Path, changelog: str) -> Manifest:
    name = re.fullmatch(rf"motordoktor-([\d.]+)-{SYSTEM}\.tar\.gz", package.name)
    if not name:
        raise SystemExit(f"Not a program package: {package.name}")
    with tarfile.open(package, "r:gz") as archive:
        member = archive.extractfile("./package.json")
        assert member
        content = json.load(member)
        unpacked_size = sum(m.size for m in archive)
    if content["version"] != name.group(1):
        raise SystemExit(f"The package contains version {content['version']}.")
    with open(package, "rb") as file:
        checksum = hashlib.file_digest(file, "sha256").hexdigest()
    return Manifest(
        version=content["version"],
        system=SYSTEM,
        launcher=content["launcher"],
        size=package.stat().st_size,
        unpacked_size=unpacked_size,
        sha256=checksum,
        changes=changes_for(content["version"], changelog),
    )


def sign(package: Path, manifest: Manifest, key: Ed25519PrivateKey) -> Path:
    update = package.with_name(package.name.removesuffix(".tar.gz") + ".update")
    with open(update, "wb") as output, open(package, "rb") as source:
        output.write(signed_manifest(manifest, key))
        shutil.copyfileobj(source, output)
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    with open(update, "rb") as file:
        assert read_manifest(file, public) == manifest
    return update


def main() -> None:
    parser = argparse.ArgumentParser(description="Sign a program package.")
    parser.add_argument("package", type=Path)
    package = parser.parse_args().package
    require_own_terminal()
    manifest = describe(package, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    print(f"Version:   {manifest.version}\nSHA-256:   {manifest.sha256}\nChanges:\n")
    print(manifest.changes)
    print("\nEvery installed Motordoktor will accept the signed update.")
    if input("Type the version number to sign it: ").strip() != manifest.version:
        raise SystemExit("Not signed.")
    print(f"Signed: {sign(package, manifest, load_key(key_path()))}")


if __name__ == "__main__":
    main()
