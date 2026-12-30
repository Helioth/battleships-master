"""The battles of all the players of this computer, in an SQLite database.

Everything that is known of a battle comes from its record, the list of all its volleys
(``Game.record``). The columns beside it only avoid playing it again each time. The scores of
versions 1.x are there too, without a record: only the points and the name were stored then.

The table ``random_score`` is about something else: battles where both sides play at random and the
player starts (``random_battles.py``). For each score: how many were won by the player with it, and how
many were lost, the computer having this score. The sum of both columns is the number of battles.
"""

from __future__ import annotations  # for Python 3.9

import datetime
import hmac
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

from .game import COMPUTER, PLAYER, WON, replay
from .random_battles import starting_counts

HISTORY = Path(__file__).with_name("history.sco")
OLD = "1.x"  # version of the engine of the scores of versions 1.x
LAYOUT = 5
# The scores that can be listed, by the engine that was beaten
LISTS = {"all": "%", "1.x": "1.%", "2.x": "2.%"}


class Battle(NamedTuple):
    player: str
    date: str | None
    engine: str
    result: str
    assisted: int
    points: int | None  # only for a battle won without help
    first: str | None  # who started
    volleys: int | None  # those of the player, then their shots and their hits
    shots: int | None
    hits: int | None
    record: str | None = None


COLUMNS = ", ".join(Battle._fields)


def default_path():
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    return Path(base) / "battleships-master" / "scores.s3db"


def read_sco(path):
    """The (points, name) pairs of a ``ships.sco`` file: one line of points, one line of name."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return [(int(points), name) for points, name in zip(lines[::2], lines[1::2])]


def text_of(record):
    """The only way to write a battle: the same battle always gives the same text."""
    return json.dumps(record, separators=(",", ":"), sort_keys=True)


def seal(*values):
    """Protects a line of the database against a change made by hand."""
    return hmac.new(b"BattleShips Master score 1", json.dumps(values).encode(), "sha256").hexdigest()


def now():
    return datetime.datetime.now().isoformat(timespec="minutes")


def battle_of(player, game, date):
    """All that is stored of a battle, computed from the battle itself."""
    sea = game.seas[COMPUTER]
    return Battle(
        player=player.strip() or "n/a",
        date=date,
        engine=game.engine_name,
        result=game.result,
        assisted=int(game.assisted),
        points=game.points() if game.result == WON and not game.assisted else None,
        first=game.first,
        volleys=game.turns[PLAYER],
        shots=len(sea.shots),
        hits=sum(len(ship & sea.shots) for ship in sea.fleet),
        record=text_of(game.record()),
    )


class Database:
    def __init__(self, path=None):
        self.path = Path(path or default_path())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._open() as base:
            layout = base.execute("PRAGMA user_version").fetchone()[0]
            if layout < LAYOUT:
                base.execute("BEGIN")
                if layout < 4:
                    self._create_battles(base, layout)
                self._create_random_scores(base)
                base.execute(f"PRAGMA user_version = {LAYOUT}")

    def _create_battles(self, base, layout):
        if layout == 0:
            # First start: the scores of versions 1.10 to 1.23. Their dates were not kept.
            old = [(points, name, None, OLD, None, None) for points, name in read_sco(HISTORY)]
        else:
            # Layouts 1 to 3 only had the battles won; the third one had their records.
            record = "tbattle, tseal" if layout == 3 else "NULL, NULL"
            old = base.execute(
                f"SELECT iscore, tname, tdate, tversion, {record} FROM score ORDER BY idsql"
            ).fetchall()
            base.execute("DROP TABLE score")  # with its index, which had the name of the new table
        base.execute(
            "CREATE TABLE battle (id INTEGER PRIMARY KEY, player TEXT NOT NULL, date TEXT,"
            " engine TEXT NOT NULL, result TEXT NOT NULL, assisted INTEGER NOT NULL, points INTEGER,"
            " first TEXT, volleys INTEGER, shots INTEGER, hits INTEGER, record TEXT UNIQUE, seal TEXT)"
        )
        for points, name, date, engine, record, mark in old:
            if record and mark == seal(points, name, date, engine, record):
                self._insert(base, battle_of(name, replay(json.loads(record)), date))
            else:
                # The first layout kept the version of the game: 2.0.0
                engine = OLD if engine == OLD else ".".join(engine.split(".")[:2])
                self._insert(base, Battle(name, date, engine, WON, 0, points, None, None, None, None))

    @staticmethod
    def _create_random_scores(base):
        """Every score between the lowest and the highest ones, with the battles already played for the game."""
        base.execute(
            "CREATE TABLE random_score (score INTEGER PRIMARY KEY,"
            " won INTEGER NOT NULL, lost INTEGER NOT NULL)"  # by the player, who starts
        )
        base.executemany("INSERT INTO random_score VALUES (?, ?, ?)", starting_counts())

    def _open(self):
        return closing_transaction(sqlite3.connect(self.path, timeout=10))

    @staticmethod
    def _insert(base, battle):
        """Adds a battle, unless it is already there. Returns the number of lines added."""
        return base.execute(
            f"INSERT OR IGNORE INTO battle ({COLUMNS}, seal) VALUES ({'?, ' * len(battle)}?)",
            (*battle, seal(*battle)),
        ).rowcount

    def add(self, player, game, date=None):
        """Stores a battle that ended: won, lost, or left by the player."""
        with self._open() as base:
            self._insert(base, battle_of(player, game, date or now()))

    def merge(self, battles):
        """Adds these battles. Returns how many were not known yet."""
        with self._open() as base:
            return sum(self._insert(base, battle) for battle in battles)

    def add_random(self, won, lost, lowest):
        """Adds random battles: how many were won, and lost, with each score, from the lowest one."""
        rows = [(a, b, score) for score, (a, b) in enumerate(zip(won, lost), lowest) if a or b]
        with self._open() as base:
            base.executemany(
                "UPDATE random_score SET won = won + ?, lost = lost + ? WHERE score = ?",
                rows,
            )

    def reset_random(self):
        """Forgets all the random battles, even those that came with the game."""
        with self._open() as base:
            base.execute("UPDATE random_score SET won = 0, lost = 0")

    # ------------------------------------------------------------------ reading

    def scores(self, engines="all"):
        """(points, player, date or None, version of the engine), the best first. ``engines``: see LISTS."""
        with self._open() as base:
            return base.execute(
                "SELECT points, player, date, engine FROM battle WHERE points IS NOT NULL"
                " AND engine LIKE ? ORDER BY points DESC, id",
                (LISTS[engines],),
            ).fetchall()

    def battles(self, player=None):
        """The battles of version 2, of one player or of all of them, from the oldest, without records."""
        with self._open() as base:
            rows = base.execute(
                f"SELECT {COLUMNS.replace(', record', '')} FROM battle WHERE engine <> ?"
                " AND (? IS NULL OR player = ?) ORDER BY date, id",
                (OLD, player, player),
            )
            return [Battle(*row) for row in rows]

    def old_scores(self, player):
        """The points of a player with versions 1.x."""
        with self._open() as base:
            rows = base.execute("SELECT points FROM battle WHERE engine = ? AND player = ?", (OLD, player))
            return [points for (points,) in rows]

    def random_scores(self):
        """For each score, from the lowest one: random battles won by the player with it, by the computer with it."""
        with self._open() as base:
            rows = base.execute("SELECT won, lost FROM random_score ORDER BY score").fetchall()
        return [list(column) for column in zip(*rows)]

    def last_player(self):
        with self._open() as base:
            row = base.execute(
                "SELECT player FROM battle WHERE engine <> ? ORDER BY id DESC LIMIT 1", (OLD,)
            ).fetchone()
        return row[0] if row else ""

    def for_export(self):
        """The battles that can be given to another player.

        A line changed by hand in the database is left out. So are the scores of versions 1.x:
        their battles were never stored, and every copy of the game has them already.
        """
        with self._open() as base:
            rows = base.execute(
                f"SELECT {COLUMNS}, seal FROM battle WHERE record IS NOT NULL ORDER BY id"
            ).fetchall()
        return [Battle(*row) for *row, mark in rows if mark == seal(*row)]


class closing_transaction(closing):
    """A connection that is committed, or rolled back after an error, then closed."""

    def __enter__(self):
        return self.thing

    def __exit__(self, kind, *details):
        try:
            self.thing.rollback() if kind else self.thing.commit()
        finally:
            super().__exit__(kind, *details)
