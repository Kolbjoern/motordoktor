# Motordoktor

A desktop program for reading car diagnostics through OBD-II. Under development: it can read
fault codes from an emulated car. Reading through a USB adapter is made, but not tested with a real
adapter or car yet. A demo mode with a
made-up car is built in, and it can update itself. Cars are recognised by their VIN, and each reading
is saved in the car's history. Codes are explained, with possible causes, and the warning light,
self-tests and freeze frame are read too. Earlier connections can be replayed, and saved
as problem reports.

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
another. Without codes, the car has none. The first code gets a freeze frame.

```sh
.venv/bin/python tests/emulator/run_emulator.py 0133 2002 C100
.venv/bin/motordoktor
```

Choose which made-up car it is with `--car`: `toyota`, `caddy-2014`, `caddy-2016`, `volvo` or `no-vin`.

Cars, history, settings, communication logs and backups are stored in `~/.local/share/motordoktor/`. A log, or a problem
report from another computer, can be replayed from the page with logs. A complete report contains
the VIN if the car gave it, and so do the database and the backups. Keep these files outside the
repository.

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

### Releases

Updates are signed with a key that exists only on the owner's computer and on paper. Create it once,
in your own terminal, and commit the public part in `src/motordoktor/services/release_key.py`:

```sh
.venv/bin/python -m tools.signing_key create
```

`confirm` checks the paper copy, and `restore` makes the key file again from it.

Set the version number and the changelog, commit, and push a tag such as `v0.3.1`. GitHub then runs
the tests, builds, and makes a draft that only the owner can see. Try it, sign it and publish it:

```sh
gh release download v0.3.1 --dir dist --clobber
.venv/bin/python -m tools.sign_update dist/motordoktor-0.3.1-linux-x86_64.tar.gz
gh release upload v0.3.1 dist/motordoktor-0.3.1-linux-x86_64.update
gh release delete-asset v0.3.1 motordoktor-0.3.1-linux-x86_64.tar.gz
gh release edit v0.3.1 --draft=false
```

The `.deb` is for the first installation, and when the launcher has changed. The `.update` file is
for everything else. It can also be copied to a USB drive.

### Private data

This repository is public. The Git hooks stop a commit that contains something that looks like a
VIN, in plain text or as the hexadecimal bytes a car sends, or anything on the private list. They
also require a GitHub noreply email address. GitHub runs the general check again.

The check cannot read compressed files or images. Look through these yourself.

Made-up VINs are stopped too. In tests, put them together from parts.

### Descriptions of fault codes

`src/motordoktor/data/codes.json` is made from a fixed version of
[OBDex](https://github.com/foerbsnavi/OBDex), and is never changed by hand. What is kept, and why, is
explained in `tools/make_code_texts.py`, and what was checked in `docs/obdex-check.md`. To make it
again from a clone of OBDex at that version:

```sh
.venv/bin/python -m tools.make_code_texts FOLDER
```

## Licence

[MIT](LICENSE). ELM327-emulator is used for testing only. Its licence does not allow commercial
use, and it is never included in the program. The descriptions of
fault codes are made from OBDex, which is dedicated to the public domain (CC0 1.0).
