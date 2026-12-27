# Motordoktor

A desktop program for reading car diagnostics through OBD-II. Under development: it can read
stored fault codes from an emulated car, but not from a real one yet, and has no installer. A demo
mode with a made-up car is built in.

## Development

Requires Python 3.13 or newer. Run once after cloning:

```sh
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements-dev.txt
.venv/bin/pip install --no-deps --no-build-isolation -e .
git config core.hooksPath tools/hooks
```

Then create `~/.config/motordoktor/private-data.txt` with VINs and registration numbers that must
never be published, one per line. Commits are stopped if the file is missing.

Start an emulated car in one terminal, with the fault codes it should have, and the program in
another. Without codes, the car has none.

```sh
.venv/bin/python tests/emulator/run_emulator.py 0133 2002 C100
.venv/bin/motordoktor
```

Settings and communication logs are stored in `~/.local/share/motordoktor/`.

Build the program package, and start it the way an installed program starts:

```sh
.venv/bin/python tools/build_package.py
python3 dist/launcher.py
```

The launcher unpacks the package to `~/.local/share/motordoktor-app/`. It does not unpack a version
that is already there, so delete `versions/` in that folder to try a new build of the same version.
A package built on a new Linux system may not start on an older one.

Build the `.deb` in the fixed Ubuntu 22.04 environment, and check it on clean systems. This needs
Podman or Docker:

```sh
packaging/linux/build.sh
tests/package/check_deb.sh
```

Run the checks:

```sh
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy && .venv/bin/pytest
```

### Private data

This repository is public. The Git hooks stop a commit that contains something that looks like a
VIN, in plain text or as the hexadecimal bytes a car sends, or anything on the private list. They
also require a GitHub noreply email address. GitHub runs the general check again.

The check cannot read compressed files or images. Look through these yourself.

Made-up VINs are stopped too. In tests, put them together from parts.

## Licence

[MIT](LICENSE). ELM327-emulator is used for testing only. Its licence does not allow commercial
use, and it is never included in the program.
