#!/bin/sh
# Builds the .deb in the fixed Ubuntu environment. The result is in dist/. Needs Podman or Docker.
set -eu
cd "$(dirname "$0")/../.."
engine=$(command -v podman || command -v docker)

"$engine" build -t motordoktor-build -f packaging/linux/Containerfile .
mkdir -p dist
# The source is read-only and copied, so that nothing from this computer's own builds is used.
"$engine" run --rm --network none --security-opt label=disable \
    -v "$PWD:/source:ro" -v "$PWD/dist:/out" motordoktor-build sh -euc '
        mkdir /work
        cd /source
        cp -r LICENSE src launcher packaging tools /work
        cd /work
        PYTHONPATH=src /venv/bin/python tools/build_package.py
        /venv/bin/python tools/build_deb.py
        cp dist/*.tar.gz dist/*.deb /out
    '
ls -l dist/*.deb
