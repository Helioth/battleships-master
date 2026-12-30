"""“Random battles”: runs more of them in the background, and shows what they change as they come."""

from __future__ import annotations  # for Python 3.9

import math
import sqlite3
import time

import cairo
import gi
import numpy as np

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from .appearance import is_dark  # noqa: E402
from .random_battles import (  # noqa: E402
    FULL, HIGHEST, IMPOSSIBLE, LOWEST, SHAPE, Workers, figures, powers, probability, shares,
)  # fmt: skip

# On a light window and on a dark one: the battles won by the player, those already recorded, the new ones
COLOURS = {
    False: ((0.24, 0.49, 0.65), (0.07, 0.17, 0.38), (0.93, 0.49, 0.13)),
    True: ((0.50, 0.75, 0.91), (0.23, 0.39, 0.77), (0.98, 0.62, 0.25)),
}
SAVE = 10  # seconds between two writings in the database
FRAME = 1 / 30
BAR = 10  # points of each bar
STARTS = np.arange(0, SHAPE[1], BAR)
EDGE = 12  # margin of the texts
LEFT, RIGHT = 76, 12  # those of all the charts: a score is at the same place in each of them
ROWS = 5  # of the collection of scores
FALL = 1.1  # seconds that a dot takes to fall
SPARK = 2.5  # seconds during which a new score shines
DIGIT, RAISED = (25, 38), (16, 25)  # tiles of the counters, and of their powers of ten
DOTS = 100  # falling in a second, at most
FEW = 1000  # battles: under this number, a margin of error means nothing
LEAST = 10  # battles that the pile can hold, at least


def colours(widget):
    return COLOURS[is_dark(widget)]


def by_bars(numbers):
    return np.add.reduceat(numbers, STARTS)


def clock(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes // 60}:{minutes % 60:02}:{seconds:02}"


def round_number(least):
    """The first one of 1, 2, 5, 10, 20, 50… that is not under this number."""
    power = 10.0 ** math.floor(math.log10(least))
    return next(size * power for size in (1, 2, 5, 10) if size * power >= least)


def rounded(context, x, y, width, height, radius):
    context.new_sub_path()
    for corner, (cx, cy) in enumerate(((1, 0), (1, 1), (0, 1), (0, 0))):
        context.arc(
            x + (width - radius if cx else radius), y + (height - radius if cy else radius),
            radius, (corner - 1) * math.pi / 2, corner * math.pi / 2,
        )  # fmt: skip
    context.close_path()


class RandomWindow(Gtk.Window):
    """``changed()`` is called each time that battles were added to the database."""

    def __init__(self, database, changed, icon=None):
        super().__init__(title="Random battles", icon=icon)
        self.set_default_size(900, 790)
        # The window of the scores keeps the clicks for itself: not those of another group
        self.windows = Gtk.WindowGroup()
        self.windows.add_window(self)
        self.database, self.changed = database, changed
        self.rng = np.random.default_rng()
        self.drawn = self.changes = 0.0
        self.question = None  # the confirmation of the reset, while it is asked
        self._begin()
        self._build()
        self.refresh()
        self.timer = GLib.timeout_add(250, self._tick)
        self.add_tick_callback(self._animate)
        self.connect("destroy", self._closed)
        self._pause()  # that is: go
        self.show_all()

    def _begin(self):
        """A new run, without any battle yet, on top of those of the database."""
        self.before = np.array(self.database.random_scores(), np.int64)
        self.added, self.unsaved = np.zeros(SHAPE, np.int64), np.zeros(SHAPE, np.int64)
        self.spent, self.last, self.saved = 0.0, time.monotonic(), time.monotonic()
        self.workers = Workers(gently=True)
        self.speed = 0.0  # battles per second, lately
        # The battles come by large packets: the drawings show each of them little by little, until the next one.
        # Battles of this run won in each bar, then all its battles: shown now, when the last packet came, in the end
        self.shown = self.origin = self.goal = np.zeros(len(STARTS) + 1)
        self.arrival, self.every = self.last, 0.25  # when the last packet came, seconds between two of them
        self.dots, self.waiting, self.dot = [], 0.0, 1  # (bar, place in it, start); battles still to show; those of a dot
        self.sparks = {}  # new score: when it was found
        self.top, self.zoom = 1.25, None  # scales of the pile and of the changes
        self.old = by_bars(self.before[0]).astype(float)
        self.failure = ""

    def _build(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, border_width=12)
        self.add(box)
        text = (
            "No engine here: both sides place their ships and fire at random, and the player starts. "
            "Each bar stands for 10 points."
        )
        box.pack_start(Gtk.Label(label=text), False, False, 0)
        self.areas = {}
        self.titles = {}
        for name, height, draw in (
            ("counters", 72, self._draw_counters),
            ("pile", 150, self._draw_pile),
            ("collection", 34, self._draw_collection),
            ("probability", 105, self._draw_probability),
            ("change", 105, self._draw_change),
        ):
            if name != "counters":
                self.titles[name] = Gtk.Label(xalign=0, margin_start=EDGE, margin_top=4)
                box.pack_start(self.titles[name], False, False, 0)
            area = self.areas[name] = Gtk.DrawingArea()
            area.set_size_request(-1, height)
            area.connect("draw", draw)
            box.pack_start(area, name == "pile", name == "pile", 0)
        for name in ("pile", "probability", "change"):
            self.areas[name].set_has_tooltip(True)
            self.areas[name].connect("query-tooltip", self._tell)
        bottom = Gtk.Box(spacing=8, margin_top=6)
        self.values = Gtk.Label(xalign=0, margin_start=EDGE)
        reset = Gtk.Button(label="Reset statistics", valign=Gtk.Align.CENTER)
        reset.connect("clicked", lambda *_: self._ask_reset())
        self.pause = Gtk.Button(valign=Gtk.Align.CENTER)
        self.pause.set_size_request(90, -1)
        self.pause.connect("clicked", lambda *_: self._pause())
        close = Gtk.Button(label="Close", valign=Gtk.Align.CENTER)
        close.connect("clicked", lambda *_: self.destroy())
        bottom.pack_start(self.values, True, True, 0)
        bottom.pack_start(reset, False, False, 0)
        bottom.pack_start(self.pause, False, False, 0)
        bottom.pack_start(close, False, False, 0)
        box.pack_start(bottom, False, False, 0)

    # ------------------------------------------------------------------ battles

    def _pause(self):
        """Stops, or goes on."""
        if self.workers.running:
            self.workers.stop()
            self._collect()
            self._save()
        elif not self._full():
            self.last = time.monotonic()
            self.workers.start()
        # What remains to be shown is shown at once
        self.origin, self.arrival, self.every = self.shown, time.monotonic(), 0.3
        self.dots = [dot for dot in self.dots if dot[2] < self.arrival]
        self.pause.set_label("Pause" if self.workers.running else "Continue")
        self.pause.set_sensitive(self.workers.running or not self._full())
        self.refresh()

    def _full(self):
        return int(self.before.sum()) + int(self.added.sum()) >= FULL

    def _collect(self):
        new, now = self.workers.take(), time.monotonic()
        self.spent += now - self.last
        self.last = now
        battles = int(new.sum())
        if not battles:
            return
        spent = max(now - self.arrival, 1e-3)
        # A little longer than the last time, so that the drawings never stop
        self.origin, self.arrival, self.every = self.shown, now, 1.2 * min(max(spent, 0.25), 5)
        # The speed is an average of the last two seconds or so
        self.speed += (1 - math.exp(-spent / 2)) * (battles / spent - self.speed)
        for score in np.flatnonzero((self.before[0] + self.added[0] == 0) & (new[0] > 0)) + LOWEST:
            self.sparks[int(score)] = now
        self.added += new
        self.unsaved += new
        self.goal = np.append(by_bars(self.added[0]), self.added.sum()).astype(float)
        self._rain(new[0])

    def _change(self):
        """What the battles shown change in the probability of each bar."""
        old, new = self.old, self.shown[:-1]
        return (old + new) / max(1, old.sum() + new.sum()) - old / max(1, old.sum())

    def _rain(self, won):
        """The new battles won fall on the pile: a dot stands for more of them when they come faster."""
        self.dot = 10 ** max(0, math.ceil(math.log10(max(self.speed, 1) / DOTS)))
        self.waiting = min(self.waiting + int(won.sum()) / self.dot, DOTS * self.every)
        self.dots = [dot for dot in self.dots if self.arrival - dot[2] < FALL]
        number, bars = int(self.waiting), by_bars(won)
        if number and bars.sum():
            self.waiting -= number
            for bar in self.rng.choice(len(bars), number, p=bars / bars.sum()).tolist():
                place, delay = self.rng.random(2).tolist()
                self.dots.append((bar, place, self.arrival + self.every * delay))

    def _save(self):
        self.saved = time.monotonic()
        if not self.unsaved.any():
            return
        try:
            self.database.add_random(*self.unsaved.tolist(), LOWEST)
        except sqlite3.Error as error:
            self.failure = f"Not saved: {error}"  # they are kept for the next time
        else:
            self.failure = ""
            self.unsaved[:] = 0
            self.changed()

    def _tick(self):
        """Goes on when the window is hidden, unlike the drawings."""
        if self.workers.running:
            self._collect()
            if self.last - self.saved >= SAVE:
                self._save()
            if self._full():
                self._pause()
            self.refresh()
        return GLib.SOURCE_CONTINUE

    def _ask_reset(self):
        """The battles go on behind the question, and so does the game: nothing waits for the answer."""
        battles = int(self.before.sum()) + int(self.added.sum())
        self.question = Gtk.MessageDialog(
            transient_for=self, modal=True, destroy_with_parent=True, message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE, text="Reset the statistics of the random battles?",
            secondary_text=f"All of them will be erased, {powers(battles)} so far, even those that came with the game. "
            "The count starts again from 0. This cannot be undone.\n\n"
            "Your own battles and your high scores are kept.",
        )  # fmt: skip
        self.question.add_button("Cancel", Gtk.ResponseType.CANCEL)
        yes = self.question.add_button("Reset", Gtk.ResponseType.OK)
        yes.get_style_context().add_class("destructive-action")
        self.question.set_default_response(Gtk.ResponseType.CANCEL)
        self.question.connect("response", self._answered)
        self.question.show()

    def _answered(self, question, answer):
        question.destroy()
        self.question = None
        if answer == Gtk.ResponseType.OK:
            self.reset()

    def reset(self):
        """Erases every battle, then goes on from nothing if battles were being played."""
        running = self.workers.running
        self.workers.stop()
        try:
            self.database.reset_random()
        except sqlite3.Error as error:
            self.failure = f"Not reset: {error}"
        else:
            self._begin()
            self.changed()
        if running:
            self._pause()  # that is: go on
        else:
            self.pause.set_sensitive(not self._full())
            self.refresh()
        for area in self.areas.values():
            area.queue_draw()

    def _closed(self, *_):
        GLib.source_remove(self.timer)
        self.workers.stop()
        self._collect()
        self._save()

    # ------------------------------------------------------------------ texts

    def refresh(self):
        dark, bright = (
            "#" + "".join(f"{round(255 * part):02x}" for part in colour) for colour in colours(self)[1:]
        )
        old, new = (f'<span foreground="{colour}">■</span>' for colour in (dark, bright))
        total = self.before + self.added
        found, added = figures(total), int(self.added.sum())
        possible = SHAPE[1] - len(IMPOSSIBLE)
        first = not self.before[0].any()  # nothing to compare this run with
        times = self.zoom / self._probabilities()[2] if self.zoom else 1
        small = "" if times < 10 else ": too little to be seen here, magnified below"
        texts = {
            "pile": f"<b>Number of battles won with each score</b>   {old} already recorded   {new} added by this run",
            "collection": f"<b>Scores already seen</b>   {found.seen if found else 0:,} of {possible:,} possible",
            "probability": "<b>Probability of each score</b>   "
            + (f"{new} from this run alone" if first else f"{old} before this run   {new} what this run changes{small}"),
            "change": "<b>Change of the probability of each score</b>   "
            + (
                "everything is new: no battle won was recorded before this run"
                if first
                else f"{new} above 0: more likely than before this run, below: less likely"
            ),
        }
        if self.workers.running and added:
            texts["pile"] += f'   <span foreground="{bright}">●</span> {powers(self.dot)} battle{"s" * (self.dot > 1)}'
        if self.sparks:
            names = [f"{score:,}" for score in list(self.sparks)[-5:]]
            texts["collection"] += f"   {new} new: {', '.join(names)}{'…' if len(self.sparks) > 5 else ''}"
        if times >= 2 and not first:
            texts["change"] += f"   <b>magnified {powers(float(f'{times:.2g}'), 2)} times</b>"
        for name, text in texts.items():
            self.titles[name].set_markup(f"<small>{text}</small>".replace(">-", ">\u2212").replace(" -", " \u2212"))
        lines = []
        if found:
            sure = max(1, int(math.log10(found.battles) / 2) - 2)  # decimals: they come with the battles
            lines.append(f"The player wins {found.won:.{sure}%}, with {found.average:.{sure - 1}f} points on average")
        else:
            lines.append("No battle won yet")
        if found and found.battles >= FEW:
            errors = [max(share.error for share in shares(counts)) for counts in (self.before, total)]
            less = 1 if first else errors[0] / errors[1]
            lines.append(
                f"Margin of error of the chart of the scores: ± {powers(100 * errors[1], 2)}%"
                + (f", {less:,.2f} times less than before" if less >= 1.01 else "")
            )
        else:
            lines.append("Margin of error of the chart of the scores: not known with so few battles")
        if self._full():
            lines.append(f"{powers(FULL, zeros=False)} battles: the table is full")
        else:
            lines.append(self.failure or f"{powers(self.speed)} battles per second, for {clock(self.spent)}")
        self.values.set_text("\n".join(lines).replace("%", "\u00a0%"))

    def _tell(self, widget, x, _y, _keyboard, tooltip):
        """The figures of the bar under the mouse."""
        bar = int((x - LEFT) / self._scale(widget) // BAR)
        if not 0 <= bar < len(STARTS):
            return False
        low, all_ = LOWEST + bar * BAR, self.old + self.goal[:-1]
        before, now = self.old[bar] / max(1, self.old.sum()), all_[bar] / max(1, all_.sum())
        text = (
            f"{low} to {min(low + BAR - 1, HIGHEST)} points\n"
            f"Battles won: {powers(all_[bar])}, {powers(self.goal[bar])} of them by this run\n"
            f"Probability before this run: {probability(before, 7)}\nProbability now: {probability(now, 7)}\n"
            f"Change: {'+' if now > before else ''}{powers(100 * (now - before), 2)}%"
        )
        tooltip.set_text(text.replace("%", "\u00a0%").replace("-", "\u2212"))
        return True

    # ------------------------------------------------------------------ drawings

    @staticmethod
    def _scale(widget):
        """Pixels for one point of score."""
        return (widget.get_allocated_width() - LEFT - RIGHT) / SHAPE[1]

    def _probabilities(self):
        """Those of each bar before this run, what it changes, and the pixels that stand for 100 % on their chart."""
        old, change = self.old / max(1, self.old.sum()), self._change()
        highest = max(old.max(), (old + change).max()) or 1
        return old, change, (self.areas["probability"].get_allocated_height() - 26) / highest / 1.04

    def _full_pile(self):
        """The battles of the highest bar before this run or, without any, those that this run has now."""
        return max(LEAST, self.old.max() or self.shown[:-1].max())

    def _animate(self, _widget, _clock):
        now = time.monotonic()
        spent = now - self.drawn
        if spent < FRAME:
            return GLib.SOURCE_CONTINUE
        self.drawn = now
        near = 1 - math.exp(-min(spent, 1) * 5)
        moving = self.dots or self.shown is not self.goal
        part = (now - self.arrival) / self.every
        self.shown = self.goal if part >= 1 else self.origin + (self.goal - self.origin) * part
        self.dots = [dot for dot in self.dots if now - dot[2] < FALL]
        # The pile grows; when it is about to leave the chart, the scale changes
        if self.old.any():
            height = (self.old + self.shown[:-1]).max() / self._full_pile()
            wanted = max(1.25, 1.25 ** math.ceil(math.log(height, 1.25) + 0.7))
            moving = moving or abs(wanted - self.top) > 1e-3
            self.top = max(height, self.top + (wanted - self.top) * near)
        largest = np.abs(self._change()).max()
        if largest:
            wanted = 0.42 * self.areas["change"].get_allocated_height() / largest
            moving = moving or abs(wanted / (self.zoom or 1) - 1) > 1e-3
            self.zoom = wanted if self.zoom is None else self.zoom * (wanted / self.zoom) ** near
        if self.sparks and now - max(self.sparks.values()) < SPARK + 0.2:
            self.areas["collection"].queue_draw()
        if moving:
            for name in ("counters", "pile"):
                self.areas[name].queue_draw()
            if now - self.changes > 0.1:
                self.changes = now
                self.areas["probability"].queue_draw()
                self.areas["change"].queue_draw()
        return GLib.SOURCE_CONTINUE

    @staticmethod
    def _bars(widget, context, heights, base, lowest=None):
        """Bars side by side, from ``base`` up; ``lowest``: where each of them starts instead."""
        step = RandomWindow._scale(widget) * BAR
        lowest = np.zeros(len(heights)) if lowest is None else lowest
        for number in np.flatnonzero(heights).tolist():
            context.rectangle(LEFT + number * step, base - lowest[number], step + 0.3, -heights[number])
        context.fill()

    def _numbers(self, widget, context, zero, pixels, bottom, text):
        """The vertical axis: round numbers, with a thin line for each. ``pixels``: the height of a unit."""
        ink = widget.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        step = round_number(max(18, (bottom - 6) / 5) / pixels)  # 18 pixels at least, and 45 at most when it is low
        context.set_source_rgba(ink.red, ink.green, ink.blue, 0.6)
        context.rectangle(LEFT - 1, 6, 1, bottom - 6)
        context.fill()
        for number in range(math.ceil((zero - bottom) / pixels / step), math.floor((zero - 6) / pixels / step) + 1):
            y = zero - number * step * pixels
            context.set_source_rgba(ink.red, ink.green, ink.blue, 0.15)
            context.rectangle(LEFT, round(y), SHAPE[1] * self._scale(widget), 1)
            context.fill()
            layout = widget.create_pango_layout(None)  # unlike show_text, it always finds the raised numbers
            layout.set_markup(f'<span size="8000">{text(number * step)}</span>', -1)
            width, height = layout.get_pixel_size()
            Gtk.render_layout(widget.get_style_context(), context, LEFT - 6 - width, y - height / 2, layout)

    def _axis(self, widget, context, y):
        ink = widget.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        scale = self._scale(widget)
        context.set_source_rgba(ink.red, ink.green, ink.blue, 1)
        context.set_font_size(10)
        for score in range(-300, HIGHEST, 100):
            x = LEFT + (score - LOWEST) * scale
            context.rectangle(x, y, 1, 3)
            context.move_to(x - context.text_extents(str(score)).x_advance / 2, y + 13)
            context.show_text(str(score))
        context.rectangle(LEFT, y, SHAPE[1] * scale, 1)
        context.fill()

    def _draw_counters(self, widget, context):
        """Two rows of tiles; from a million on, as a power of ten."""
        width = widget.get_allocated_width()
        _, dark, bright = colours(widget)
        ink = widget.get_style_context().get_color(Gtk.StateFlags.NORMAL)

        def written(letter, x, y, size, colour):
            context.set_font_size(size)
            context.set_source_rgba(*colour)
            context.move_to(x, y)
            context.show_text(letter)

        def tile(letter, x, y, shape, size, colour):
            context.set_source_rgba(*colour, 1 if letter != " " else 0.25)
            rounded(context, x, y, *shape, 4)
            context.fill()
            context.set_source_rgba(0, 0, 0, 0.18)  # the fold
            context.rectangle(x, y + shape[1] / 2, shape[0], 1)
            context.fill()
            context.set_font_size(size)
            left = (shape[0] - context.text_extents("0").x_advance) / 2
            written(letter.strip(), x + left, y + shape[1] / 2 + 0.36 * size, size, (1, 1, 1, 1))
            return x + shape[0] + 2

        for title, number, middle, colour in (
            ("All the battles", int(self.before.sum()) + int(self.shown[-1]), width * 0.27, dark),
            ("This run", int(self.shown[-1]), width * 0.73, bright),
        ):
            digits = str(number)
            large = len(digits) > 6
            text = f"{digits[0]}.{digits[1:7]}" if large else f"{number:,}".rjust(7)
            power = str(len(digits) - 1) if large else ""
            context.select_font_face("sans-serif")
            context.set_font_size(12)
            written(title, middle - context.text_extents(title).x_advance / 2, 16, 12, tuple(ink))
            context.select_font_face("monospace", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            context.set_font_size(20)
            times = context.text_extents("×10").x_advance + 12 if large else 0
            tiles = sum(letter not in ".," for letter in text)
            x = middle - (tiles * (DIGIT[0] + 2) + 8 + times + len(power) * (RAISED[0] + 2)) / 2
            for letter in text:
                if letter in ".,":
                    written(letter, x - 2, 26 + DIGIT[1] - 5, 20, tuple(ink))
                    x += 8
                else:
                    x = tile(letter, x, 26, DIGIT, 28, colour)
            if large:
                written("×10", x + 5, 26 + DIGIT[1] / 2 + 8, 20, tuple(ink))
                x += times
            for letter in power:
                x = tile(letter, x, 21, RAISED, 17, colour)

    def _draw_pile(self, widget, context):
        base, now = widget.get_allocated_height() - 18, time.monotonic()
        _, dark, bright = colours(widget)
        unit = (base - 8) / self._full_pile() / self.top
        old, new = self.old * unit, self.shown[:-1] * unit
        self._numbers(widget, context, base, unit, base, lambda number: powers(number, zeros=False))
        context.set_source_rgb(*dark)
        self._bars(widget, context, old, base)
        context.set_source_rgb(*bright)
        self._bars(widget, context, new, base, old)
        step = self._scale(widget) * BAR
        for bar, place, start in self.dots:
            age = (now - start) / FALL
            if 0 <= age < 1:
                floor = base - old[bar] - new[bar] - 2
                context.set_source_rgba(*bright, min(1, 6 * (1 - age)))
                context.arc(LEFT + (bar + place) * step, floor * age**2, 2.6, 0, 7)
                context.fill()
        self._axis(widget, context, base)

    def _draw_collection(self, widget, context):
        """A small square for each possible score: seen or not. The new ones shine."""
        _, dark, bright = colours(widget)
        ink = widget.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        step, now = self._scale(widget) * ROWS, time.monotonic()
        tall = 6
        seen = self.before[0] > 0, self.added[0] > 0
        for colour, chosen in (
            ((ink.red, ink.green, ink.blue, 0.13), ~seen[0] & ~seen[1]), ((*dark, 1), seen[0]),
            ((*bright, 1), ~seen[0] & seen[1]),
        ):  # fmt: skip
            context.set_source_rgba(*colour)
            for number in np.flatnonzero(chosen).tolist():
                if number + LOWEST not in IMPOSSIBLE:
                    column, row = divmod(number, ROWS)
                    context.rectangle(LEFT + column * step, 1 + row * tall, max(1, step - 0.6), tall - 0.8)
            context.fill()
        context.set_line_width(2)
        for score, start in self.sparks.items():
            age = (now - start) / SPARK
            if age < 1:
                column, row = divmod(score - LOWEST, ROWS)
                context.set_source_rgba(*bright, 1 - age)
                context.arc(LEFT + (column + 0.5) * step, 1 + (row + 0.5) * tall, 3 + 26 * age, 0, 7)
                context.stroke()

    def _draw_probability(self, widget, context):
        """The probabilities known before this run, and what it changes, at the same scale."""
        base = widget.get_allocated_height() - 18
        _, dark, bright = colours(widget)
        old, change, pixels = self._probabilities()
        self._numbers(widget, context, base, pixels / 100, base, lambda number: f"{number:g}\u00a0%")
        same = np.minimum(old, old + change) * pixels
        context.set_source_rgb(*dark)
        self._bars(widget, context, same, base)
        context.set_source_rgb(*bright)
        self._bars(widget, context, np.abs(change) * pixels, base, same)
        self._axis(widget, context, base)

    def _draw_change(self, widget, context):
        """The change of each probability, magnified until it can be seen."""
        height = widget.get_allocated_height()
        middle = height / 2
        if self.zoom:
            self._numbers(
                widget, context, middle, self.zoom / 100, height - 6,
                lambda number: f"{'+' if number > 0 else ''}{powers(number, zeros=False)}\u00a0%",
            )  # fmt: skip
            context.set_source_rgb(*colours(widget)[2])
            self._bars(widget, context, self._change() * self.zoom, middle)
        ink = widget.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        context.set_source_rgba(ink.red, ink.green, ink.blue, 0.6)
        context.rectangle(LEFT, round(middle), SHAPE[1] * self._scale(widget), 1)
        context.fill()
