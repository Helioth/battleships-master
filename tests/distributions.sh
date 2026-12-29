#!/usr/bin/env bash
# Installs the game with install.sh in containers of other distributions, then plays whole games there.
# Needs Docker and Xvfb. Downloads several hundred MB; the images that were not there before are removed.
#   tests/distributions.sh [image…]
cd "$(dirname "$(readlink -f "$0")")/.." || exit 1
images=("$@")
(( ${#images[@]} )) || images=(
    debian:12 ubuntu:22.04 ubuntu:24.04 fedora:latest almalinux:9 opensuse/tumbleweed
    archlinux:latest alpine:latest ghcr.io/void-linux/void-glibc-full:latest
)
logs="$(mktemp -d)"
trap 'kill "${screens[@]}"; rm -rf "$logs"' EXIT

# shellcheck disable=SC2016
STEPS='
set -e
command -v apt-get >/dev/null && apt-get update -qq
command -v pacman >/dev/null && pacman -Sy --noconfirm >/dev/null
command -v xbps-install >/dev/null && xbps-install -Syu xbps >/dev/null
mkdir /tmp/archive && cp -R /game/. /tmp/archive/ && rm -rf /tmp/archive/.git
if sh /tmp/archive/install.sh </dev/null; then echo "nothing was missing?"; exit 1; fi
sh /tmp/archive/install.sh --yes
cp -R /tmp/archive/tests /tmp/tests && rm -rf /tmp/archive
entry=/root/.local/share/applications/io.github.helioth.BattleShipsMaster.desktop
game=/root/.local/share/battleships-master/game
python="$(sed -n "s/^Exec=\"\([^\"]*\)\".*/\1/p" $entry)"
test -f "$(sed -n s/^Icon=//p $entry)"
"$python" --version
"$python" $game/battleships_master.py --version
cp -R /tmp/tests $game/tests
"$python" $game/tests/window_probe.py
sh $game/install.sh --uninstall
test ! -e $entry && test ! -e $game && echo INSTALLED, PLAYED AND REMOVED
'
one() {
    local image="$1" log="$logs/$2" screen="$3" known=0
    docker image inspect "$image" >/dev/null 2>&1 && known=1
    timeout 900 docker run --rm --network host -e DISPLAY=":$screen" -e PYTHONDONTWRITEBYTECODE=1 \
        -v /tmp/.X11-unix:/tmp/.X11-unix -v "$PWD:/game:ro" "$image" sh -c "$STEPS" >"$log" 2>&1
    echo $? >"$log.status"
    (( known )) || docker image rm "$image" >/dev/null 2>&1
}
number=90
for index in "${!images[@]}"; do
    # One virtual screen for each: on the same one, the windows would hide each other
    while [[ -e /tmp/.X11-unix/X$number ]]; do (( number++ )); done
    Xvfb ":$number" -screen 0 1366x768x24 -ac -nolisten tcp >/dev/null 2>&1 &
    screens+=($!)
    one "${images[index]}" "$index" "$number" & jobs+=($!)
    (( number++ ))
done
wait "${jobs[@]}"
failed=0
for index in "${!images[@]}"; do
    echo "== ${images[index]}"
    if [[ $(<"$logs/$index.status") == 0 ]]; then tail -n 2 "$logs/$index"; else tail -n 25 "$logs/$index"; failed=1; fi
done
exit "$failed"
