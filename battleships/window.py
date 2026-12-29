"""The window of the game."""

import json
import os
import random
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from . import TITLE  # noqa: E402
from .appearance import THEMES, Appearance  # noqa: E402
from . import exchange, unfinished  # noqa: E402
from .database import LISTS, Database  # noqa: E402
from .engine import Engine  # noqa: E402
from .engines import DEFAULT, ENGINES, OFFERED  # noqa: E402
from .game import COMPUTER, PLAYER, Game  # noqa: E402
from .information import HISTORIES, ICON, AboutDialog, show_help, show_history  # noqa: E402
from .players import rating as player_rating  # noqa: E402
from .preferences import Preferences  # noqa: E402
from .rules import FLEET, SHOTS_PER_SHIP, SIZE, around, cell, position, random_fleet, ship_at  # noqa: E402
from .random_window import RandomWindow  # noqa: E402
from .score_window import ScoresDialog, count  # noqa: E402
from .scores import BEST, rank, rating, total  # noqa: E402
from .sea_view import FleetView, Legend, SeaView  # noqa: E402
from .sound import Sound  # noqa: E402

DEFAULTS = {
    "player": "",
    "theme": "system",
    "shots": True,
    "engine": DEFAULT,
    "analysis": False,
    "first": PLAYER,
    "delay": 1,
    "show_ships": True,
    "scores": "all",  # those that the list of the high scores shows
    "window": [],  # left, top, width, height, and 1 if it fills the screen
}
STYLE = b"""
.sea-card { border: 2px solid alpha(currentColor, 0.12); border-radius: 10px; padding: 10px; }
.sea-card.active { border-color: @theme_selected_bg_color; }
"""
SEAS = {PLAYER: "Your sea", COMPUTER: "Enemy sea"}
HIDDEN = Gdk.WindowState.ICONIFIED | Gdk.WindowState.WITHDRAWN
CHOICES = {"theme": THEMES, "engine": OFFERED, "first": (PLAYER, COMPUTER), "scores": LISTS}

def ship_names(numbers):
    """“Carrier”, “2 Destroyers and Corvette”…"""
    kinds = [FLEET[number] for number in numbers]
    names = [
        f"{kinds.count(kind)} {kind}s" if kinds.count(kind) > 1 else kind
        for kind in dict.fromkeys(kinds)
    ]
    return " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))


def config_path():
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "battleships-master" / "settings.json"


def load_settings():
    settings = dict(DEFAULTS)
    try:
        stored = json.loads(config_path().read_text())
        settings.update({k: v for k, v in stored.items() if type(v) is type(DEFAULTS.get(k))})
    except (OSError, ValueError, AttributeError):
        pass
    settings["delay"] = min(9, max(0, settings["delay"]))
    for key, choices in CHOICES.items():
        if settings[key] not in choices:
            settings[key] = DEFAULTS[key]
    return settings


class Window(Gtk.ApplicationWindow):
    def __init__(self, application=None, scores=None, seed=None):
        super().__init__(application=application, title=TITLE)
        try:
            self.set_icon_from_file(str(ICON))
        except GLib.Error:  # a system that cannot read SVG pictures
            pass
        self.settings = load_settings()
        self.scores = scores or Database()
        self.settings["player"] = self.settings["player"] or self.scores.last_player()
        self.moving = 0
        self._restore_place()
        self.appearance = Appearance(self.settings["theme"])
        self.sound = Sound()
        self.rng = random.Random(seed)
        self.thinker = ThreadPoolExecutor(1)
        # Before the first battle: the encryption that saves it, and the tables of the engine
        self.prepared = [
            self.thinker.submit(exchange.encrypted, []),
            self.thinker.submit(ENGINES[DEFAULT].make, 0),
        ]
        self.timer = 0
        self.score_list = self.random_window = None
        self.stage = "placing"  # then "aiming", "firing" and "over"
        style = Gtk.CssProvider()
        style.load_from_data(STYLE)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self._build()
        self.connect("key-press-event", self._key)
        self.connect("configure-event", self._moved)
        self.connect("window-state-event", self._moved)
        self.connect("delete-event", lambda *_: not self._may_close())
        self.connect("destroy", self._closed)
        self.new_game()
        self._resume()

    # ------------------------------------------------------------------ building

    def _build(self):
        bar = Gtk.HeaderBar(show_close_button=True, title=TITLE)
        self.set_titlebar(bar)
        for text, action in (
            ("New game", self._ask_new_game),
            ("Scores and statistics", self.show_scores),
        ):
            button = Gtk.Button(label=text, focus_on_click=False)
            button.connect("clicked", lambda _button, act=action: act())
            bar.pack_start(button)
        title = Gtk.Box(spacing=6)
        title.pack_start(
            Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON), False, False, 0
        )
        title.pack_start(Gtk.Label(label="Menu"), False, False, 0)
        self.menu = self._menu()
        button = Gtk.MenuButton(name="Menu", focus_on_click=False)
        button.add(title)
        button.set_popup(self.menu)
        bar.pack_end(button)

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, border_width=12)
        self.add(page)

        # What to do now, and the buttons to do it
        banner = Gtk.Box(spacing=8)
        page.pack_start(banner, False, False, 0)
        self.headline = Gtk.Label(xalign=0)
        self.detail = Gtk.Label(
            xalign=0, yalign=0, wrap=True, lines=2, ellipsize=Pango.EllipsizeMode.END, has_tooltip=True
        )
        self.detail.connect("query-tooltip", self._whole_detail)
        # Always the room of two lines: a longer text must not make the seas smaller.
        room = Gtk.Overlay()
        room.add(Gtk.Label(label=" \n "))
        room.add_overlay(self.detail)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        texts.pack_start(self.headline, False, False, 0)
        texts.pack_start(room, False, False, 0)
        banner.pack_start(texts, True, True, 4)
        self.buttons = {}
        for name, text, action in (
            ("turn", "Turn the ship (R)", lambda: self._turn_ship(1)),
            ("random", "Place at random", self._random_placement),
            ("restart", "Take all back", self._clear_placement),
            ("help", "Show likely cells", self._help_me),
            ("clear", "Take the shots back", self._clear_aims),
            ("main", "", self._main_action),
        ):
            button = Gtk.Button(label=text, focus_on_click=False, valign=Gtk.Align.CENTER)
            button.connect("clicked", lambda _button, act=action: act())
            button.set_no_show_all(True)
            self.buttons[name] = button
            banner.pack_start(button, False, False, 0)
        self.buttons["main"].get_style_context().add_class("suggested-action")
        self.buttons["main"].set_size_request(180, 44)

        # The two seas; the one where something happens has a coloured frame
        seas = Gtk.Box(spacing=12, homogeneous=True)
        page.pack_start(seas, True, True, 0)
        self.views, self.fleets, self.cards, self.powers, self.names = {}, {}, {}, {}, {}
        same_height = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.VERTICAL)
        for side, title in SEAS.items():
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            card.get_style_context().add_class("sea-card")
            heading = Gtk.Box(spacing=12)
            name = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
            self.names[side] = name
            power = Gtk.Label()
            heading.pack_start(name, True, True, 0)
            heading.pack_end(power, False, False, 0)
            if side == PLAYER:
                view = SeaView(title, self._point_own, self._press_own, self._turn_ship)
                fleet = FleetView(self._take_back)
            else:
                view = SeaView(title, lambda _index: None, self._press_enemy)
                fleet = FleetView()
            self.views[side], self.fleets[side] = view, fleet
            self.cards[side], self.powers[side] = card, power
            same_height.add_widget(fleet)
            card.pack_start(heading, False, False, 0)
            card.pack_start(view, True, True, 0)
            card.pack_start(fleet, False, False, 0)
            seas.pack_start(card, True, True, 0)

        self.legend = Legend()
        self.legend.set_margin_top(6)
        page.pack_start(self.legend, False, False, 0)

    def _menu(self):
        menu = Gtk.Menu(halign=Gtk.Align.END)
        for text, action in (
            ("Preferences", self.show_preferences),
            (None, None),
            ("Help", lambda: show_help(self)),
            *((title, lambda t=title: show_history(self, t)) for title in HISTORIES),
            (None, None),
            ("About", lambda: AboutDialog(self, self._restart)),
        ):
            item = Gtk.MenuItem(label=text) if text else Gtk.SeparatorMenuItem()
            if text:
                item.connect("activate", lambda _item, act=action: act())
            menu.append(item)
        menu.show_all()
        return menu

    def show_preferences(self):
        return Preferences(self, self.settings, self._set)

    def _set(self, key, value):
        self.settings[key] = value
        if key == "theme":
            self.appearance.apply(value)
        self._store_settings()
        self.refresh()

    def _store_settings(self):
        try:
            config_path().parent.mkdir(parents=True, exist_ok=True)
            config_path().write_text(json.dumps(self.settings, indent=2) + "\n")
        except OSError as error:
            self._message("The settings could not be saved", str(error), Gtk.MessageType.WARNING)

    # ------------------------------------------------------------------ place on the screen

    def _restore_place(self):
        """As the window was left, unless that part of the desktop is no longer there."""
        self.place = self.settings["window"]
        if len(self.place) != 5 or not all(type(value) is int for value in self.place):
            self.place = [0, 0, 0, 0, 0]
        left, top, width, height, filled = self.place
        display = Gdk.Display.get_default()
        if width < 300 or height < 300:
            area = (display.get_primary_monitor() or display.get_monitor(0)).get_workarea()
            self.set_default_size(min(1140, area.width), min(740, area.height - 60))
            return
        self.set_default_size(width, height)
        for number in range(display.get_n_monitors()):
            area = display.get_monitor(number).get_workarea()
            seen = min(left + width, area.x + area.width) - max(left, area.x)
            if seen > 200 and area.y - 80 <= top < area.y + area.height - 100:
                self.move(left, top)
                break
        if filled:
            self.maximize()

    def _moved(self, _window, _event):
        """Waits until the window is still: on its way, its place means nothing."""
        if self.moving:
            GLib.source_remove(self.moving)
        self.moving = GLib.timeout_add(250, self._remember_place)
        return False

    def _remember_place(self):
        """The place of a window that fills the screen is the one it had before."""
        self.moving = 0
        surface = self.get_window()
        if self.is_maximized() or not surface or surface.get_state() & HIDDEN:
            self.place[4] = int(self.is_maximized())
        else:
            # With its shadow, as “move” expects it from a window that is not shown yet
            self.place = [*surface.get_origin()[1:], *self.get_size(), 0]
        return GLib.SOURCE_REMOVE

    # ------------------------------------------------------------------ a new game

    def new_game(self):
        self._stop_timer()
        self.game = None
        self.analysis = None  # work in progress of the computer, then its result
        self.chances = None
        self.suspicion = None  # the habit that the computer suspects, and its probability
        self.stage = "placing"
        self.placed = [None] * len(FLEET)
        self.current = 0
        self.turns = 0
        self.aims = []
        self.flash = None
        self.hidden = set()  # shots fired but not displayed yet
        self.fresh_sunk = set()  # ships sunk by the volley being displayed
        self.helping = False  # shows where the enemy ships may be
        self.advice = None  # their probabilities
        self.last = {PLAYER: set(), COMPUTER: set()}  # last shots received by each sea
        self.news = ""
        self.views[PLAYER].grab_focus()  # not a button, that Enter would press
        self.refresh()

    def _ask_new_game(self):
        """A battle that has begun may be given up, but it then counts as lost."""
        if self.stage in ("aiming", "firing"):
            if self.game.turns[PLAYER]:
                if not self._ask(
                    "Give up this battle?", "It will count as lost in your statistics.", "Keep playing", "Give up"
                ):
                    return
                self._store()
            unfinished.forget()
        self.new_game()

    def _may_close(self):
        """The battle in progress goes on at the next start, with the window at the same place."""
        if self.moving:
            GLib.source_remove(self.moving)
        self._remember_place()
        if self.stage not in ("aiming", "firing") or self._save_battle():
            return True
        return self._ask(
            "Leave this battle?", "It could not be saved: it will be lost.", "Keep playing", "Leave"
        )

    def _ask(self, text, detail, no, yes):
        dialog = Gtk.MessageDialog(
            transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE, text=text, secondary_text=detail,
        )  # fmt: skip
        dialog.add_buttons(no, Gtk.ResponseType.CANCEL, yes, Gtk.ResponseType.OK)
        answer = dialog.run()
        dialog.destroy()
        return answer == Gtk.ResponseType.OK

    # ------------------------------------------------------------------ the battle in progress

    def _save_battle(self):
        return unfinished.save(self.game, self.aims, self.helping)

    def _resume(self):
        """Continues the battle that was in progress when the game was closed."""
        found = unfinished.load()
        if not found:
            return
        self.game, self.aims, self.helping = found
        self.placed = list(self.game.seas[PLAYER].fleet)
        self.current = None
        # The last two volleys, from the last one: each was received by the enemy of its side
        side = self.game.winner or self.game.enemy(self.game.turn)
        for volley in self.game.volleys[:-3:-1]:
            self.last[self.game.enemy(side)] = set(volley)
            side = self.game.enemy(side)
        self.news = "The battle goes on where you left it."
        if self.game.winner:  # closed while its last shots were being shown
            GLib.idle_add(self._end)
        else:
            self._think()
            self._next_turn()

    def _store(self):
        """Adds the battle to the statistics. Returns whether it worked."""
        try:
            self.scores.add(self.settings["player"], self.game)
        except (OSError, sqlite3.Error) as error:
            self._message("The battle could not be stored", str(error), Gtk.MessageType.ERROR)
            return False
        return True

    # ------------------------------------------------------------------ placing the fleet

    def _candidate(self):
        """Cells of the ship being placed under the pointer, and whether it may stay there."""
        index = self.views[PLAYER].cursor
        if self.stage != "placing" or self.current is None or index is None:
            return None, False
        kind = FLEET[self.current]
        x, y = position(index)
        cells = ship_at(kind, x, y, self.turns)
        if cells is None:
            # Beside the edge, the ship is pushed back inside the sea.
            for distance in (1, 2):
                for dx in range(-distance, distance + 1):
                    for dy in range(-distance, distance + 1):
                        cells = cells or ship_at(kind, x + dx, y + dy, self.turns)
        forbidden = set().union(*(around(ship) for ship in self.placed if ship))
        return cells, forbidden.isdisjoint(cells)

    def _point_own(self, _index):
        if self.stage == "placing":
            self.refresh()

    def _press_own(self, index):
        if self.stage != "placing":
            return
        for number, ship in enumerate(self.placed):
            if ship and index in ship:
                self._take_back(number)
                return
        cells, allowed = self._candidate()
        if cells is None:
            return
        if not allowed:
            self.news = "Two ships cannot touch each other, not even by a corner."
        else:
            self.placed[self.current] = cells
            self.news = ""
            self.current = next((n for n, ship in enumerate(self.placed) if ship is None), None)
        self.refresh()

    def _take_back(self, number):
        if self.stage == "placing":
            self.placed[number] = None
            self.current = number
            self.news = ""
            self.refresh()

    def _turn_ship(self, quarter):
        if self.stage == "placing":
            self.turns = (self.turns + quarter) % 4
            self.refresh()

    def _random_placement(self):
        self.placed = list(random_fleet(self.rng))
        self.current, self.news = None, ""
        self.refresh()

    def _clear_placement(self):
        self.placed = [None] * len(FLEET)
        self.current, self.news = 0, ""
        self.refresh()

    # ------------------------------------------------------------------ the battle

    def _main_action(self):
        if self.stage == "placing" and all(self.placed):
            if not self.settings["player"] and not self._ask_player():
                return
            self.game = Game(
                self.placed,
                self.settings["first"],
                self.rng.getrandbits(64),
                self.settings["engine"],
            )
            self._think()
            self.news = "The battle begins!"
            self._next_turn()
        elif self.stage == "aiming" and len(self.aims) == self.game.shots(PLAYER):
            aims, self.aims = self.aims, []
            self._volley(PLAYER, aims)
        elif self.stage == "over":
            self.new_game()

    def _think(self):
        """The computer thinks during the turn of the player: its sea does not change meanwhile."""
        game = self.game
        self.chances = self.suspicion = None
        self.analysis = self.thinker.submit(game.analyse)
        self.analysis.add_done_callback(
            lambda future: GLib.idle_add(self._thought, game, future, priority=GLib.PRIORITY_DEFAULT)
        )

    def _thought(self, game, future):
        if game is self.game and future is self.analysis and not future.exception():
            self.chances = future.result().chances
            self.suspicion = future.result().suspicion
            self.refresh()

    def _next_turn(self):
        self._save_battle()
        if self.game.turn == PLAYER:
            self.stage = "aiming"
            self._advise()
            self.views[COMPUTER].grab_focus()
            self.refresh()
            return
        self.stage = "firing"
        self.refresh()
        game, analysis = self.game, self.analysis
        shots = game.shots(COMPUTER)

        def choose():
            return game.engine.choose(analysis.result(), shots)

        def ready(future):
            if game is not self.game:
                return
            if future.exception():
                self.new_game()
                self._message(
                    "The computer could not play", str(future.exception()), Gtk.MessageType.ERROR
                )
                return
            self._volley(COMPUTER, future.result())

        self.thinker.submit(choose).add_done_callback(
            lambda future: GLib.idle_add(ready, future, priority=GLib.PRIORITY_DEFAULT)
        )

    def _help_me(self):
        """Shows or hides where the enemy ships may be. The first time, the score is given up."""
        if self.stage != "aiming":
            return
        if not self.game.assisted:
            if not self._ask(
                "Show where the enemy ships may be?",
                "The redder a cell is, the more likely it holds a ship.\n\n"
                "This battle will bring no score and will not count in your rating.",
                "Keep my score",
                "Show",
            ):
                return
            self.game.assisted = True
        self.helping = not self.helping
        self._save_battle()
        self._advise()
        self.refresh()

    def _advise(self):
        """The engine looks at the enemy sea, with what the player knows and nothing else."""
        self.advice = None
        if not self.helping:
            return
        game, knowledge = self.game, self.game.seas[COMPUTER].knowledge()

        def ready(future):
            if game is self.game and self.stage == "aiming" and self.helping and not future.exception():
                self.advice = future.result().chances
                self.refresh()

        self.thinker.submit(lambda: Engine().analyse(knowledge)).add_done_callback(
            lambda future: GLib.idle_add(ready, future, priority=GLib.PRIORITY_DEFAULT)
        )

    def _press_enemy(self, index):
        if self.stage != "aiming" or index in self.game.seas[COMPUTER].shots:
            return
        if index in self.aims:
            self.aims.remove(index)
        elif len(self.aims) < self.game.shots(PLAYER):
            self.aims.append(index)
        self.refresh()

    def _clear_aims(self):
        self.aims = []
        self.refresh()

    def _volley(self, side, cells):
        """Fires, then shows the shots one after the other."""
        self.stage = "firing"
        self.advice = None
        results, sunk = self.game.fire(side, cells)
        self._save_battle()
        self.hidden = {index for index, _ in results}
        self.fresh_sunk = set(sunk)
        self.last[self.game.enemy(side)] = set(self.hidden)
        self.news = ""
        waiting = list(results)
        hits = sum(hit for _, hit in results)

        def finish():
            self.timer = 0
            self.flash, self.hidden, self.fresh_sunk = None, set(), set()
            who = "You" if side == PLAYER else "The computer"
            self.news = f"{who} hit {hits} time{'s' * (hits != 1)} out of {len(results)}."
            if sunk:
                self.news += f" {ship_names(sunk)} sunk!"
            if self.game.winner:
                self._end()
            else:
                if side == COMPUTER:
                    self._think()
                self._next_turn()
            return GLib.SOURCE_REMOVE

        def step():
            if self.flash is not None:
                index, hit = self.flash
                self.hidden.discard(index)
                self.flash = None
            if not waiting:
                self.refresh()
                self.timer = GLib.timeout_add(500, finish)
                return GLib.SOURCE_REMOVE
            self.flash = waiting.pop(0)
            if self.settings["shots"]:
                self.sound.play(self.flash[1])
            self.refresh()
            self.timer = GLib.timeout_add(100 * max(1, self.settings["delay"]), step)
            return GLib.SOURCE_REMOVE

        if self.settings["delay"]:
            step()
        else:
            if self.settings["shots"]:
                self.sound.play(hits > 0)
            finish()

    def _end(self):
        self.stage = "over"
        name = self.settings["player"] or "n/a"
        before = player_rating(self.scores.battles(name))
        if self._store():
            unfinished.forget()
            after = player_rating(self.scores.battles(name))
            self.news = f"Stored for {name}."
            if after and not self.game.assisted:
                change = f" ({after.value - before.value:+d})" if before else ""
                self.news += f" Rating: {after.value}{change}" + ("." if after.settled else ", still uncertain.")
        self.refresh()
        if self.game.winner == PLAYER and not self.game.assisted:
            self._show_score()

    # ------------------------------------------------------------------ display

    def _marks(self, side):
        sea = self.game.seas[side]
        marks = {}
        for index in sea.shots - self.hidden:
            number = sea.ship_on(index)
            if number is None:
                marks[index] = "miss"
            else:
                shown = sea.is_sunk(number) and not self._still_secret(side, number)
                marks[index] = "sunk" if shown else "hit"
        return marks

    def _still_secret(self, side, number):
        """A ship sunk by the volley in progress is announced once all the shots are shown."""
        return self.hidden and number in self.fresh_sunk and side != self._firing_side()

    def _firing_side(self):
        return self.game.enemy(self.game.turn) if not self.game.winner else self.game.winner

    def refresh(self):
        own, enemy = self.views[PLAYER], self.views[COMPUTER]
        own.active, enemy.active = self.stage == "placing", self.stage == "aiming"
        own.chances = enemy.chances = None
        if self.stage == "placing":
            own.ships = [(ship, "good", 1) for ship in self.placed if ship]
            cells, allowed = self._candidate()
            on_ship = any(ship and own.cursor in ship for ship in self.placed)
            if cells and not on_ship:
                own.ships.append((cells, "good" if allowed else "bad", 0.6))
            own.marks, enemy.ships, enemy.marks = {}, [], {}
            states = ["placed" if ship else "waiting" for ship in self.placed]
            if self.current is not None:
                states[self.current] = "current"
            self.fleets[PLAYER].update(states)
            self.fleets[COMPUTER].update(["afloat"] * len(FLEET))
        else:
            for side, view in self.views.items():
                self._refresh_sea(side, view)
            if self.settings["analysis"] and self.stage != "over":
                own.chances = self.chances
            if self.stage == "aiming":
                enemy.chances = self.advice
        for side, view in self.views.items():
            view.recent = self.last[side]
            view.queue_draw()
        self._refresh_cards()
        self._refresh_texts()

    @staticmethod
    def _whole_detail(label, _x, _y, _keyboard, tooltip):
        """In a small window, the text that does not fit in its two lines."""
        tooltip.set_text(label.get_text())
        return label.get_layout().is_ellipsized()

    def _refresh_cards(self):
        """Shows where something happens, and the strength of each side."""
        for side, who in ((PLAYER, self.settings["player"]), (COMPUTER, "computer")):
            who = f" ({GLib.markup_escape_text(who)})" if who else ""
            self.names[side].set_markup(f"<big><b>{SEAS[side]}{who}</b></big>")
        if self.stage == "firing":
            busy = self.game.enemy(self._firing_side() if self.hidden or self.flash else self.game.turn)
        else:
            busy = {"placing": PLAYER, "aiming": COMPUTER}.get(self.stage)
        for side, card in self.cards.items():
            style = card.get_style_context()
            style.add_class("active") if side == busy else style.remove_class("active")
            power = ""
            if self.game:
                afloat = self.fleets[side].states.count("afloat")
                ships = f"{afloat} ship{'s' * (afloat != 1)} afloat"
                power = f"{ships}  •  {SHOTS_PER_SHIP * afloat} shots per turn"
                if not afloat:
                    power = "all ships sunk"
            self.powers[side].set_text(power)
        self.cards[COMPUTER].set_opacity(0.45 if self.stage == "placing" else 1)
        lost = self.stage == "over" and self.game.winner == COMPUTER
        chances = any(view.chances is not None for view in self.views.values())
        self.legend.show_for(self.stage, chances, lost)

    def _refresh_sea(self, side, view):
        sea = self.game.seas[side]
        view.marks = self._marks(side)
        view.ships, states, hits = [], [], []
        for number, ship in enumerate(sea.fleet):
            sunk = sea.is_sunk(number) and not self._still_secret(side, number)
            states.append("sunk" if sunk else "afloat")
            hits.append(len((ship & sea.shots) - self.hidden))
            if sunk:
                view.ships.append((ship, "sunk", 1))
            elif side == PLAYER and (self.settings["show_ships"] or self.stage == "over"):
                view.ships.append((ship, "ship", 1))
            elif side == COMPUTER and self.stage == "over":
                view.ships.append((ship, "ship", 1))
        # What is known of the enemy ships is on the sea: their hits are not told apart here.
        self.fleets[side].update(states, hits if side == PLAYER else None)
        if side == COMPUTER:
            view.marks.update({index: "aim" for index in self.aims})
        if self.flash is not None and side != self._firing_side():
            view.marks[self.flash[0]] = "flash"

    def _refresh_texts(self):
        news = self.news
        visible = {"main"}
        main, ready = "Start the battle (F)", True
        if self.stage == "placing":
            visible |= {"turn", "random", "restart"}
            if self.current is None:
                head = "Your fleet is ready"
                news = news or "Click on a ship to move it, or start the battle."
            else:
                head = f"Place your {FLEET[self.current]}"
                news = news or "Click on your sea. R, right click or wheel to turn the ship."
            ready = self.current is None
            self.buttons["turn"].set_sensitive(self.current is not None)
            self.buttons["restart"].set_sensitive(any(self.placed))
        elif self.stage == "aiming":
            visible |= {"clear", "help"}
            shots = self.game.shots(PLAYER)
            left = shots - len(self.aims)
            head = f"Place your shots: {left} of {shots} left" if left else f"Ready to fire: {shots} shots placed"
            news = news or "Click on the enemy sea. All the shots are fired together."
            if self.settings["analysis"] and self.suspicion:
                habit, chance = self.suspicion
                news += f" It suspects that your ships are {habit} ({100 * chance:.0f}\u00a0%)."
            main, ready = "Fire! (F)", not left
            self.buttons["clear"].set_sensitive(bool(self.aims))
            self.buttons["help"].set_label("Hide likely cells" if self.helping else "Show likely cells")
        elif self.stage == "firing":
            side = self._firing_side() if self.hidden or self.flash else self.game.turn
            head = "You are firing…" if side == PLAYER else "The computer is firing…"
            main, ready = "Please wait", False
        else:
            if self.game.winner == COMPUTER:
                head = "You lost…"
                news = "No score: only a battle that you win brings points. " + news
            elif self.game.assisted:
                head = "You won, with help"
                news = "No score, since the likely cells were shown. " + news
            else:
                points = self.game.points()
                head = f"You won! {points} points ({rating(points).lower()})"
            main = "New game (F)"
        self.headline.set_markup(f"<span size='x-large' weight='bold'>{head}</span>")
        self.detail.set_text(news or " ")
        self.buttons["main"].set_label(main)
        self.buttons["main"].set_sensitive(ready)
        for name, button in self.buttons.items():
            button.set_visible(name in visible)

    # ------------------------------------------------------------------ keyboard

    MOVES = {
        "Up": (0, -1), "Down": (0, 1), "Left": (-1, 0), "Right": (1, 0),
        "KP_Up": (0, -1), "KP_Down": (0, 1), "KP_Left": (-1, 0), "KP_Right": (1, 0),
        "KP_Home": (-1, -1), "KP_Page_Up": (1, -1), "KP_End": (-1, 1), "KP_Page_Down": (1, 1),
        "KP_7": (-1, -1), "KP_8": (0, -1), "KP_9": (1, -1), "KP_4": (-1, 0), "KP_6": (1, 0),
        "KP_1": (-1, 1), "KP_2": (0, 1), "KP_3": (1, 1),
    }  # fmt: skip

    def _key(self, _window, event):
        if event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK):
            return False
        name = Gdk.keyval_name(event.keyval) or ""
        view = self.views[PLAYER if self.stage == "placing" else COMPUTER]
        if name in ("r", "R"):
            self._turn_ship(1)
        elif name in ("f", "F"):
            self._main_action()
        elif name in self.MOVES and view.active:
            dx, dy = self.MOVES[name]
            x, y = position(view.cursor) if view.cursor is not None else (9 - dx, 9 - dy)
            view.cursor = cell(min(SIZE - 1, max(0, x + dx)), min(SIZE - 1, max(0, y + dy)))
            self.refresh()
        elif name in ("Return", "KP_Enter", "space", "KP_5", "KP_Begin") and view.active:
            if isinstance(self.get_focus(), Gtk.Button) and name in ("Return", "KP_Enter", "space"):
                return False  # the button chosen with the Tab key
            if view.cursor is not None:
                view.on_press(view.cursor)
        else:
            return False
        return True

    # ------------------------------------------------------------------ dialogs

    def _message(self, text, detail, kind=Gtk.MessageType.INFO):
        dialog = Gtk.MessageDialog(
            transient_for=self, modal=True, message_type=kind, buttons=Gtk.ButtonsType.CLOSE,
            text=text, secondary_text=detail,
        )  # fmt: skip
        dialog.run()
        dialog.destroy()

    def _ask_player(self):
        """Before the first battle: results are stored under this name. False if the question is cancelled."""
        dialog = Gtk.Dialog(title="Who is playing?", transient_for=self, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Play", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        entry = Gtk.Entry(activates_default=True, max_length=exchange.NAME_LENGTH, placeholder_text="Your name")
        dialog.set_response_sensitive(Gtk.ResponseType.OK, False)
        entry.connect(
            "changed",
            lambda *_: dialog.set_response_sensitive(Gtk.ResponseType.OK, bool(entry.get_text().strip())),
        )
        text = Gtk.Label(label="For the scores and the statistics. It can be changed in the preferences.")
        box = dialog.get_content_area()
        box.set_border_width(16)
        box.set_spacing(10)
        box.pack_start(text, False, False, 0)
        box.pack_start(entry, False, False, 0)
        dialog.show_all()
        entry.grab_focus()
        answer, name = dialog.run(), entry.get_text().strip()
        dialog.destroy()
        if answer != Gtk.ResponseType.OK or not name:
            return False
        self._set("player", name)
        return True

    def _show_score(self):
        """The score of the battle that was just won, among the others."""
        parts = self.game.score()
        points = total(parts)
        rows = self.scores.scores(self._listed())
        dialog = Gtk.Dialog(title="You won!", transient_for=self, modal=True)
        dialog.add_buttons("Close", Gtk.ResponseType.CLOSE, "High scores", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_border_width(16)
        box.set_spacing(10)
        title = Gtk.Label(justify=Gtk.Justification.CENTER)
        title.set_markup(
            f"<span size='xx-large' weight='bold'>{points} points ({rating(points).lower()})</span> out of {BEST}\n"
            f"High-score rank {rank(points, rows)} of {len(rows)}"
        )
        grid = Gtk.Grid(row_spacing=4, column_spacing=24, halign=Gtk.Align.CENTER)
        for row, (text, value) in enumerate(parts):
            grid.attach(Gtk.Label(label=text, xalign=0), 0, row, 1, 1)
            grid.attach(Gtk.Label(label=f"{value:+d}", xalign=1), 1, row, 1, 1)
        for widget in (title, grid):
            box.pack_start(widget, False, False, 0)
        dialog.show_all()
        answer = dialog.run()
        dialog.destroy()
        if answer == Gtk.ResponseType.OK:
            self.show_scores(points)

    def _listed(self):
        """The scores to show after a battle: all of them if the list would leave out the new one."""
        chosen = self.settings["scores"]
        return chosen if chosen[0] == self.game.engine_name[0] else "all"

    def show_scores(self, mine=None):
        """``mine``: points of the battle just won, shown in the list."""
        listed = self.settings["scores"] if mine is None else self._listed()
        self.score_list = ScoresDialog(
            self, self.scores, self.settings, self._set, self.play_random_battles, listed, mine
        )
        self.score_list.connect("destroy", lambda *_: setattr(self, "score_list", None))
        return self.score_list

    def play_random_battles(self):
        """In a window of its own, that goes on when the scores are closed."""
        if self.random_window is None:
            self.random_window = RandomWindow(self.scores, self._random_battles_added, self.get_icon())
            self.random_window.connect("destroy", lambda *_: setattr(self, "random_window", None))
        self.random_window.present()
        return self.random_window

    def _random_battles_added(self):
        if self.score_list:
            self.score_list.fill_random()

    # ------------------------------------------------------------------ end

    def _stop_timer(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def _restart(self):
        """Closes the game; the launcher starts it again."""
        if self._may_close():
            self.get_application().restart = True
            self.destroy()

    def _closed(self, *_):
        self._stop_timer()
        if self.moving:
            GLib.source_remove(self.moving)
        self.settings["window"] = self.place
        self._store_settings()
        if self.random_window:
            self.random_window.destroy()
        self.game = None
        self.thinker.shutdown(wait=False)


class Application(Gtk.Application):
    def __init__(self):
        # Same name as the menu entry, so that the desktop recognises the window
        GLib.set_prgname("io.github.helioth.BattleShipsMaster")
        super().__init__(application_id="io.github.helioth.BattleShipsMaster")
        self.restart = False  # asked after an update

    def do_activate(self):
        window = self.get_active_window()
        if window is None:
            window = Window(self)
            window.show_all()
        window.present()
