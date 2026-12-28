"""Drawing of a sea and of the state of a fleet. No rule of the game is here."""

import math

from cairo import FontSlant, FontWeight

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from .appearance import is_dark  # noqa: E402
from .rules import CELLS, FLEET, SHAPES, SIZE, cell, position  # noqa: E402

LIGHT = {
    "water": "#D5EAF6", "lines": "#A5CBE1", "cursor": "#25404F", "chance": "#E4572E",
    "ship": "#61788A", "good": "#2E9B57", "bad": "#D3483F",
    "sunk": "#7A22B8", "waiting": "#9AA7B0",
    "miss": "#3E7CA6", "hit": "#D9302C", "aim": "#F0A400", "cross": "#FFFFFF",
}  # fmt: skip
DARK = {
    "water": "#12283A", "lines": "#274A63", "cursor": "#EAF4FA", "chance": "#FF6A3C",
    "ship": "#93A9BA", "good": "#3FB56E", "bad": "#E0635B",
    "sunk": "#B24DF0", "waiting": "#5F717E",
    "miss": "#6DB3E0", "hit": "#E2443F", "aim": "#FFB833", "cross": "#FFFFFF",
}  # fmt: skip


def palette(widget):
    return DARK if is_dark(widget) else LIGHT


def paint(context, colour, alpha=1.0):
    rgba = Gdk.RGBA()
    rgba.parse(colour)
    context.set_source_rgba(rgba.red, rgba.green, rgba.blue, alpha)


def hull(context, cells, size, inset, origin=(0.0, 0.0)):
    """Path of a ship: its cells, given as (x, y), joined in one body."""
    present = set(cells)
    left, top = origin
    for x, y in present:
        x0, y0 = left + x * size + inset, top + y * size + inset
        x1 = left + (x + 1) * size - (0 if (x + 1, y) in present else inset)
        y1 = top + (y + 1) * size - (0 if (x, y + 1) in present else inset)
        if (x - 1, y) in present:
            x0 -= inset
        if (x, y - 1) in present:
            y0 -= inset
        context.rectangle(x0, y0, x1 - x0, y1 - y0)


class SeaView(Gtk.DrawingArea):
    """A sea of 20 x 20 cells. The window sets what is shown and receives the cells pointed at."""

    def __init__(self, name, on_point, on_press, on_turn=None):
        super().__init__()
        self.ships = []  # (cells, name of the colour, opacity)
        self.marks = {}  # cell: "miss", "hit", "sunk", "aim" or "flash"
        self.recent = set()  # cells fired at by the last volley
        self.chances = None  # probability of each cell, or None
        self.cursor = None
        self.active = False
        self.on_point, self.on_press, self.on_turn = on_point, on_press, on_turn
        self.set_size_request(330, 330)
        self.set_can_focus(True)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.add_events(
            Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
            | Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.SCROLL_MASK
        )
        self.get_accessible().set_name(name)
        self.connect("draw", self._draw)
        self.connect("motion-notify-event", self._motion)
        self.connect("leave-notify-event", lambda *_: self._point(None))
        self.connect("button-press-event", self._press)
        self.connect("scroll-event", self._scroll)

    def geometry(self):
        """Size of a cell, then left and top edges of the sea."""
        width, height = self.get_allocated_width(), self.get_allocated_height()
        size = max(8, int(min(width / (SIZE + 1.2), height / (SIZE + 1.2))))
        left = (width - size * SIZE + size) // 2
        return size, left, size + max(0, (height - size * (SIZE + 1)) // 2)

    def cell_at(self, x, y):
        size, left, top = self.geometry()
        column, row = int((x - left) // size), int((y - top) // size)
        return cell(column, row) if 0 <= column < SIZE and 0 <= row < SIZE else None

    def _point(self, index):
        if index != self.cursor:
            self.cursor = index
            self.on_point(index)
            self.queue_draw()

    def _motion(self, _widget, event):
        self._point(self.cell_at(event.x, event.y))

    def _press(self, _widget, event):
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return False
        self._point(self.cell_at(event.x, event.y))
        if event.button == 3 and self.on_turn:
            self.on_turn(1)
        elif event.button == 1 and self.cursor is not None:
            self.on_press(self.cursor)
        return True

    def _scroll(self, _widget, event):
        if self.on_turn and event.direction in (Gdk.ScrollDirection.UP, Gdk.ScrollDirection.DOWN):
            self.on_turn(1 if event.direction == Gdk.ScrollDirection.DOWN else -1)
            return True
        return False

    def _draw(self, _widget, context):
        size, left, top = self.geometry()
        side = size * SIZE
        colours = palette(self)
        ink = self.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        pointed = position(self.cursor) if self.active and self.cursor is not None else (None, None)
        for number in range(SIZE):
            for text, x, y, bold in (
                (
                    "ABCDEFGHIJKLMNOPQRST"[number],
                    left + (number + 0.5) * size,
                    top - size * 0.45,
                    number == pointed[0],
                ),
                (
                    str(number + 1),
                    left - size * 0.55,
                    top + (number + 0.5) * size,
                    number == pointed[1],
                ),
            ):
                # The row and the column of the cell pointed at stand out
                context.set_source_rgba(ink.red, ink.green, ink.blue, 1 if bold else 0.7)
                context.select_font_face("sans-serif", FontSlant.NORMAL, FontWeight(int(bold)))
                context.set_font_size(max(8, size * (0.58 if bold else 0.46)))
                box = context.text_extents(text)
                context.move_to(x - box.width / 2 - box.x_bearing, y - box.height / 2 - box.y_bearing)
                context.show_text(text)

        paint(context, colours["water"])
        context.rectangle(left, top, side, side)
        context.fill()
        if self.chances is not None:
            # Compared with the likeliest cell, so that the first turns can be read too: every cell
            # is then below 10 %.
            highest = max(0.25, *self.chances)
            for index in range(CELLS):
                x, y = position(index)
                paint(context, colours["chance"], 0.9 * math.sqrt(self.chances[index] / highest))
                context.rectangle(left + x * size, top + y * size, size, size)
                context.fill()
        paint(context, colours["lines"])
        context.set_line_width(1)
        for number in range(SIZE + 1):
            edge = number * size + 0.5
            context.move_to(left + edge, top)
            context.line_to(left + edge, top + side)
            context.move_to(left, top + edge)
            context.line_to(left + side, top + edge)
        context.stroke()
        context.set_line_width(2)  # one line out of five, to count the cells
        for number in range(5, SIZE, 5):
            context.move_to(left + number * size + 0.5, top)
            context.line_to(left + number * size + 0.5, top + side)
            context.move_to(left, top + number * size + 0.5)
            context.line_to(left + side, top + number * size + 0.5)
        context.stroke()

        for cells, colour, opacity in self.ships:
            paint(context, colours[colour], opacity)
            hull(context, [position(index) for index in cells], size, size * 0.12, (left, top))
            context.fill()
        for index, mark in self.marks.items():
            x, y = position(index)
            recent = index in self.recent
            draw_mark(
                context, colours, mark, left + (x + 0.5) * size, top + (y + 0.5) * size, size, recent
            )
        if self.active and self.cursor is not None:
            x, y = position(self.cursor)
            paint(context, colours["cursor"])
            context.set_line_width(2)
            context.rectangle(left + x * size + 1, top + y * size + 1, size - 1, size - 1)
            context.stroke()


def draw_mark(context, colours, mark, x, y, size, recent=True):
    """Each mark has its own shape: colours are never the only difference.

    The shots of the last volley stand out: older misses are pale, new hits have a frame.
    """
    if mark == "miss":
        paint(context, colours["miss"], 1 if recent else 0.45)
        context.arc(x, y, size * (0.2 if recent else 0.15), 0, 2 * math.pi)
        context.fill()
    elif mark in ("hit", "sunk", "flash"):
        half = size * (0.38 if mark == "hit" else 0.5)
        if mark != "sunk":
            paint(context, colours["hit" if mark == "hit" else "aim"])
            context.rectangle(x - half, y - half, 2 * half, 2 * half)
            context.fill()
        if mark != "flash":
            arm = size * 0.2
            paint(context, colours["cross"])
            context.set_line_width(max(1.5, size * 0.09))
            context.move_to(x - arm, y - arm)
            context.line_to(x + arm, y + arm)
            context.move_to(x + arm, y - arm)
            context.line_to(x - arm, y + arm)
            context.stroke()
            if recent:
                paint(context, colours["cursor"])
                context.set_line_width(max(1.5, size * 0.09))
                half = size * 0.44
                context.rectangle(x - half, y - half, 2 * half, 2 * half)
                context.stroke()
    elif mark == "aim":
        paint(context, colours["aim"])
        context.set_line_width(max(2, size * 0.12))
        context.arc(x, y, size * 0.3, 0, 2 * math.pi)
        context.stroke()
        context.arc(x, y, size * 0.1, 0, 2 * math.pi)
        context.fill()


class Legend(Gtk.Box):
    """What the marks mean."""

    SIZE = 20

    def __init__(self):
        super().__init__(spacing=18, halign=Gtk.Align.CENTER)
        self.items = {}
        for name, text in (
            ("good", "ship placed"),
            ("bad", "not allowed here"),
            ("aim", "your shot, not fired yet"),
            ("miss", "miss"),
            ("old", "older miss"),
            ("hit", "hit"),
            ("sunk", "ship sunk"),
            ("recent", "framed: last turn"),
            ("revealed", "ship that you did not find"),
            ("chance", "the redder, the more likely a ship"),
        ):
            picture = Gtk.DrawingArea(valign=Gtk.Align.CENTER)
            picture.set_size_request(self.SIZE, self.SIZE)
            picture.connect("draw", self._draw, name)
            label = Gtk.Label()
            label.set_markup(f"<small>{text}</small>")
            item = Gtk.Box(spacing=5)
            item.pack_start(picture, False, False, 0)
            item.pack_start(label, False, False, 0)
            item.show_all()
            item.set_no_show_all(True)
            self.items[name] = item
            self.pack_start(item, False, False, 0)

    def show_for(self, stage, chances, lost):
        placing = stage == "placing"
        shown = {
            "good": placing,
            "bad": placing,
            "aim": stage in ("aiming", "firing"),
            "revealed": lost,
            "chance": chances and not placing,
        }
        for name, item in self.items.items():
            item.set_visible(shown.get(name, not placing))

    def _draw(self, widget, context, name):
        colours, size = palette(widget), self.SIZE
        paint(context, colours["water"])
        context.rectangle(0, 0, size, size)
        context.fill()
        if name in ("good", "bad", "revealed", "sunk"):
            paint(context, colours["ship" if name == "revealed" else name])
            context.rectangle(2, 2, size - 4, size - 4)
            context.fill()
        elif name == "chance":
            paint(context, colours["chance"], 0.6)
            context.rectangle(0, 0, size, size)
            context.fill()
        mark = {"old": "miss", "recent": "hit"}.get(name, name)
        draw_mark(context, colours, mark, size / 2, size / 2, size, name in ("miss", "recent"))


class FleetView(Gtk.Box):
    """The six ships of a side, with their real shape and their state."""

    def __init__(self, on_press=None):
        super().__init__(spacing=4, homogeneous=True)
        self.states = ["waiting"] * len(FLEET)
        self.hits = [0] * len(FLEET)
        self.items = []
        for number, kind in enumerate(FLEET):
            picture = Gtk.DrawingArea()
            picture.set_size_request(66, 30)
            picture.connect("draw", self._draw, number)
            name = Gtk.Label()
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            column.pack_start(picture, False, False, 0)
            column.pack_start(name, False, False, 0)
            if on_press:
                item = Gtk.Button(relief=Gtk.ReliefStyle.NONE, focus_on_click=False)
                item.set_tooltip_text(f"Place the {kind} again")
                item.connect("clicked", lambda _button, n=number: on_press(n))
                item.add(column)
            else:
                item = column
            self.items.append((item, picture, name))
            self.pack_start(item, True, True, 0)
        self.update(self.states)

    def update(self, states, hits=None):
        self.states = list(states)
        self.hits = list(hits or [0] * len(FLEET))
        texts = {"waiting": "to place", "current": "placing", "placed": "placed", "sunk": "SUNK"}
        for number, (_item, picture, name) in enumerate(self.items):
            state = self.states[number]
            text = texts.get(state, "afloat")
            if state == "afloat" and self.hits[number]:
                text = f"{self.hits[number]}/{len(SHAPES[FLEET[number]])} hit"
            name.set_markup(f"<small><b>{FLEET[number]}</b>\n{text}</small>")
            name.set_justify(Gtk.Justification.CENTER)
            picture.queue_draw()

    def _draw(self, widget, context, number):
        shape = SHAPES[FLEET[number]]
        xs, ys = [x for x, _ in shape], [y for _, y in shape]
        size = min(13, widget.get_allocated_width() / 5.2)
        width, height = (max(xs) - min(xs) + 1) * size, (max(ys) - min(ys) + 1) * size
        origin = (
            (widget.get_allocated_width() - width) / 2 - min(xs) * size,
            (widget.get_allocated_height() - height) / 2 - min(ys) * size,
        )
        state = self.states[number]
        colours = palette(self)
        names = {"waiting": "waiting", "current": "aim", "placed": "good", "sunk": "sunk"}
        colour = names.get(state, "ship")
        paint(context, colours[colour], 0.55 if state == "waiting" else 1)
        hull(context, shape, size, size * 0.08, origin)
        context.fill()
        if state == "afloat" and self.hits[number]:  # as many red cells as hits
            paint(context, colours["hit"])
            hull(context, sorted(shape)[: self.hits[number]], size, size * 0.08, origin)
            context.fill()
        if state == "sunk":
            paint(context, colours["hit"])
            context.set_line_width(2.5)
            middle = widget.get_allocated_width() / 2
            context.move_to(middle - 28, widget.get_allocated_height() - 3)
            context.line_to(middle + 28, 3)
            context.stroke()
