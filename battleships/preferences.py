"""The preferences. Each change applies at once."""

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

from .appearance import THEMES  # noqa: E402
from .engines import DEFAULT, OFFERED  # noqa: E402
from .exchange import NAME_LENGTH  # noqa: E402
from .game import COMPUTER, PLAYER  # noqa: E402

RATING = (
    "The rating follows the principle of the Elo rating in chess: with 100 points more, "
    "an engine wins 64\u00a0% of its games, with 200 points more, 76\u00a0%."
)


class Preferences(Gtk.Dialog):
    """``change(key, value)`` is called for each setting that changes."""

    def __init__(self, parent, settings, change):
        super().__init__(title="Preferences", transient_for=parent, modal=True)
        close = self.add_button("Close", Gtk.ResponseType.CLOSE)
        self.connect("response", lambda *_: self.destroy())
        self.set_resizable(False)
        self.settings, self.change = settings, change
        self.widgets = {}
        self.grid = Gtk.Grid(row_spacing=8, column_spacing=24, border_width=16)
        self.row = 0
        self.get_content_area().add(self.grid)

        self._heading("Player")
        name = Gtk.Entry(text=settings["player"], max_length=NAME_LENGTH, placeholder_text="Your name")
        name.connect("changed", lambda entry: change("player", entry.get_text().strip()))
        self._add("player", "Name, for the scores and the statistics", name)
        self._heading("Appearance")
        self._list("theme", "Theme", THEMES)
        self._heading("Sound")
        self._switch("shots", "Sound of the shots")
        self._heading("Engine of the computer")
        self._engines()
        self._switch(
            "analysis",
            f"Show what the computer thinks (engine {DEFAULT})",
            "During a battle, your sea turns red where it expects a ship, and it tells the habit that it suspects.",
        )
        self._heading("Battle")
        self._list("first", "Who starts the next game", {PLAYER: "You", COMPUTER: "The computer"})
        delay = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 9, 1)
        delay.set_value(settings["delay"])
        delay.set_size_request(180, -1)
        delay.connect("value-changed", lambda scale: change("delay", int(scale.get_value())))
        self._add("delay", "Time per shot (0: at once, 9: slow)", delay)
        self._switch("show_ships", "Show my ships during the battle")
        self._refresh()
        self.show_all()
        name.select_region(0, 0)
        close.grab_focus()  # not the name, that any key would replace

    def _heading(self, text):
        title = Gtk.Label(xalign=0, margin_top=10 if self.row else 0)
        title.set_markup(f"<b>{text}</b>")
        self.grid.attach(title, 0, self.row, 2, 1)
        self.row += 1

    def _add(self, key, text, widget, note=""):
        title = Gtk.Label(label=text, xalign=0, margin_start=12, hexpand=True, wrap=True, max_width_chars=50)
        if note:
            title.set_markup(f"{text}\n<small>{note}</small>")
        title.set_mnemonic_widget(widget)
        self.grid.attach(title, 0, self.row, 1, 1)
        self.grid.attach(widget, 1, self.row, 1, 1)
        self.widgets[key] = widget
        self.row += 1

    def _switch(self, key, text, note=""):
        switch = Gtk.Switch(active=self.settings[key], halign=Gtk.Align.END, valign=Gtk.Align.CENTER)
        switch.connect("notify::active", lambda *_: self.change(key, switch.get_active()))
        self._add(key, text, switch, note)

    def _list(self, key, text, choices):
        box = Gtk.ComboBoxText()
        for value, name in choices.items():
            box.append(value, name)
        box.set_active_id(self.settings[key])
        box.connect("changed", lambda *_: self.change(key, box.get_active_id()))
        self._add(key, text, box)

    def _engines(self):
        self.engines = {}
        first = None
        for name, engine in OFFERED.items():
            title = Gtk.Label(xalign=0, wrap=True, max_width_chars=58, margin_start=4)
            default = " (default)" if name == DEFAULT else ""
            title.set_markup(
                f"Engine {name}{default} — <b>rating {engine.rating}</b>\n<small>{engine.text}</small>"
            )
            button = Gtk.RadioButton(group=first, margin_start=12)
            first = first or button
            button.add(title)
            button.set_active(name == self.settings["engine"])
            button.connect("toggled", self._choose_engine, name)
            self.engines[name] = button
            self.grid.attach(button, 0, self.row, 2, 1)
            self.row += 1
        note = Gtk.Label(xalign=0, wrap=True, max_width_chars=62, margin_start=12)
        note.set_markup(f"<small>{RATING} The choice applies to the next battle.</small>")
        self.grid.attach(note, 0, self.row, 2, 1)
        self.row += 1

    def _choose_engine(self, button, name):
        if button.get_active():
            self.change("engine", name)
            self._refresh()

    def _refresh(self):
        """Only the engine that works out probabilities can show them."""
        self.widgets["analysis"].set_sensitive(self.settings["engine"] == DEFAULT)
