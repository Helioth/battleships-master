"""Plays whole battles in the real window, with its own folders. Needs a display:

    xvfb-run -a python3 tests/window_probe.py [folder for the screenshots]
"""

import json
import os
import random
import sqlite3
import subprocess
import sys
import tempfile
import time
import warnings
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cairo
import numpy as np

HOME = tempfile.TemporaryDirectory(prefix="battleships-probe-")
for variable in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
    os.environ[variable] = str(Path(HOME.name) / variable)
os.environ["NO_AT_BRIDGE"] = "1"
os.environ["DBUS_SESSION_BUS_ADDRESS"] = "disabled:"  # the desktop of this computer has no say
# A desktop with a dark theme
gtk = Path(os.environ["XDG_CONFIG_HOME"]) / "gtk-3.0" / "settings.ini"
gtk.parent.mkdir(parents=True)
gtk.write_text("[Settings]\ngtk-theme-name=Adwaita\ngtk-application-prefer-dark-theme=1\n")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from battleships import VERSION, YEARS, random_window, unfinished, update  # noqa: E402
from battleships import window as module  # noqa: E402
from battleships.appearance import is_dark  # noqa: E402
from battleships.database import Database  # noqa: E402
from battleships.game import COMPUTER, LEFT, LOST, PLAYER, WON  # noqa: E402
from battleships.random_battles import FULL, LOWEST  # noqa: E402
from battleships.rules import CELLS, FLEET  # noqa: E402
from battleships.scores import statistics  # noqa: E402

Gtk, Gdk, GLib = module.Gtk, module.Gdk, module.GLib
PICTURES = Path(sys.argv[1]) if len(sys.argv) > 1 else None


def failed(*error):
    """GTK only prints the errors of what it calls, then goes on: here, they end the tests."""
    sys.__excepthook__(*error)
    sys.stderr.flush()
    os._exit(1)


sys.excepthook = failed
warnings.filterwarnings("error", category=DeprecationWarning, module="battleships")  # tomorrow's errors


def wait(condition, limit=30):
    end = time.monotonic() + limit
    while not condition():
        assert time.monotonic() < end, "nothing happens any more"
        Gtk.main_iteration_do(False) or time.sleep(0.002)


def settle(seconds=0.15):
    end = time.monotonic() + seconds
    wait(lambda: time.monotonic() > end)


def picture(widget, name):
    settle()
    if PICTURES:
        surface = widget.get_window()
        pixels = Gdk.pixbuf_get_from_window(surface, 0, 0, surface.get_width(), surface.get_height())
        pixels.savev(str(PICTURES / f"{name}.png"), "png", [], [])


def pointer(view, index, button=1):
    """A real click of the mouse on a cell."""
    size, left, top = view.geometry()
    event = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
    event.button.window = view.get_window()
    event.button.button = button
    event.button.x = left + (index % 20 + 0.5) * size
    event.button.y = top + (index // 20 + 0.5) * size
    event.button.device = Gdk.Display.get_default().get_default_seat().get_pointer()
    view.event(event)


def key(window, name):
    event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
    event.key.window = window.get_window()
    event.key.keyval = Gdk.keyval_from_name(name)
    assert window.emit("key-press-event", event), f"key {name} ignored"


def answer_dialog(title, response, name, fill=None):
    """Answers the dialog of this title (or question), once it is on the screen."""

    def look():
        for dialog in Gtk.Window.list_toplevels():
            if (
                isinstance(dialog, Gtk.Dialog)
                and dialog.get_visible()
                and title in (dialog.get_title(), isinstance(dialog, Gtk.MessageDialog) and dialog.props.text)
            ):
                GLib.timeout_add(200, act, dialog)
                return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def act(dialog):
        if fill:
            next(w for w in inside(dialog) if isinstance(w, Gtk.Entry)).set_text(fill)
        if PICTURES:
            surface = dialog.get_window()
            Gdk.pixbuf_get_from_window(
                surface, 0, 0, surface.get_width(), surface.get_height()
            ).savev(str(PICTURES / f"{name}.png"), "png", [], [])
        dialog.response(response)
        return GLib.SOURCE_REMOVE

    GLib.timeout_add(50, look)


def inside(widget):
    """This widget and all that it holds."""
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from inside(child)


def shown_text(widget):
    """Everything that can be read in a dialog."""
    if isinstance(widget, Gtk.Label):
        return widget.get_text()
    if isinstance(widget, Gtk.TextView):
        return widget.get_buffer().props.text
    children = widget.get_children() if isinstance(widget, Gtk.Container) else []
    return " ".join(map(shown_text, children))


def check_themes(window):
    """The desktop is dark: the game follows it, unless it is told otherwise."""
    assert is_dark(window), "the theme of the desktop is not followed"
    picture(window, "0-dark")
    dialog = window.show_preferences()
    for theme, dark in (("light", False), ("dark", True), ("system", True), ("light", False)):
        dialog.widgets["theme"].set_active_id(theme)
        settle()
        assert is_dark(window) is dark and is_dark(window.views[PLAYER]) is dark, theme
        if theme == "dark":
            picture(dialog, "0-preferences-dark")
    dialog.response(Gtk.ResponseType.CLOSE)


def check_scores(window, engines):
    """The list and the chart below it, for all the scores then for those of each family of engines."""
    dialog, seen = window.show_scores(), []
    assert dialog.choices["all"].get_active()
    chances = dialog.random
    assert abs(sum(chances) - 1) < 1e-9 and dialog.steps[7][0] == 250 and 0.169 < chances[7] < 0.17, chances
    for shown in ("1.x", "2.x", "all"):
        dialog.choices[shown].set_active(True)
        rows = [tuple(row) for row in dialog.list]
        points = [row[1] for row in rows]
        assert points == [row[0] for row in window.scores.scores(shown)]
        assert dialog.steps == statistics(points)[2], "the chart is not that of the list"
        assert dialog.summary.get_text().startswith(f"{len(rows)} battle")
        assert module.load_settings()["scores"] == shown and dialog.random == chances
        seen.append(Counter(row[5] for row in rows))
        picture(dialog, f"7-scores-{shown}-{window.game.engine_name}")
    # What the mouse tells over the bars
    tips, slot = [], (dialog.chart.get_allocated_width() - 28) / len(dialog.steps)
    for column in range(len(dialog.steps)):
        assert dialog._tell_step(dialog.chart, 14 + (column + 0.5) * slot, 0, False, SimpleNamespace(set_text=tips.append))
    for column, name, chance in (
        (7, "250 to 299", "16.93"), (16, "700 to 749", "0.0002\u00a0% (2.0 × 10⁻⁴\u00a0%)"),
        (17, "750 to 799", "3.4 × 10⁻⁶\u00a0%"),
    ):  # fmt: skip
        assert tips[column].startswith(f"{name} points\n") and f"\nAt random: {chance}" in tips[column], tips[column]
    dialog.choices["2.x" if window.game.engine_name[0] == "2" else "1.x"].set_active(True)
    dialog.response(Gtk.ResponseType.CLOSE)
    new = {name: number for name, number in engines.items() if name[0] == "2"}
    old = {name: number for name, number in engines.items() if name[0] == "1"}
    assert seen == [Counter({"1.x": 494, **old}), Counter(new), Counter({"1.x": 494, **engines})], seen
    # A battle just won is always in the list that follows it
    for listed in ("1.x", "2.x"):
        window._set("scores", listed)
        dialog = window.show_scores(1)
        assert dialog.choices[listed if listed[0] == window.game.engine_name[0] else "all"].get_active()
        dialog.response(Gtk.ResponseType.CLOSE)
        assert module.load_settings()["scores"] == listed, "only this list was to change"
    window._set("scores", "all")


def check_random_battles(window):
    """They are played in a window of their own, while the scores are shown, then closed."""

    def total():
        return sum(map(sum, window.scores.random_scores()))

    before = total()
    scores = window.show_scores()
    note = scores.random_note.get_text()
    assert note.startswith("Without any engine: both sides play at random and you start. 62\u00a0% won, 291 points"), note
    assert "\n10¹⁴ battles run." in note, note
    button = next(w for w in inside(scores) if isinstance(w, Gtk.Button) and w.get_label() == "Run more random battles…")
    button.clicked()
    more = window.random_window
    assert more.get_visible() and more.get_group() is not scores.get_group(), "the scores keep all the clicks"
    button.clicked()
    assert window.random_window is more, "one window is enough"
    wait(lambda: more.added.any())
    assert total() == before, "nothing is written so soon"
    for running in (False, True):  # while there are only a few battles
        more.pause.clicked()
        assert more.workers.running is running and all(thread.is_alive() for thread in more.workers.threads) is running
    before = total() - int(more.added.sum())
    stored = total()
    more.saved -= 60
    wait(lambda: total() > stored)
    # A score that nobody had seen: it shines, and it is told
    wait(lambda: more.added.sum() > 10**6)
    rare = int(np.flatnonzero(more.before[0])[-1])
    more.before[0, rare] = more.added[0, rare] = 0
    with more.workers.lock:
        more.workers.new[0, rare] += 1
    wait(lambda: more.sparks)
    assert list(more.sparks) == [rare + LOWEST]
    settle(0.8)
    assert f"new: {rare + LOWEST}" in more.titles["collection"].get_text(), more.titles["collection"].get_text()
    assert more.dots and more.zoom and "magnified" in more.titles["change"].get_text()
    picture(more, "13-random")
    scores.response(Gtk.ResponseType.CLOSE)
    # The battles come by packets, but the counters turn slowly, and never backwards
    shown, end = [more.shown[-1]], time.monotonic() + 4
    while time.monotonic() < end:
        settle(0.05)
        shown.append(more.shown[-1])
    assert shown == sorted(shown) and len(set(shown)) > 40 and shown[-1] <= more.added.sum(), shown
    more.pause.clicked()
    assert not more.workers.running and more.pause.get_label() == "Continue"
    added = int(more.added.sum())
    settle(0.7)
    assert more.added.sum() == added and total() == before + added
    settle(2.5)
    assert more.shown[-1] == added and not more.dots, "the counters stop on the exact numbers"
    assert "The player wins 62.11" in more.values.get_text(), more.values.get_text()
    # What the mouse tells over the bars
    tips, chart = [], more.areas["pile"]
    left, step = random_window.LEFT, random_window.BAR * more._scale(chart)
    for bar in range(len(more.old)):
        assert more._tell(chart, left + (bar + 0.5) * step, 0, False, SimpleNamespace(set_text=tips.append))
    assert tips[0].startswith("−314 to −305 points\nBattles won: 0, 0 of them") and "never seen" in tips[0], tips[0]
    assert "\nProbability now: 3.525" in tips[60] and "\nProbability now: 8.7 × 10⁻⁸\u00a0%" in tips[110], tips
    assert tips[60].split("\nChange: ")[1][0] in "+\u2212" and " × 10⁻" in tips[60], tips[60]
    picture(more, "13-random-paused")
    more.pause.clicked()
    wait(lambda: more.added.sum() > added)
    # The numbers of the table have an end
    more.before[0, 600] += FULL
    wait(lambda: not more.workers.running)
    assert "9 × 10¹⁸ battles: the table is full" in more.values.get_text() and not more.pause.get_sensitive()
    more.destroy()
    assert window.random_window is None and not more.workers.running
    assert total() == before + more.added.sum(), "the last battles were lost"
    # The end of the game ends them too: see check_next_start
    window.play_random_battles()


def check_reset(window):
    """The random battles are erased after a confirmation, and nothing else is."""

    def total():
        return sum(map(sum, window.scores.random_scores()))

    def answer(response):
        reset.clicked()
        settle(0.3)
        assert more.question.get_visible() and more.question.get_group() is more.get_group()
        more.question.response(response)
        assert more.question is None

    more, kept = window.random_window, (window.scores.scores(), window.scores.battles())
    reset = next(w for w in inside(more) if isinstance(w, Gtk.Button) and w.get_label() == "Reset statistics")
    wait(lambda: more.added.any())
    scores = window.show_scores()
    before, workers = total(), more.workers
    reset.clicked()
    settle(0.3)
    text = more.question.props.secondary_text
    assert "All of them will be erased, " in text and "10¹⁴ so far" in text and "scores are kept" in text, text
    picture(more.question, "14-reset")
    more.question.response(Gtk.ResponseType.CANCEL)
    assert more.workers is workers and workers.running and total() >= before and more.before.any()
    # An error of the database: nothing changes
    with mock.patch.object(window.scores, "reset_random", side_effect=sqlite3.OperationalError("locked")):
        answer(Gtk.ResponseType.OK)
    assert "Not reset: locked" in more.values.get_text(), more.values.get_text()
    assert more.workers is workers and workers.running and more.before.any() and total() >= before
    # While they are paused: everything is empty, and can be drawn
    more.pause.clicked()
    answer(Gtk.ResponseType.OK)
    assert not workers.running and not more.workers.running and more.pause.get_label() == "Continue"
    assert total() == 0 and not more.before.any() and not more.added.any() and not more.sparks and not more.dots
    assert more.values.get_text().startswith("No battle won yet\n"), more.values.get_text()
    picture(more, "14-reset-empty")
    assert "\nNo battle won yet" in scores.random_note.get_text(), scores.random_note.get_text()
    assert not any(scores.random)
    scores.steps = [(low, 0) for low, _ in scores.steps]  # nor any high score
    scores._draw_steps(scores.chart, cairo.Context(cairo.ImageSurface(cairo.Format.ARGB32, 800, 200)))
    scores.response(Gtk.ResponseType.CLOSE)
    # They begin again from a single one; everything is found again at the next opening
    more.pause.clicked()
    wait(lambda: more.added[0].any())
    assert more.added.sum() < 1000, "the first battles come one by one"
    assert "everything is new" in more.titles["change"].get_text(), more.titles["change"].get_text()
    assert "from this run alone" in more.titles["probability"].get_text()
    wait(lambda: more.added.sum() >= 1000)
    more.refresh()
    assert "± " in more.values.get_text() and "less than before" not in more.values.get_text()
    picture(more, "14-reset-again")
    more.destroy()
    found = total()
    assert found == more.added.sum()
    more = window.play_random_battles()
    assert more.before.sum() == found
    # The next run is much larger than what it is added to: the pile stays in its chart
    wait(lambda: more.added.sum() > 20 * found)
    settle(0.5)
    pile, room = (more.old + more.shown[:-1]).max(), more._full_pile() * more.top
    assert pile <= room * (1 + 1e-9), (pile, room)  # both are rounded
    # While they are running, and the table is full
    reset = next(w for w in inside(more) if isinstance(w, Gtk.Button) and w.get_label() == "Reset statistics")
    more.before[0, 600] += FULL
    wait(lambda: not more.workers.running)
    assert not more.pause.get_sensitive()
    answer(Gtk.ResponseType.OK)
    assert total() == 0 and more.pause.get_sensitive() and not more.workers.running
    more.pause.clicked()
    wait(lambda: more.added.any())
    answer(Gtk.ResponseType.OK)
    assert more.workers.running and more.pause.get_label() == "Pause" and more.added.sum() < 1000
    assert (window.scores.scores(), window.scores.battles()) == kept, "these were not to be erased"
    # The question does not outlive its window
    reset.clicked()
    question = more.question
    more.destroy()
    assert not question.get_visible() and window.random_window is None
    # The end of the game ends them too: see check_next_start
    window.play_random_battles()


def check_players(window):
    """The figures of the player, computed from the battles just played."""
    dialog = window.show_scores()
    dialog.pages.set_visible_child_name("players")
    settle(0.4)
    ((name, level, *figures),) = [tuple(row)[:6] for row in dialog.players]
    assert (name, figures) == ("Ann <&>", ["4", "2", "2", "50\u00a0%"]), figures
    assert level.endswith("?"), "four battles are not enough for a rating"
    grid = dialog.figures
    texts = [
        [grid.get_child_at(column, row) for column in (side, side + 1)] for side in (0, 2) for row in range(6)
    ]
    shown = {name.get_text(): value.get_text() for name, value in texts if name}
    assert shown["Lost"] == "2 (1 left unfinished)" and shown["With help, not counted"] == "1 battle", shown
    assert shown["Against engine 1.22"] == "1 won of 2 (50\u00a0%)", shown
    picture(dialog, "7-players")
    dialog.response(Gtk.ResponseType.CLOSE)


def check_steady_seas(window):
    """Whatever the length of the text above them, the seas keep their size."""
    news, sizes = window.news, set()
    for text in ("Short.", "Long enough for two lines. " * 5, "Far too long, whatever the window. " * 20):
        window.news = text
        window.refresh()
        settle(0.2)
        sizes |= {(view.get_allocated_width(), view.get_allocated_height()) for view in window.views.values()}
        lines = window.detail.get_layout().get_line_count()
        assert lines == (1 if len(text) < 10 else 2), (lines, text)
    assert len(sizes) == 1, sizes
    window.news = news
    window.refresh()


def check_sunk_ships(window):
    """A ship that is sunk has a colour of its own, in both themes and on both seas."""
    for theme in ("light", "dark"):
        window._set("theme", theme)
        settle(0.3)
        for side, view in window.views.items():
            size, left, top = view.geometry()
            window_of_view = view.get_window()
            colours = {}
            for index, mark in view.marks.items():
                # The middle of the left side: neither the cross nor the frame of the last volley
                x = left + index % 20 * size + round(size * 0.2)
                y = top + (index // 20 + 0.5) * size
                pixel = Gdk.pixbuf_get_from_window(window_of_view, x, y, 1, 1).get_pixels()[:3]
                if mark in ("hit", "sunk") and index not in view.recent:
                    colours.setdefault(mark, set()).add(tuple(pixel))
            assert len(colours["sunk"]) == 1, (theme, side, colours)
            (sunk,) = colours["sunk"]
            for other in colours.get("hit", ()):
                assert sum(abs(a - b) for a, b in zip(sunk, other)) > 150, (theme, side, colours)
    window._set("theme", "system")


NEXT_START = """
import json
import sys

sys.path.insert(0, sys.argv[1])
from battleships.window import DEFAULTS, Window

window = Window()
window.show_all()
battle = window.game and [window.game.record(), window.aims, window.helping, window.stage]
dialog = window.show_preferences()
shown_name = dialog.widgets["player"].get_text()
shown = {key: dialog.widgets[key].get_active() for key in ("shots", "analysis", "show_ships")}
shown |= {key: dialog.widgets[key].get_active_id() for key in ("theme", "first")}
shown["delay"] = int(dialog.widgets["delay"].get_value())
shown["engine"] = next(name for name, button in dialog.engines.items() if button.get_active())
shown["player"] = shown_name
print(json.dumps({"battle": battle, "size": window.get_size(), "used": window.settings, "shown": shown, "defaults": DEFAULTS}))
"""


def next_start():
    """What a new start of the program finds."""
    root = str(Path(__file__).resolve().parent.parent)
    done = subprocess.run(
        [sys.executable, "-c", NEXT_START, root], capture_output=True, text=True, timeout=60
    )
    assert not done.returncode, done.stderr
    return json.loads(done.stdout)


def check_next_start(window):
    """Every preference, the size of the window and the battle in progress are found again."""
    wanted = {
        "theme": "dark", "shots": True, "engine": "2.2", "analysis": True, "first": PLAYER,
        "delay": 7, "show_ships": False, "player": "Zoé",
    }  # fmt: skip
    dialog = window.show_preferences()
    dialog.engines[wanted["engine"]].set_active(True)
    dialog.widgets["delay"].set_value(wanted["delay"])
    dialog.widgets["player"].set_text(wanted["player"])
    for name in ("shots", "analysis", "show_ships"):
        dialog.widgets[name].set_active(wanted[name])
    for name in ("theme", "first"):
        dialog.widgets[name].set_active_id(wanted[name])
    dialog.response(Gtk.ResponseType.CLOSE)
    window.resize(1240, 700)
    window.settings["delay"] = 0  # not to wait for the shots of this battle
    window.new_game()
    window._random_placement()
    key(window, "f")
    wait(lambda: window.stage == "aiming")
    for index in window.game.engine.volley(window.game.seas[COMPUTER].knowledge(), 24):
        window._press_enemy(index)
    key(window, "f")
    wait(lambda: window.stage == "aiming")
    for index in [index for index in range(CELLS) if index not in window.game.seas[COMPUTER].shots][:5]:
        window._press_enemy(index)
    battle = [window.game.record(), window.aims, False, "aiming"]
    size = list(window.get_size())
    assert size[0] >= 1240 and len(battle[0]["volleys"]) == 2, (size, battle)
    assert b"Carrier" not in unfinished.path().read_bytes() and b"volleys" not in unfinished.path().read_bytes()
    window.settings["delay"] = wanted["delay"]
    window._set("scores", "2.x")
    more = window.random_window
    window.close()
    settle(0.3)
    assert not more.workers.running, "the random battles go on after the end"
    found = next_start()
    assert found["shown"] == wanted, found
    place = found["used"].pop("window")
    assert found["used"] == wanted | {"scores": "2.x"}, found
    assert place[2:] == [*size, 0] and found["size"] == size, (place, found["size"], size)
    assert {*found["used"], "window"} == set(found["defaults"]), "a preference is not tested"
    assert found["battle"] == battle, "the battle in progress was not found again"


def win(window):
    """The rest of a battle at once; the player knows where to fire, and wins."""
    game = window.game
    targets = [index for ship in game.seas[COMPUTER].fleet for index in sorted(ship)]
    others = [index for index in range(CELLS) if index not in targets]
    if not game.assisted:
        answer_dialog("You won!", Gtk.ResponseType.OK, f"5-won-{game.engine_name}")
        answer_dialog("Scores and statistics", Gtk.ResponseType.CLOSE, f"6-scores-{game.engine_name}")
    before = len(window.scores.scores())
    wait(lambda: window.stage != "firing")
    while window.stage != "over":
        sea = game.seas[COMPUTER]
        left = [index for index in targets + others if index not in sea.shots]
        if game.turns[PLAYER] < 3:
            left = left[:6] + left[-30:]
        for index in left[: game.shots(PLAYER)]:
            window._press_enemy(index)
        key(window, "f")
        wait(lambda: window.stage != "firing")
    assert game.winner == PLAYER
    settle(0.8)
    assert not unfinished.path().exists(), "a battle that ended would start again"
    battle = window.scores.battles()[-1]
    assert (battle.player, battle.result, battle.engine) == ("Ann <&>", WON, game.engine_name)
    if game.assisted:
        assert battle.points is None and len(window.scores.scores()) == before
        assert window.headline.get_text() == "You won, with help"
        assert window.detail.get_text() == "No score, since the likely cells were shown. Stored for Ann <&>."
        return
    assert len(window.scores.scores()) == before + 1
    assert window.headline.get_text().startswith(f"You won! {game.points()} points (")
    assert window.detail.get_text().startswith("Stored for Ann <&>. Rating: "), window.detail.get_text()
    assert (game.points(), game.engine_name) in [row[::3] for row in window.scores.scores()]


def check_help(window):
    """The likely cells are shown after a question, and only cost the score."""
    window._set("engine", "2.2")
    window.new_game()
    window._random_placement()
    key(window, "f")
    enemy, button = window.views[COMPUTER], window.buttons["help"]
    wait(lambda: window.stage == "aiming")
    answer_dialog("Show where the enemy ships may be?", Gtk.ResponseType.CANCEL, "10-help")
    button.clicked()
    assert not window.game.assisted and not window.helping
    answer_dialog("Show where the enemy ships may be?", Gtk.ResponseType.OK, "10-help")
    button.clicked()
    assert window.game.assisted and button.get_label() == "Hide likely cells"
    wait(lambda: enemy.chances is not None)
    assert len(enemy.chances) == CELLS and not window.game.seas[COMPUTER].shots
    picture(window, "10-help-shown")
    button.clicked()
    assert enemy.chances is None and button.get_label() == "Show likely cells"
    button.clicked()  # no question any more
    wait(lambda: enemy.chances is not None)
    win(window)
    assert enemy.chances is None


def check_giving_up(window):
    """A battle that has begun counts as lost; before the first volley, it does not."""
    before = len(window.scores.battles())
    for volleys in (0, 1):
        window.new_game()
        window._random_placement()
        key(window, "f")
        wait(lambda: window.stage == "aiming")
        if volleys:
            for index in range(24):
                window._press_enemy(index)
            key(window, "f")
            wait(lambda: window.stage == "aiming")
            answer_dialog("Give up this battle?", Gtk.ResponseType.CANCEL, "11-give-up")
            window._ask_new_game()
            assert window.stage == "aiming" and unfinished.path().exists()
            answer_dialog("Give up this battle?", Gtk.ResponseType.OK, "11-give-up")
        window._ask_new_game()
        assert window.stage == "placing" and not unfinished.path().exists()
        assert len(window.scores.battles()) == before + volleys
    assert window.scores.battles()[-1].result == LEFT


def check_exchange(window):
    """The file of one player, read by another one: scores and statistics are those of both."""
    path = Path(HOME.name) / "battles.bsm"
    dialog = window.show_scores()
    dialog.pages.set_visible_child_name("share")
    dialog.export(path)
    assert dialog.outcome.get_text() == "Exported\n5 battles in battles.bsm."
    picture(dialog, "12-exported")
    shown = [[tuple(row) for row in rows] for rows in (dialog.list, dialog.players)]
    dialog.response(Gtk.ResponseType.CLOSE)
    mine, window.scores = window.scores, Database(Path(HOME.name) / "other.s3db")
    dialog = window.show_scores()
    dialog.export(path.with_name("nothing.bsm"))
    assert dialog.outcome.get_text().startswith("Nothing to export yet") and not path.with_name("nothing.bsm").exists()
    dialog.merge(path)
    assert dialog.outcome.get_text() == "Imported\n5 battles added, 0 already here."
    assert [[tuple(row) for row in rows] for rows in (dialog.list, dialog.players)] == shown
    dialog.merge(path)
    assert dialog.outcome.get_text() == "Imported\n0 battles added, 5 already here."
    path.write_bytes(path.read_bytes()[:-1])
    dialog.merge(path)
    assert "modified after its export" in dialog.outcome.get_text()
    dialog.response(Gtk.ResponseType.CLOSE)
    window.scores = mine


def main():
    window = module.Window(seed=4)
    window.show_all()
    settle(0.5)
    own, enemy = window.views[PLAYER], window.views[COMPUTER]
    window._set("shots", False)
    check_themes(window)
    wait(lambda: all(future.done() for future in window.prepared))
    failures = [future.exception() for future in window.prepared]
    assert not any(failures), f"the first battle was not prepared: {failures}"

    # Placing, with the mouse then with the keyboard
    window._set("delay", 1)
    assert not window.buttons["main"].get_sensitive()
    pointer(own, 5 * 20 + 5)
    assert window.placed[0] and window.current == 1
    pointer(own, 6 * 20 + 6)  # on the carrier: takes it back
    assert window.placed[0] is None and window.current == 0
    pointer(own, 5 * 20 + 5)
    pointer(own, 8 * 20 + 5)
    pointer(own, 8 * 20 + 5, 3)  # right click turns the battleship
    assert window.turns == 1 and window.placed[1]
    pointer(own, 9 * 20 + 7)
    assert window.current == 2, "a destroyer was accepted against the battleship"
    key(window, "KP_9")
    key(window, "Right")
    key(window, "r")
    picture(window, "1-placing")
    for _ in range(6):
        key(window, "Right")
    key(window, "Return")
    assert window.placed[2] and window.stage == "placing", "Enter did not place the ship"
    window._random_placement()
    assert all(window.placed) and window.buttons["main"].get_sensitive()

    # The name of the player, asked once
    window._set("analysis", True)
    answer_dialog("Who is playing?", Gtk.ResponseType.CANCEL, "1-name")
    key(window, "f")
    assert window.stage == "placing", "the question was cancelled"
    answer_dialog("Who is playing?", Gtk.ResponseType.OK, "1-name", fill=" Ann <&> ")
    key(window, "f")
    assert module.load_settings()["player"] == "Ann <&>"
    assert window.names[PLAYER].get_text() == "Your sea (Ann <&>)"

    # A first turn with the display of each shot
    assert window.stage == "aiming"
    game = window.game
    for index in random.Random(1).sample(range(CELLS), 24):
        pointer(enemy, index)
    assert len(window.aims) == 24
    key(window, "space")  # on the last shot: takes it back, then places it again
    assert len(window.aims) == 23
    key(window, "KP_5")
    assert len(window.aims) == 24
    extra = next(index for index in range(CELLS) if index not in window.aims)
    pointer(enemy, extra)
    assert extra not in window.aims, "a 25th shot was accepted"
    assert window.headline.get_text() == "Ready to fire: 24 shots placed"
    pointer(enemy, window.aims[0])
    assert window.headline.get_text() == "Place your shots: 1 of 24 left"
    pointer(enemy, extra)
    picture(window, "2-ready")
    key(window, "f")
    settle(1)
    picture(window, "3-firing")
    wait(lambda: window.stage == "aiming")
    assert game.turns == {PLAYER: 1, COMPUTER: 1}
    wait(lambda: window.chances is not None)
    window.suspicion = "near the edges", 0.774
    for shown in (True, False):
        window._set("analysis", shown)
        assert window.detail.get_text().endswith(" (77\u00a0%).") is shown, window.detail.get_text()
    window._set("analysis", True)
    check_steady_seas(window)
    picture(window, "4-thinking")

    window._set("delay", 0)
    win(window)
    picture(window, "7-over")
    check_sunk_ships(window)
    check_scores(window, {"2.2": 1})

    # The same against the engine of 1997: the score tells it
    window._set("engine", "1.22")
    window.new_game()
    window._random_placement()
    key(window, "f")
    assert window.game.engine_name == "1.22"
    win(window)
    check_scores(window, {"2.2": 1, "1.22": 1})
    check_help(window)
    check_giving_up(window)
    before = len(window.scores.scores())

    # A second game, that the computer starts and wins with the engine of 1997
    dialog = window.show_preferences()
    dialog.engines["1.22"].set_active(True)
    assert not dialog.widgets["analysis"].get_sensitive()
    dialog.widgets["first"].set_active_id(COMPUTER)
    picture(dialog, "8-preferences")
    dialog.response(Gtk.ResponseType.CLOSE)
    assert module.load_settings()["engine"] == "1.22", "the choice was not stored"
    key(window, "f")
    assert window.stage == "placing"
    window._random_placement()
    key(window, "f")
    game = window.game
    assert game.engine_name == "1.22"
    while game.winner is None:
        wait(lambda: window.stage != "firing")
        if window.stage == "over":
            break
        sea = game.seas[COMPUTER]
        water = [i for i in range(CELLS) if i not in sea.shots and sea.ship_on(i) is None]
        for index in water[: game.shots(PLAYER)]:
            window._press_enemy(index)
        key(window, "f")
    wait(lambda: window.stage == "over")
    assert game.winner == COMPUTER and len(window.scores.scores()) == before
    assert window.scores.battles()[-1].result == LOST and not unfinished.path().exists()
    assert window.headline.get_text() == "You lost…" and "No score" in window.detail.get_text()
    picture(window, "8-lost")
    check_players(window)
    check_exchange(window)

    # The menu
    button = next(b for b in window.get_titlebar().get_children() if b.get_name() == "Menu")
    button.clicked()
    settle()
    assert window.menu.get_mapped(), "the menu does not open"
    window.menu.popdown()
    items = {item.get_label(): item for item in window.menu.get_children() if item.get_label()}
    assert list(items) == ["Preferences", "Help", "Game history", "Engine history", "About"]
    update.check = lambda: update.Outcome("No update available", "Nothing newer.")
    for name, expected in (
        ("Preferences", "Who starts the next game"),
        ("Help", "Two ships never touch"),
        ("Game history", f"Version {VERSION}"),
        ("Engine history", "Engine 1.22"),
        ("About", f"Version {VERSION} ({YEARS})"),
        ("About", "Nothing newer."),
    ):
        items[name].activate()
        dialog = next(w for w in Gtk.Window.list_toplevels() if w.get_title() == name)
        wait(lambda: expected in shown_text(dialog))
        picture(dialog, f"9-{name}")
        dialog.response(Gtk.ResponseType.CLOSE)
        assert not any(w.get_title() == name for w in Gtk.Window.list_toplevels())
    check_random_battles(window)
    check_reset(window)
    check_next_start(window)
    print(f"Window: five battles played, {len(FLEET)} ships placed by mouse and keyboard, results stored")


main()
