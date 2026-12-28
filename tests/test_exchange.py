"""Exchange of battles: what is refused matters more than what is accepted."""

import json
import sqlite3
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from battleships import exchange  # noqa: E402
from battleships.database import Database  # noqa: E402
from battleships.game import COMPUTER, PLAYER, replay  # noqa: E402
from tests.battles import assisted, battle, left_battle  # noqa: E402


def entry(game, **changes):
    return {"name": "Ann", "date": "2026-12-28T10:00", "battle": game.record(), **changes}


class Exchange(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.ann, self.bob = (Database(Path(self.folder.name) / f"{name}.s3db") for name in ("ann", "bob"))

    def test_scores_travel_once(self):
        """Battles won, lost, left and won with help: the two computers end with the same database."""
        for game in (battle(1), battle(2, "1.22"), battle(3, winner=COMPUTER), left_battle(5), assisted(battle(6))):
            self.ann.add("Ann Élise", game)
        self.bob.add("Bob", battle(4))
        data, number = exchange.export(self.ann)
        self.assertEqual(number, 5, "the scores of versions 1.x stay where they are")
        self.assertEqual(exchange.merge(self.bob, data), (5, 0, 0))
        self.assertEqual(exchange.merge(self.bob, data), (0, 5, 0))
        self.assertEqual(exchange.merge(self.ann, data), (0, 5, 0))
        back, number = exchange.export(self.bob)
        self.assertEqual(number, 6)
        self.assertEqual(exchange.merge(self.ann, back), (1, 5, 0))
        for name in ("Ann Élise", "Bob"):
            self.assertEqual(self.ann.battles(name), self.bob.battles(name))
        self.assertEqual(sorted(self.ann.for_export()), sorted(self.bob.for_export()))
        self.assertEqual(sorted(map(str, self.ann.scores())), sorted(map(str, self.bob.scores())))

    def test_files_of_the_first_kind(self):
        """They only had battles won, with their points, which are not read."""
        old = entry(battle(1), date="2026-12-28", points=899)
        self.assertEqual(exchange.merge(self.bob, exchange.encrypted([old])), (1, 0, 0))
        self.assertEqual(self.bob.battles()[0].points, battle(1).points())

    def test_nothing_is_written_in_clear(self):
        self.ann.add("Ann", battle(1))
        first, second = exchange.export(self.ann)[0], exchange.export(self.ann)[0]
        self.assertNotIn(b"Ann", first)
        self.assertNotIn(b"points", first)
        self.assertNotEqual(first[-200:], second[-200:], "never twice the same encryption")
        with self.assertRaises(zlib.error):
            zlib.decompress(first[len(exchange.HEADER) + 12 :])

    def test_modified_files_are_refused(self):
        self.ann.add("Ann", battle(1))
        data, _ = exchange.export(self.ann)
        wrong = [data[:-1], data + b"\0", data[:40], exchange.HEADER, b"", b"670\nHelioth\n", b"\xff" * 500]
        for position in range(0, len(data), 7):
            wrong.append(data[:position] + bytes([data[position] ^ 1]) + data[position + 1 :])
        for file in wrong:
            with self.assertRaises(exchange.Unreadable):
                exchange.merge(self.bob, file)
        self.assertEqual(self.bob.battles(), [])

    def test_false_battles_are_refused(self):
        """Even written with the right key: each battle is played again."""
        game, true = battle(1), battle(2)

        def changed(change):
            record = json.loads(json.dumps(game.record()))
            change(record)
            return entry(game, battle=record)

        def swap(record):
            record["fleets"].reverse()

        def one_shot_less(record):
            record["volleys"][0].pop()

        def twice_the_same_cell(record):
            record["volleys"][0][0] = record["volleys"][0][1]

        def outside(record):
            record["volleys"][0][0] = 400

        def text(record):
            record["volleys"][0][0] = "7"

        def ship_moved(record):
            record["fleets"][0][5] = [0, 21]

        def ships_removed(record):
            record["fleets"][1].pop()

        def not_begun(record):
            record["volleys"].clear()

        def too_long(record):
            record["volleys"].append(record["volleys"][0])

        def engine(record):
            record["engine"] = "9.9"

        false = [
            changed(change)
            for change in (
                swap, one_shot_less, twice_the_same_cell, outside, text, ship_moved, ships_removed,
                not_begun, too_long, engine,
            )
        ]  # fmt: skip
        false += [
            entry(game, name=""),
            entry(game, name="x" * 41), entry(game, name="a\nb"), entry(game, name=7),
            entry(game, date="yesterday"), entry(game, date=None), entry(game, date="2026-12-28 10:00:07"),
            entry(game, battle=None),
            entry(game, battle=[]), {}, None, 3, "text", [],
        ]  # fmt: skip
        result = exchange.merge(self.bob, exchange.encrypted([*false, entry(true)]))
        self.assertEqual(result, (1, 0, len(false)))
        self.assertEqual(len(self.bob.battles()), 1)

    def test_wrong_contents(self):
        for contents in ({}, 3, None):
            with self.assertRaises(exchange.Unreadable):
                exchange.merge(self.bob, exchange.encrypted(contents))
        with mock.patch.object(exchange, "LIMIT", 1000), self.assertRaises(exchange.Unreadable):
            exchange.merge(self.bob, exchange.encrypted(["0" * 100_000]))

    def test_lines_changed_in_the_database_are_not_exported(self):
        for seed in (1, 2, 3, 5, 6):
            self.ann.add("Ann", battle(seed, winner=COMPUTER if seed == 6 else PLAYER))
        base = sqlite3.connect(self.ann.path)
        rows = [row[0] for row in base.execute("SELECT id FROM battle WHERE record IS NOT NULL ORDER BY id")]
        base.execute("UPDATE battle SET points = 899 WHERE id = ?", rows[:1])
        base.execute("UPDATE battle SET player = 'Eve' WHERE id = ?", rows[1:2])
        base.execute("UPDATE battle SET date = '2020-01-01' WHERE id = ?", rows[2:3])
        base.execute("UPDATE battle SET result = 'won' WHERE id = ?", rows[4:])
        base.commit()
        base.close()
        self.assertEqual(exchange.export(self.ann)[1], 1)

    def test_replay(self):
        game = battle(5)
        again = replay(json.loads(json.dumps(game.record())))
        self.assertEqual((again.winner, again.points(), again.score()), (PLAYER, game.points(), game.score()))
        self.assertEqual(again.record(), game.record())
        self.assertTrue(replay(assisted(game).record()).assisted)

    def test_without_the_package(self):
        with mock.patch.dict(sys.modules, {"cryptography.hazmat.primitives.ciphers.aead": None}):
            with self.assertRaisesRegex(exchange.Unreadable, "install.sh"):
                exchange.export(self.ann)


if __name__ == "__main__":
    unittest.main()
