# Motordoktor

A desktop program for reading car diagnostics through OBD-II. Under development, and there is
nothing to install yet.

## Development

Requires Python 3.13 or newer. Run once after cloning:

```sh
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements-dev.txt
git config core.hooksPath tools/hooks
```

Then create `~/.config/motordoktor/private-data.txt` with VINs and registration numbers that must
never be published, one per line. Commits are stopped if the file is missing.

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

[MIT](LICENSE)
