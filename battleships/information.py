"""The help, the histories, and “About” with the update of the game."""

import re
import threading

import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

from . import VERSION, YEARS, update  # noqa: E402
from .engines import OFFERED  # noqa: E402
from .rules import FLEET, SHAPES  # noqa: E402
from .sea_view import FleetView  # noqa: E402

HELP = """## The goal
Sink the six ships of the computer before it sinks yours.

## The fleet
Each side hides the six ships drawn above in a sea of 20 × 20 cells. They can be turned. \
**Two ships never touch, not even by a corner.**

## Placing your ships
Click on your sea to place each ship, or choose “Place at random”. Click on a ship to take it \
back. When the six ships are placed, start the battle.

## A turn
- **You fire 4 shots for each of your ships still afloat**: 24 at the start, then 4 fewer for each ship that you lose.
- All the shots of a turn are placed before the first one is fired. Until then, they can be taken back.
- Once they are fired, each shot shows a miss or a hit. A ship is sunk when all its cells are hit, and it then turns purple.
- The computer fires next, with the same rule.

## The end
The first side to sink the six ships of the other wins. If you lose, the ships that you did not \
sink are shown.

## The score
Only a battle that you win without help brings points:
- 40 points to start with;
- for each ship still afloat, 10 times its number of cells;
- for each ship never hit, 5 more times its number of cells;
- 5 points for each cell of your ships that was not hit;
- 1 point for each shot that you fired, minus 1 for each shot of the computer;
- 3 points less for each turn of the computer;
- 100 points if you lost no ship.

## Help
“Show likely cells” colours the enemy sea: the redder a cell, the more likely it holds a ship. \
The battle then brings no score.

## Leaving a battle
Close the game when you like: the next start continues the battle. “New game” gives it up, and \
it then counts as lost.

## Scores and statistics
- **High scores**: all the battles won, and the scores of versions 1.x. The dark lines of the chart \
tell how likely each score is when both sides play at random and you start.
- **Players**: the results of each player, and a rating that compares them with the engines.
- **Export and import**: all your battles in an encrypted file, for another player. Battles \
already there are not added twice, and each one is played again to check it.

## Mouse
- **Click**: place a ship or a shot, or take it back.
- **Right click or wheel**: turn the ship.

## Keyboard
- **Arrows or numeric keypad** (diagonals included): move.
- **Enter, Space or 5**: place a ship or a shot, or take it back.
- **R**: turn the ship.
- **F**: start the battle, then fire the shots.

## The computer
It never looks at your ships. It works out the probability of each cell from the shots already \
fired. “Show what the computer thinks”, in the preferences, displays it on \
your sea. The preferences also let you play against the original engine of 1997.
"""


ABOUT = """\
A naval battle against the computer: sink its six ships before it sinks yours.

First written in Turbo Pascal in 1996, rewritten in Python for Linux thirty years later, \
with the same way to count the points.

The computer never looks at your ships. Its engine works out where they are likely to be; \
the original engine of 1997 can still be chosen in the preferences."""

ICON = update.ROOT / "assets" / "battleships-master.svg"
PAGE = "https://github.com/Helioth/battleships-master"


def text_view(text):
    """Shows headings (##), lists (-) and bold (**), the only forms used by these texts."""
    view = Gtk.TextView(
        editable=False,
        cursor_visible=False,  # the arrow keys then scroll the text
        wrap_mode=Gtk.WrapMode.WORD,
        left_margin=16,
        right_margin=16,
        bottom_margin=12,
        pixels_below_lines=4,
    )
    buffer = view.get_buffer()
    buffer.create_tag("heading", weight=Pango.Weight.BOLD, scale=1.2, pixels_above_lines=12)
    buffer.create_tag("item", left_margin=32, indent=-9)
    buffer.create_tag("bold", weight=Pango.Weight.BOLD)
    for line in filter(None, text.splitlines()):
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line).replace("`", "")
        tags = []
        if line.startswith("## "):
            line, tags = line[3:], ["heading"]
        elif line.startswith("- "):
            line, tags = "• " + line[2:], ["item"]
        for number, part in enumerate(re.split(r"\*\*(.+?)\*\*", line + "\n")):
            bold = ["bold"] if number % 2 else []
            buffer.insert_with_tags_by_name(buffer.get_end_iter(), part, *tags, *bold)
    buffer.place_cursor(buffer.get_start_iter())
    return view


def scrolled(widget):
    scroll = Gtk.ScrolledWindow(shadow_type=Gtk.ShadowType.IN)
    scroll.add(widget)
    return scroll


def _page(parent, title, top, text):
    dialog = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    dialog.set_default_size(680, 600)
    dialog.add_button("Close", Gtk.ResponseType.CLOSE)
    dialog.connect("response", lambda *_: dialog.destroy())
    box = dialog.get_content_area()
    box.set_border_width(12)
    box.set_spacing(12)
    view = text_view(text)
    box.pack_start(top, False, False, 0)
    box.pack_start(scrolled(view), True, True, 0)
    dialog.show_all()
    view.grab_focus()


def show_help(parent):
    fleet = FleetView()
    fleet.update(["afloat"] * len(FLEET))
    for kind, (_item, _picture, name) in zip(FLEET, fleet.items):
        name.set_markup(f"<small><b>{kind}</b>\n{len(SHAPES[kind])} cells</small>")
    _page(parent, "Help", fleet, HELP)


# Title: (file, what is written above it)
HISTORIES = {
    "Game history": (update.HISTORIES[0], f"Installed version: {VERSION}"),
    "Engine history": (update.HISTORIES[1], f"Engines of this version: {' and '.join(OFFERED)}"),
}


def show_history(parent, title):
    name, top = HISTORIES[title]
    try:
        text = (update.ROOT / name).read_text(encoding="utf-8")
    except OSError as error:
        text = f"The history could not be read: {error}"
    _page(parent, title, Gtk.Label(label=top), re.sub(r"\A# .*\n", "", text))


class AboutDialog(Gtk.Dialog):
    """What the game is, and whether it is up to date.

    It looks for an update as soon as it opens, then proposes to install it, then to restart,
    without ever blocking the window.
    """

    INSTALL, RESTART = 1, 2

    def __init__(self, parent, restart):
        super().__init__(title="About", transient_for=parent, modal=True)
        self.restart = restart
        self.closed = self.installing = False
        self.set_default_size(520, -1)
        self.add_buttons(
            "Close", Gtk.ResponseType.CLOSE, "Update now", self.INSTALL, "Restart now", self.RESTART
        )
        self.actions = {
            name: self.get_widget_for_response(answer)
            for name, answer in (("install", self.INSTALL), ("restart", self.RESTART))
        }
        try:
            picture = GdkPixbuf.Pixbuf.new_from_file_at_size(str(ICON), 96, 96)
            self.logo = Gtk.Image.new_from_pixbuf(picture)
        except GLib.Error:  # a system that cannot read SVG pictures
            self.logo = Gtk.Image.new_from_icon_name("applications-games", Gtk.IconSize.DIALOG)
        name = Gtk.Label(justify=Gtk.Justification.CENTER)
        name.set_markup(
            f"<span size='x-large' weight='bold'>BattleShips Master</span>\nVersion {VERSION} ({YEARS}), by Helioth"
        )
        text = Gtk.Label(
            label=ABOUT, wrap=True, width_chars=60, max_width_chars=60, justify=Gtk.Justification.CENTER
        )
        page = Gtk.LinkButton(uri=PAGE, label="Project page on GitHub", halign=Gtk.Align.CENTER)
        self.spinner = Gtk.Spinner()
        self.headline = Gtk.Label(wrap=True)
        self.detail = Gtk.Label(
            wrap=True, selectable=True, can_focus=False, width_chars=60, max_width_chars=60,
            justify=Gtk.Justification.CENTER,
        )  # fmt: skip
        self.description = text, page
        self.notes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box = self.get_content_area()
        box.set_border_width(16)
        box.set_spacing(10)
        line = Gtk.Separator()
        for widget in (self.logo, name, text, page, line, self.spinner, self.headline, self.detail):
            box.pack_start(widget, False, False, 0)
        box.pack_start(self.notes, True, True, 0)
        for button in self.actions.values():
            button.get_style_context().add_class("suggested-action")
            button.set_no_show_all(True)
        self.connect("response", self._answered)
        self.connect("delete-event", lambda *_: self.installing)
        self.connect("destroy", self._destroyed)
        self.show_all()
        self.get_widget_for_response(Gtk.ResponseType.CLOSE).grab_focus()
        self._work("Looking for an update on GitHub…", update.check)

    def _work(self, text, action):
        self._show(update.Outcome(text, ""))
        self.spinner.show()
        self.spinner.start()

        def work():
            outcome = action()
            GLib.idle_add(self._done, outcome)

        threading.Thread(target=work, daemon=True).start()

    def _done(self, outcome):
        self.installing = False
        if not self.closed:
            self.spinner.stop()
            self.spinner.hide()
            self._show(outcome)
        return GLib.SOURCE_REMOVE

    def _show(self, outcome):
        self.headline.set_markup(f"<b>{GLib.markup_escape_text(outcome.title)}</b>")
        self.detail.set_text(outcome.detail)
        self.detail.set_visible(bool(outcome.detail))
        for child in self.notes.get_children():
            child.destroy()
        if outcome.notes:
            scroll = scrolled(text_view(outcome.notes))
            scroll.set_size_request(-1, 200)
            self.notes.pack_start(scroll, True, True, 0)
            self.notes.show_all()
        for widget in self.description:  # what is new takes its place, to fit in a small screen
            widget.set_visible(not outcome.notes)
        self.set_response_sensitive(Gtk.ResponseType.CLOSE, not self.installing)
        for name, button in self.actions.items():
            button.set_visible(name == outcome.action)
        self.resize(520, 1)  # back to the height that the text needs

    def _answered(self, _dialog, answer):
        if self.installing:
            return
        if answer == self.INSTALL:
            self.installing = True
            self._work("Installing the update…", update.install)
            return
        self.destroy()
        if answer == self.RESTART:
            self.restart()

    def _destroyed(self, *_):
        self.closed = True
