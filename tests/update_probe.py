"""The real game updates itself and starts again. Needs a display and dbus-run-session:

    xvfb-run -a python3 tests/update_probe.py [folder for the screenshots]

The game is a copy that follows a repository on the disk. The version that it installs has a
launcher which only writes its version and the battle in progress in a file: this file proves that
it was started, and that nothing was lost.
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from published import Published  # noqa: E402

# Runs inside the copy, in place of the player
PLAYER = '''
import runpy, sys, time
from pathlib import Path
copy, pictures = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, str(copy))
from battleships import information, window as module
Gtk, Gdk, GLib = module.Gtk, module.Gdk, module.GLib

def picture(widget, name):
    if pictures:
        surface = widget.get_window()
        Gdk.pixbuf_get_from_window(
            surface, 0, 0, surface.get_width(), surface.get_height()
        ).savev(f"{pictures}/{name}.png", "png", [], [])

def steps():
    """Each “yield” waits for its condition."""
    windows = Gtk.Window.list_toplevels
    yield lambda: any(isinstance(w, module.Window) and w.get_mapped() for w in windows())
    window = next(w for w in windows() if isinstance(w, module.Window))
    window._set("shots", False)
    window._set("player", "Ann")
    window._random_placement()
    window._main_action()  # a battle is in progress: the new version must find it
    for index in (3, 50, 399):
        window._press_enemy(index)
    items = window.menu.get_children()
    next(item for item in items if item.get_label() == "About").activate()
    dialog = next(w for w in windows() if isinstance(w, information.AboutDialog))
    install, restart = dialog.actions["install"], dialog.actions["restart"]
    yield install.get_visible
    assert "9.0.0" in dialog.detail.get_text() and not restart.get_visible()
    yield None
    picture(dialog, "update-1-available")
    install.clicked()
    dialog.response(Gtk.ResponseType.CLOSE)  # refused during the installation
    assert not dialog.closed
    yield restart.get_visible
    assert dialog.headline.get_text() == "Update installed" and not install.get_visible()
    yield None
    picture(dialog, "update-2-installed")
    restart.clicked()  # no question: nothing is lost

script, condition, since = steps(), next(steps()), time.monotonic()
script.send(None)

def advance():
    global condition, since
    late = time.monotonic() - since
    assert late < 30, "nothing happens any more"
    if late > 0.4 if condition is None else condition():
        since = time.monotonic()
        try:
            condition = next(script)
        except StopIteration:
            return False
    return True

def failed(*error):
    sys.__excepthook__(*error)
    module.os._exit(1)

sys.excepthook = failed
GLib.timeout_add(20, advance)
sys.argv = [str(copy / "battleships_master.py")]
runpy.run_path(sys.argv[0], run_name="__main__")
'''

# A bus of its own, which cannot start the services of the desktop
BUS = """<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen><policy context="default">
<allow send_destination="*"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>"""

with tempfile.TemporaryDirectory(prefix="battleships-update-") as folder:
    github, marker = Published(folder), Path(folder) / "started"
    (github.source / "battleships_master.py").write_text(
        "from pathlib import Path\nfrom battleships import VERSION, unfinished\n"
        "game, aims, helping = unfinished.load()\n"
        f"Path({str(marker)!r}).write_text(f'{{VERSION}} {{aims}} {{game.turn}}')\n"
    )
    github.publish("9.0.0", "Submarines dive.")
    environment = dict(os.environ, NO_AT_BRIDGE="1")
    for name in ("DATA_HOME", "CONFIG_HOME", "CACHE_HOME", "RUNTIME_DIR"):
        environment[f"XDG_{name}"] = str(Path(folder) / name)
    (Path(folder) / "RUNTIME_DIR").mkdir(mode=0o700)
    (Path(folder) / "bus.conf").write_text(BUS)
    pictures = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else ""
    bus = ["dbus-run-session", f"--config-file={folder}/bus.conf", "--"]
    command = [*bus, sys.executable, "-c", PLAYER, str(github.copy), pictures]
    game = subprocess.run(command, env=environment, timeout=60)
    assert game.returncode == 0, f"the game ended with {game.returncode}"
    assert marker.exists(), "the game did not start again"
    assert marker.read_text() == "9.0.0 [3, 50, 399] player", marker.read_text()
print("Update: installed from the menu, new version started, with the battle in progress")
