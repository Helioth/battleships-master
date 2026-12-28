#!/bin/sh
# Installs BattleShips Master for the current user, on any Linux distribution:
#   - installs the missing packages, after asking, with the package manager of the distribution;
#   - adds the game, with its icon, to the application menu.
#
#   ./install.sh               run it again at any time, for example after moving the folder
#   ./install.sh --yes         does not ask before installing packages
#   ./install.sh --uninstall   removes the game from the menu; scores and settings are kept
#
# From a clone, the game stays where it is. From an archive, or if this file was downloaded alone,
# the game is first put in ~/.local/share/battleships-master/game.
set -eu

REPOSITORY="https://github.com/Helioth/battleships-master.git"
ID="io.github.helioth.BattleShipsMaster"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
ENTRY="$DATA/applications/$ID.desktop"
COPY="$DATA/battleships-master/game"
HERE="$(dirname "$(readlink -f "$0")")"

say() { printf '%s\n' "$*"; }
fail() { say "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

refresh_menu() {
    if have update-desktop-database; then
        update-desktop-database "$DATA/applications" 2>/dev/null || true
    fi
}

yes=0
uninstall=0
for argument in "$@"; do
    case "$argument" in
        -y | --yes) yes=1 ;;
        --uninstall) uninstall=1 ;;
        -h | --help) sed -n '2,12s/^# \{0,1\}//p' "$0"; exit 0 ;;
        *) fail "Unknown option: $argument (see --help)" ;;
    esac
done
if [ "$(id -u)" = 0 ] && [ -n "${SUDO_USER:-}" ]; then
    fail "Run this script without sudo: the game is installed for your own account."
fi

if [ "$uninstall" = 1 ]; then
    rm -f "$ENTRY"
    refresh_menu
    say "The game is no longer in the menu."
    if [ -f "$COPY/battleships_master.py" ]; then
        rm -rf "$COPY"
        say "Removed: $COPY"
    fi
    say "Your scores and settings are kept in $DATA/battleships-master and ${XDG_CONFIG_HOME:-$HOME/.config}/battleships-master."
    exit 0
fi

# ---------------------------------------------------------------- packages

# Python 3.9 or later that can open a window, draw in it and compute
CHECK='
import sys
assert sys.version_info >= (3, 9)
import cairo, cryptography, gi, numpy
gi.require_version("Gtk", "3.0")
gi.require_foreign("cairo")
from gi.repository import Gtk
'

find_python() {
    # That of the distribution first: another one (pyenv, conda…) seldom has GTK
    for python in /usr/bin/python3 /usr/bin/python3.[0-9]* "$(command -v python3 || true)"; do
        if [ -x "$python" ] && "$python" -c "$CHECK" 2>/dev/null; then
            say "$python"
            return
        fi
    done
}

# Sets “manager”, the command that installs packages, and “packages”
find_packages() {
    manager=""
    packages=""
    if [ -e /run/ostree-booted ] || [ -e /etc/NIXOS ]; then
        return # packages are not installed one by one on these systems
    elif have apt-get; then # Debian, Ubuntu, Linux Mint, Pop!_OS, Raspberry Pi OS…
        manager="apt-get install -y"
        packages="python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 python3-numpy python3-cryptography librsvg2-common"
    elif have dnf; then # Fedora, RHEL, AlmaLinux, Rocky Linux…
        manager="dnf install -y"
        packages="python3 python3-gobject python3-cairo gtk3 python3-numpy python3-cryptography librsvg2"
    elif have zypper; then # openSUSE
        manager="zypper --non-interactive install"
        packages="python3 python3-gobject python3-gobject-Gdk python3-gobject-cairo typelib-1_0-Gtk-3_0 python3-numpy python3-cryptography gdk-pixbuf-loader-rsvg"
    elif have pacman; then # Arch Linux, Manjaro, EndeavourOS…
        manager="pacman -S --needed --noconfirm"
        packages="python python-gobject python-cairo gtk3 python-numpy python-cryptography librsvg"
    elif have apk; then # Alpine Linux, postmarketOS
        manager="apk add"
        packages="python3 py3-gobject3 py3-cairo gtk+3.0 py3-numpy py3-cryptography librsvg font-dejavu"
    elif have xbps-install; then # Void Linux
        manager="xbps-install -y"
        packages="python3 python3-gobject python3-cairo gtk+3 python3-numpy python3-cryptography librsvg dejavu-fonts-ttf"
    fi
    if [ -n "$packages" ] && ! have git; then
        packages="$packages git" # to get the game and its updates
    fi
}

# Runs a command as the administrator
as_root() {
    if [ "$(id -u)" = 0 ]; then
        "$@"
    elif have sudo; then
        sudo "$@"
    elif have doas; then
        doas "$@"
    elif have pkexec; then
        pkexec "$@"
    else
        fail "Run this command as root, then run this script again: $*"
    fi
}

PYTHON="$(find_python)"
if [ -z "$PYTHON" ] || { [ ! -f "$HERE/battleships_master.py" ] && ! have git; }; then
    find_packages
    if [ -z "$packages" ]; then
        fail "Some of these are missing: Python 3.9 or later, PyGObject, pycairo, GTK 3 with its introspection
files, NumPy, the Python package “cryptography”, librsvg and Git. Install them with the tools of your distribution, then run this script again."
    fi
    say "Some packages are missing. This command installs them:" "" >&2
    say "  $manager $packages" >&2
    if [ "$yes" = 0 ]; then
        [ -t 0 ] || fail "Run it as root, then run this script again."
        printf 'Run it now? [Y/n] '
        read -r answer
        case "$answer" in
            "" | [Yy]*) ;;
            *) fail "Nothing was installed." ;;
        esac
    fi
    # shellcheck disable=SC2086  # one word for each package
    as_root $manager $packages || fail "The packages could not be installed."
    PYTHON="$(find_python)"
    [ -n "$PYTHON" ] || fail "The packages are installed, but Python still cannot open a window with GTK 3."
fi

# ---------------------------------------------------------------- game

if [ ! -f "$HERE/battleships_master.py" ]; then
    if [ -d "$COPY/.git" ]; then
        say "The game is already in $COPY. Its updates are in its Information menu."
    else
        [ ! -e "$COPY" ] || fail "$COPY already exists. Run “$0 --uninstall” first."
        mkdir -p "$(dirname "$COPY")"
        git clone --quiet "$REPOSITORY" "$COPY" || fail "The game could not be downloaded from $REPOSITORY"
    fi
    HERE="$COPY"
elif [ ! -e "$HERE/.git" ] && [ "$HERE" != "$COPY" ]; then
    # An archive: the folder where it was opened may well be deleted later
    rm -rf "$COPY.new"
    mkdir -p "$COPY.new"
    for item in battleships battleships_master.py assets docs install.sh CHANGELOG.md README.md LICENSE; do
        [ ! -e "$HERE/$item" ] || cp -R "$HERE/$item" "$COPY.new/"
    done
    rm -rf "$COPY"
    mv "$COPY.new" "$COPY"
    HERE="$COPY"
fi

# ---------------------------------------------------------------- menu

case "$HERE$PYTHON" in
    *[\"\\\`\$%]*) fail "Menus do not accept the characters \" \\ \` \$ % in the name of a folder: $HERE" ;;
esac
mkdir -p "$DATA/applications"
cat > "$ENTRY" <<EOT
[Desktop Entry]
Version=1.0
Type=Application
Name=BattleShips Master
GenericName=Naval battle
Comment=Sink the fleet of the computer before it sinks yours
Exec="$PYTHON" "$HERE/battleships_master.py"
Icon=$HERE/assets/battleships-master.svg
Terminal=false
Categories=Game;BoardGame;
StartupNotify=true
StartupWMClass=$ID
Keywords=Battleship;Naval;Ships;
EOT
chmod 0644 "$ENTRY"
if have desktop-file-validate; then
    desktop-file-validate "$ENTRY"
fi
refresh_menu
say "BattleShips Master is installed: look for it among the games of your menu."
say "It can also be started with: $PYTHON \"$HERE/battleships_master.py\""
