#!/bin/sh
# Installs, starts and removes the .deb in dist/ on clean systems. Needs Podman or Docker.
# The virtual systems have no screen, so the menu and the window must still be tried by hand.
set -eu
cd "$(dirname "$0")/../.."
engine=$(command -v podman || command -v docker)
results=$(mktemp -d)
trap 'rm -r "$results"' EXIT

check() {
    "$engine" run --rm --security-opt label=disable -v "$PWD/dist:/deb:ro" "$1" sh -euc '
        apt-get update -qq
        DEBIAN_FRONTEND=noninteractive apt-get install -qq -y --no-install-recommends \
            /deb/motordoktor_*_amd64.deb >/tmp/install 2>&1 || {
            cat /tmp/install; exit 1; }
        # Listed from the file, because these small systems leave out documentation when installing.
        dpkg-deb --contents /deb/motordoktor_*_amd64.deb >/tmp/contents
        for name in README LGPL-3 GPL-3 python pyserial obdex pyinstaller cryptography-LICENSE cffi-LICENSE ubuntu/libxcb-cursor0; do
            grep -q "/doc/motordoktor/licenses/$name.txt" /tmp/contents || {
                echo "Missing licence: $name"; exit 1; }
        done
        useradd -m bil
        cat >/tmp/start <<"END"
command=$(sed -n "s/^Exec=//p" /usr/share/applications/motordoktor.desktop)
export QT_QPA_PLATFORM=offscreen
app=$HOME/.local/share/motordoktor-app
fail() { echo "$1"; ls -la "$app" "$app/versions"; cat "$app/last-start.log"; exit 1; }
timeout 90 $command &
launcher=$!
waited=0
until ls /tmp/motordoktor-*/started >/dev/null 2>&1; do # made when the window opens
    kill -0 $launcher || fail "The program stopped before its window opened"
    test $waited -lt 60 || fail "No window after 60 seconds"
    sleep 1
    waited=$((waited + 1))
done
echo "The window opened after about $waited seconds"
sleep 5
kill -0 $launcher || fail "The program stopped after its window opened"
kill $launcher
test -s "$app/state.json" || fail "No state.json"
if grep -iE "error|traceback" "$app/last-start.log"; then fail "The log contains an error"; fi
# What a real window needs. A library that is missing here must be added to the package.
! LD_LIBRARY_PATH=$(echo "$app"/versions/*/_internal) \
    ldd "$app"/versions/*/_internal/PySide6/Qt/plugins/platforms/libqxcb.so | grep "not found"
END
        su bil -c "sh -eu /tmp/start"
        dpkg -r motordoktor >/dev/null
        test ! -e /opt/motordoktor
        test -d /home/bil/.local/share/motordoktor-app
    '
}

for image in ubuntu:22.04 debian:12 ubuntu:24.04; do
    (check "docker.io/library/$image" && touch "$results/$image") &
done
wait
failed=0
for image in ubuntu:22.04 debian:12 ubuntu:24.04; do
    if [ -e "$results/$image" ]; then echo "$image: passed"; else echo "$image: FAILED"; failed=1; fi
done
exit $failed
