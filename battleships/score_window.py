"""“Scores and statistics”: the high scores, the players, and the exchange with other computers."""

from __future__ import annotations  # for Python 3.9

import sqlite3
from pathlib import Path

import gi
import numpy as np

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import exchange  # noqa: E402
from .database import OLD  # noqa: E402
from .engines import OFFERED  # noqa: E402
from .players import RECENT, SETTLED, counted, progress, rating, share, statistics  # noqa: E402
from .random_battles import figures, powers, probability, shares  # noqa: E402
from .random_window import colours  # noqa: E402
from .scores import step_name  # noqa: E402
from .scores import rating as words  # noqa: E402
from .scores import statistics as distribution  # noqa: E402

LISTS = {"all": "All scores", "1.x": "Engines 1.x scores only", "2.x": "Engines 2.x scores only"}
NONE = "–"
MARGIN = 14  # of the chart of the scores
SHARING = """<b>Compare your battles with those of a friend</b>

1.  <b>Export…</b> writes all the battles of this computer in one file.
2.  Send this file to your friend.
3.  Your friend chooses <b>Import…</b> here, in their own game. Do the same with their file."""
SHARING_NOTES = """•  Battles that are already here are not added twice: the same file can be imported again.
•  Every battle is played again when it is imported. The results, the scores, the statistics and \
the ratings are computed again from it, never read from the file.
•  The file is encrypted, and it is refused if it was modified.
•  Two players with the same name count as one. The scores of versions 1.x are not exported: every \
copy of the game has them already."""


def count(number, word):
    return f"{number} {word}{'s' * (number != 1)}"


def percent(value):
    return NONE if value is None else f"{value:.0%}".replace("%", "\u00a0%")


def known(value):
    return NONE if value is None else str(value)


def markup(text, **options):
    label = Gtk.Label(**options)
    label.set_markup(text)
    return label


def day(date):
    return (date or "")[:10]


class ScoresDialog(Gtk.Dialog):
    """``shown``: the scores to list, among LISTS; ``mine``: points of the battle just won, to be shown.

    ``more``: opens the window that plays random battles.
    """

    def __init__(self, parent, database, settings, change, more, shown="all", mine=None):
        super().__init__(title="Scores and statistics", transient_for=parent, modal=True)
        self.set_default_size(800, 730)
        self.add_button("Close", Gtk.ResponseType.CLOSE)
        self.connect("response", self._answered)
        self.database, self.settings, self.change = database, settings, change
        self.more, self.shown = more, shown
        self.pages = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        for name, title, build in (
            ("scores", "High scores", self._scores_page),
            ("players", "Players", self._players_page),
            ("share", "Export and import", self._share_page),
        ):
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            build(page)
            self.pages.add_titled(page, name, title)
        box = self.get_content_area()
        box.set_border_width(12)
        box.set_spacing(12)
        box.pack_start(Gtk.StackSwitcher(stack=self.pages, halign=Gtk.Align.CENTER), False, False, 0)
        box.pack_start(self.pages, True, True, 0)
        self._fill_scores()
        self._fill_players()
        self.show_all()
        if mine is not None:
            self._show_mine(mine)

    def _answered(self, _dialog, response):
        if response in (Gtk.ResponseType.CLOSE, Gtk.ResponseType.DELETE_EVENT):
            self.destroy()

    @staticmethod
    def _list(titles, right, wide):
        """An empty list; ``right``: the columns of numbers."""
        tree = Gtk.TreeView()
        for column, title in enumerate(titles):
            side = 1 if column in right else 0
            tree.append_column(Gtk.TreeViewColumn(title, Gtk.CellRendererText(xalign=side), text=column))
            tree.get_column(column).set_alignment(side)
            tree.get_column(column).set_expand(column == wide)
        scroll = Gtk.ScrolledWindow(shadow_type=Gtk.ShadowType.IN)
        scroll.add(tree)
        return tree, scroll

    # ------------------------------------------------------------------ high scores

    def _scores_page(self, page):
        self.list = Gtk.ListStore(int, int, str, str, str, str)
        self.tree, scroll = self._list(("Rank", "Points", "Name", "Level", "Date", "Engine"), (0, 1), 2)
        self.tree.set_model(self.list)
        choices = Gtk.Box(spacing=16, halign=Gtk.Align.CENTER)
        self.choices = {}
        for key, text in LISTS.items():
            button = Gtk.RadioButton(label=text, group=self.choices.get("all"))
            button.set_active(key == self.shown)
            button.connect("toggled", self._list_changed, key)
            self.choices[key] = button
            choices.pack_start(button, False, False, 0)
        self.summary = Gtk.Label(justify=Gtk.Justification.CENTER)
        self.steps, self.random = [], []
        self.chart = Gtk.DrawingArea(has_tooltip=True)
        self.chart.set_size_request(-1, 180)
        self.chart.connect("draw", self._draw_steps)
        self.chart.connect("query-tooltip", self._tell_step)
        self.random_note = Gtk.Label(xalign=0, wrap=True, max_width_chars=60)
        button = Gtk.Button(label="Run more random battles…", valign=Gtk.Align.CENTER)
        button.connect("clicked", lambda *_: self.more())
        bottom = Gtk.Box(spacing=12)
        bottom.pack_start(self.random_note, True, True, 0)
        bottom.pack_start(button, False, False, 0)
        page.pack_start(choices, False, False, 0)
        page.pack_start(scroll, True, True, 0)
        page.pack_start(self.summary, False, False, 0)
        page.pack_start(self.chart, False, False, 0)
        page.pack_start(bottom, False, False, 0)

    def _list_changed(self, button, key):
        if button.get_active():
            self.shown = key
            self.change("scores", key)
            self._fill_scores()

    def _fill_scores(self):
        rows = self.database.scores(self.shown)
        self.list.clear()
        place = 0
        for number, (points, name, date, engine) in enumerate(rows, 1):
            if number == 1 or points != rows[number - 2][0]:
                place = number
            self.list.append((place, points, name, words(points), day(date), engine))
        games, average, self.steps = distribution([row[0] for row in rows])
        self.summary.set_text(f"{count(games, 'battle')} won, {average} points on average")
        self.fill_random()

    def fill_random(self):
        """The scores of random battles; called again when more of them were played."""
        counts = np.array(self.database.random_scores())
        found, self.random = figures(counts), [share.value for share in shares(counts)]
        text = "Without any engine: both sides play at random and you start. "
        if found:
            text += (
                f"{percent(found.won)} won, {found.average:.0f} points on average.\n"
                f"{powers(found.battles)} battle{'s' * (found.battles != 1)} run. The same for versions 1.x and 2.x."
            )
        else:
            text += "\nNo battle won yet: run some to compare your scores with chance."
        self.random_note.set_markup(f"<small>{text}</small>")
        self.chart.queue_draw()

    def _show_mine(self, points):
        """The last of the lines with these points is the newest."""
        lines = [number for number, row in enumerate(self.list) if row[1] == points]
        if lines:
            path = Gtk.TreePath(lines[-1])
            self.tree.set_cursor(path)
            self.tree.scroll_to_cell(path, None, True, 0.5, 0)

    def _tell_step(self, widget, x, _y, _keyboard, tooltip):
        """The figures of the bars under the mouse."""
        column = int((x - MARGIN) * len(self.steps) // (widget.get_allocated_width() - 2 * MARGIN))
        if not 0 <= column < len(self.steps):
            return False
        low, number = self.steps[column]
        games = sum(number for _, number in self.steps)
        part = f" ({number / games:.1%})" if games else ""
        chance = probability(self.random[column])
        text = f"{step_name(low)} points\n{count(number, 'battle')} won{part}\nAt random: {chance}"
        tooltip.set_text(text.replace("%", "\u00a0%"))
        return True

    def _draw_steps(self, widget, context):
        """By steps of 50 points, the share of the battles listed and that of the random battles."""
        width, height = widget.get_allocated_width(), widget.get_allocated_height()
        ink = widget.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        games = max(1, sum(number for _, number in self.steps))
        highest = max(*self.random, *(number / games for _, number in self.steps)) or 1
        light, dark, _ = colours(widget)
        margin, top, bottom = MARGIN, 38, height - 32
        slot = (width - 2 * margin) / len(self.steps)

        def centred(text, x, y):
            extents = context.text_extents(text)
            context.move_to(x - extents.x_bearing - extents.width / 2, y)
            context.show_text(text)

        # What the colours are
        context.set_font_size(10)
        x = margin
        for colour, tall, text in (
            (light, 10, "Battles won, with their number"),
            (dark, 3, "Random battles, with the probability of each score below"),
        ):
            context.set_source_rgb(*colour)
            context.rectangle(x, 9 - tall / 2, 16, tall)
            context.fill()
            context.set_source_rgba(ink.red, ink.green, ink.blue, 1)
            context.move_to(x + 21, 13)
            context.show_text(text)
            x += 42 + context.text_extents(text).x_advance
        context.set_font_size(9)
        context.set_source_rgb(*light)
        for column, (_, number) in enumerate(self.steps):
            tall = (bottom - top) * number / games / highest
            context.rectangle(margin + column * slot, bottom - tall, slot + 0.3, tall)
        context.fill()
        for column, ((low, number), chance) in enumerate(zip(self.steps, self.random)):
            left = margin + column * slot
            bar, line = (bottom - (bottom - top) * share / highest for share in (number / games, chance))
            context.set_source_rgba(ink.red, ink.green, ink.blue, 1)
            if number:
                # Above the bar, and above the line too if it is just there
                centred(str(number), left + slot / 2, (line if bar - 14 < line < bar + 2 else bar) - 4)
            if low % 100 == 0:
                context.rectangle(left, bottom, 1, 4)
                context.fill()
                centred(str(low), left, bottom + 13)
            if chance >= 0.0005:
                centred(f"{chance:.1%}".replace("%", "\u00a0%"), left + slot / 2, height - 4)
                context.set_source_rgb(*dark)
                context.rectangle(left, line - 1.5, slot, 3)
                context.fill()
        context.set_source_rgba(ink.red, ink.green, ink.blue, 0.4)
        context.rectangle(margin, bottom, width - 2 * margin, 1)
        context.fill()

    # ------------------------------------------------------------------ players

    def _players_page(self, page):
        titles = ("Player", "Rating", "Battles", "Won", "Lost", "Won %", "Best score", "Average score")
        self.players = Gtk.ListStore(*[str] * len(titles))
        self.player_tree, scroll = self._list(titles, range(1, len(titles)), 0)
        self.player_tree.set_model(self.players)
        self.player_tree.get_selection().connect("changed", lambda *_: self._fill_player())
        scroll.set_size_request(-1, 150)
        page.pack_start(scroll, True, True, 0)
        self.player = Gtk.Label(xalign=0)
        self.figures = Gtk.Grid(row_spacing=4, column_spacing=16)
        self.curve = []
        self.curve_title = markup("", xalign=0)
        self.curve_area = Gtk.DrawingArea()
        self.curve_area.set_size_request(-1, 110)
        self.curve_area.connect("draw", self._draw_curve)
        self.note = Gtk.Label(xalign=0, wrap=True, max_width_chars=90)
        for widget in (self.player, self.figures, self.curve_title, self.curve_area, self.note):
            page.pack_start(widget, False, False, 0)

    def _fill_players(self):
        """All that is shown is computed again from the battles, after an import too."""
        self.battles = {}
        for battle in self.database.battles():
            self.battles.setdefault(battle.player, []).append(battle)
        current = self.settings["player"]
        if current:
            self.battles.setdefault(current, [])
        levels = {name: rating(battles) for name, battles in self.battles.items()}
        order = sorted(levels, key=lambda name: (-(levels[name].value if levels[name] else -1), name))
        self.players.clear()
        for name in order:
            result, level = statistics(self.battles[name]), levels[name]
            self.players.append(
                (
                    name,
                    f"{level.value}{'' if level.settled else ' ?'}" if level else NONE,
                    str(result.battles), str(result.won), str(result.lost), percent(share(result)),
                    known(result.best), known(result.average),
                )
            )  # fmt: skip
        if order:
            row = order.index(current) if current in order else 0
            self.player_tree.get_selection().select_path(Gtk.TreePath(row))
        self._fill_player()

    def _fill_player(self):
        model, row = self.player_tree.get_selection().get_selected()
        name = model[row][0] if row else None
        battles = self.battles.get(name, [])
        for child in self.figures.get_children():
            child.destroy()
        level, result = rating(battles), statistics(battles)
        self.curve = progress(battles)
        for widget in (self.curve_title, self.curve_area):
            widget.set_visible(len(self.curve) > 1)
            widget.set_no_show_all(len(self.curve) < 2)
        if name is None:
            self.player.set_text("")
            self.note.set_text("Nobody has finished a battle yet.")
            return
        title = GLib.markup_escape_text(name)
        text = f"rating {level.value} ± {level.error}" if level else "no rating yet"
        self.player.set_markup(f"<big><b>{title}</b></big>   {text}")
        self._fill_figures(battles, result)
        self.curve_title.set_markup(f"<small>Rating after each of the last {len(self.curve)} battles</small>")
        self.curve_area.queue_draw()
        self.note.set_markup(f"<small>{self._notes(name, level, result)}</small>")

    def _fill_figures(self, battles, result):
        own = [battle for battle in battles if not battle.assisted]
        lost = f"{result.lost}" + (f" ({result.left} left unfinished)" if result.left else "")
        figures = [
            ("Battles", str(result.battles)), ("Won", f"{result.won} ({percent(share(result))})"),
            ("Lost", lost),
            ("Won in a row", f"{result.streak} now, {result.best_streak} at best"),
            ("Best score", known(result.best)), ("Average score", known(result.average)),
            ("Average turns to win", NONE if result.volleys is None else f"{result.volleys:.1f}"),
            ("Shots that hit", percent(result.accuracy)),
        ]  # fmt: skip
        for engine in sorted({battle.engine for battle in own}, reverse=True):
            part = statistics([battle for battle in own if battle.engine == engine])
            figures.append((f"Against engine {engine}", f"{part.won} won of {part.battles} ({percent(share(part))})"))
        if result.assisted:
            figures.append(("With help, not counted", count(result.assisted, "battle")))
        rows = (len(figures) + 1) // 2
        for number, (text, value) in enumerate(figures):
            column, row = divmod(number, rows)
            title = Gtk.Label(label=text, xalign=0, margin_start=24 if column else 0)
            title.get_style_context().add_class("dim-label")
            self.figures.attach(title, 2 * column, row, 1, 1)
            self.figures.attach(Gtk.Label(label=value, xalign=0, hexpand=True), 2 * column + 1, row, 1, 1)
        self.figures.show_all()

    def _notes(self, name, level, result):
        levels = ", ".join(f"engine {engine} is worth {choice.rating}" for engine, choice in OFFERED.items())
        notes = [
            f"The rating compares you with the engines ({levels}). It is computed from your last "
            f"{RECENT} battles, and takes into account who started."
        ]
        if level and not level.settled:
            notes.append(f"It is marked “?” until {SETTLED} battles: before that, it is highly inaccurate.")
        old = self.database.old_scores(name)
        if old:
            notes.append(
                f"With versions {OLD}: {count(len(old), 'score')}, {max(old)} at best, "
                f"{round(sum(old) / len(old))} on average. The battles lost were not stored then."
            )
        return "\n".join(notes)

    def _draw_curve(self, widget, context):
        """The rating, with the level of each engine as a dotted line."""
        if len(self.curve) < 2:
            return
        width, height = widget.get_allocated_width(), widget.get_allocated_height()
        ink = widget.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        levels = [choice.rating for choice in OFFERED.values()]
        low, high = min(*self.curve, *levels) - 30, max(*self.curve, *levels) + 30
        left, right = 40, width - 90

        def place(number, value):
            return (
                left + (right - left) * number / (len(self.curve) - 1),
                4 + (height - 8) * (high - value) / (high - low),
            )

        context.set_font_size(10)
        context.set_line_width(1)
        for name, choice in OFFERED.items():
            _, y = place(0, choice.rating)
            context.set_source_rgba(ink.red, ink.green, ink.blue, 0.5)
            context.set_dash([3, 4])
            context.move_to(left, y)
            context.line_to(right, y)
            context.stroke()
            context.set_source_rgba(ink.red, ink.green, ink.blue, 1)
            context.move_to(right + 8, y + 4)
            context.show_text(f"engine {name}")
            context.move_to(4, y + 4)
            context.show_text(str(choice.rating))
        context.set_dash([])
        context.set_source_rgb(*colours(widget)[0])
        context.set_line_width(2.5)
        context.new_path()  # the texts have left a current point
        for number, value in enumerate(self.curve):
            context.line_to(*place(number, value))
        context.stroke()
        context.arc(*place(len(self.curve) - 1, self.curve[-1]), 4, 0, 7)
        context.fill()

    # ------------------------------------------------------------------ export and import

    def _share_page(self, page):
        page.set_spacing(16)
        page.set_border_width(8)
        page.pack_start(markup(SHARING, xalign=0, wrap=True, max_width_chars=80), False, False, 0)
        buttons = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        for text, action in (("Export…", self._ask_export), ("Import…", self._ask_import)):
            button = Gtk.Button(label=text)
            button.set_size_request(160, 40)
            button.connect("clicked", lambda _button, act=action: act())
            buttons.pack_start(button, False, False, 0)
        page.pack_start(buttons, False, False, 0)
        self.outcome = Gtk.Label(wrap=True, max_width_chars=80, justify=Gtk.Justification.CENTER)
        page.pack_start(self.outcome, False, False, 0)
        page.pack_end(markup(f"<small>{SHARING_NOTES}</small>", xalign=0, wrap=True, max_width_chars=90), False, False, 0)

    def _ask_file(self, title, button, action):
        dialog = Gtk.FileChooserDialog(title=title, transient_for=self, action=action)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, button, Gtk.ResponseType.OK)
        kind = Gtk.FileFilter()
        kind.set_name("BattleShips Master battles")
        kind.add_pattern(f"*{exchange.SUFFIX}")
        dialog.add_filter(kind)
        if action == Gtk.FileChooserAction.SAVE:
            dialog.set_current_name(f"battleships-battles{exchange.SUFFIX}")
            dialog.set_do_overwrite_confirmation(True)
        answer, name = dialog.run(), dialog.get_filename()
        dialog.destroy()
        return Path(name) if answer == Gtk.ResponseType.OK and name else None

    def _ask_export(self):
        path = self._ask_file("Export the battles", "Export", Gtk.FileChooserAction.SAVE)
        if path:
            self.export(path)

    def _ask_import(self):
        path = self._ask_file("Import battles", "Import", Gtk.FileChooserAction.OPEN)
        if path:
            self.merge(path)

    def _tell(self, title, text):
        self.outcome.set_markup(f"<b>{title}</b>\n{GLib.markup_escape_text(text)}")

    def export(self, path):
        try:
            data, number = exchange.export(self.database)
            if not number:
                self._tell("Nothing to export yet", "Finish a battle first.")
                return
            path.write_bytes(data)
        except (OSError, ValueError, sqlite3.Error) as error:
            self._tell("The battles were not exported", str(error))
        else:
            self._tell("Exported", f"{count(number, 'battle')} in {path.name}.")

    def merge(self, path):
        try:
            added, known_already, refused = exchange.merge(self.database, path.read_bytes())
        except (OSError, ValueError, sqlite3.Error) as error:
            self._tell("Nothing was imported", str(error))
            return
        text = f"{count(added, 'battle')} added, {known_already} already here."
        if refused:
            text += (
                f" {count(refused, 'battle')} refused: played again, they do not follow the rules, "
                "or they come from a later version of the game."
            )
        self._tell("Imported", text)
        self._fill_scores()
        self._fill_players()
