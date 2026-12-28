"""Makes docs/screenshot.png: xvfb-run -a -s "-screen 0 1366x900x24" python3 tests/screenshot.py"""

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOLDER = tempfile.TemporaryDirectory()
for variable in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
    os.environ[variable] = FOLDER.name
sys.path.insert(0, str(ROOT))

from battleships import window as module  # noqa: E402
from battleships.engine import Engine  # noqa: E402
from battleships.game import COMPUTER  # noqa: E402

window = module.Window(seed=21)
window.settings.update(player="Helioth", shots=False, delay=0, analysis=True)
window.show_all()
window._random_placement()
window._main_action()


def pump(until):
    while not until():
        module.Gtk.main_iteration_do(False) or time.sleep(0.002)


player = Engine(9)
for _ in range(3):
    pump(lambda: window.stage == "aiming" and window.chances is not None)
    game = window.game
    for index in player.volley(game.seas[COMPUTER].knowledge(), game.shots("player")):
        window._press_enemy(index)
    if game.turns["player"] < 2:
        window._main_action()
for index in window.aims[-5:]:
    window._press_enemy(index)
end = time.monotonic() + 0.5
pump(lambda: time.monotonic() > end)
surface = window.get_window()
module.Gdk.pixbuf_get_from_window(
    surface, 0, 0, surface.get_width(), surface.get_height()
).savev(str(ROOT / "docs" / "screenshot.png"), "png", [], [])
os._exit(0)
