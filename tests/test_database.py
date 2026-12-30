"""The stored battles, the statistics of the players, their rating, and the battle in progress."""

import json
import os
import random
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from battleships import players, unfinished  # noqa: E402
from battleships.database import HISTORY, Battle, Database, read_sco, seal, text_of  # noqa: E402
from battleships.engines import ENGINES  # noqa: E402
from battleships.game import COMPUTER, LEFT, LOST, PLAYER, WON  # noqa: E402
from battleships.players import START, expected, progress, rating, share, statistics  # noqa: E402
from battleships.random_battles import LOWEST, starting_counts  # noqa: E402
from tests.battles import assisted, battle, left_battle  # noqa: E402


class Stored(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "new" / "scores.s3db"

    def test_history_is_there_once(self):
        first = Database(self.path).scores()
        self.assertEqual(len(first), 494)
        self.assertEqual(first[0], (670, "Helioth", None, "1.x"))
        self.assertEqual(first[7][:2], (529, "Absalon"))
        self.assertIn("Valéry", [row[1] for row in first])
        self.assertEqual(Database(self.path).scores(), first)
        self.assertEqual([row[:2] for row in first], read_sco(HISTORY))
        self.assertEqual(Database(self.path).battles(), [], "they are not battles of version 2")
        self.assertEqual(len(Database(self.path).old_scores("Helioth")), 43)

    def test_every_end_is_stored(self):
        base = Database(self.path)
        self.assertEqual(base.last_player(), "")
        won, lost, left = battle(1), battle(2, "1.22", COMPUTER), left_battle(3)
        helped = assisted(battle(4))
        for name, game in (("Ann", won), ("Ann", lost), ("Ann", left), ("Ann", helped), ("  ", battle(5))):
            base.add(name, game)
        self.assertEqual(base.last_player(), "n/a")
        rows = base.battles("Ann")
        self.assertEqual([row.result for row in rows], [WON, LOST, LEFT, WON])
        self.assertEqual([row.points for row in rows], [won.points(), None, None, None])
        self.assertEqual([row.assisted for row in rows], [0, 0, 0, 1])
        self.assertEqual([row.engine for row in rows], ["2.0", "1.22", "2.0", "2.0"])
        self.assertEqual(rows[0].volleys, won.turns[PLAYER])
        self.assertEqual((rows[0].shots, rows[0].hits), (len(won.seas[COMPUTER].shots), 26))
        base.add("Bob", won)
        self.assertEqual(len(base.battles()), 5, "the same battle counts once")

    def test_high_scores_are_the_battles_won_without_help(self):
        base = Database(self.path)
        for name, game in (("Ann", battle(1)), ("Bob", battle(2, "1.22")), ("Cid", assisted(battle(3)))):
            base.add(name, game)
        base.add("Dan", battle(4, winner=COMPUTER))
        self.assertEqual([row[1::2] for row in base.scores("2.x")], [("Ann", "2.0")])
        self.assertEqual(len(base.scores()), 496)
        self.assertIn(("Bob", "1.22"), [row[1::2] for row in base.scores()])
        old = base.scores("1.x")
        self.assertEqual((len(old), {row[3] for row in old}), (495, {"1.x", "1.22"}))

    def test_lists_of_the_former_layouts(self):
        """The first one kept the version of the game: all its new scores were won against engine 2.0."""
        game = battle(7, "1.22")
        record = text_of(game.record())
        new = (game.points(), "Bob", "2026-12-28", "1.22", record)
        for layout, version in ((1, "2.0.0"), (2, "2.0"), (3, "2.0")):
            path = self.path.with_name(f"{layout}.s3db")
            path.parent.mkdir(exist_ok=True)
            old = sqlite3.connect(path)
            old.execute(
                "CREATE TABLE score (idsql INTEGER PRIMARY KEY AUTOINCREMENT,"
                " iscore INTEGER NOT NULL, tname TEXT NOT NULL, tdate TEXT, tversion TEXT)"
            )
            old.executemany(
                "INSERT INTO score (iscore, tname, tversion) VALUES (?, ?, ?)",
                [(670, "Helioth", "1.x"), (300, "Ann", version)],
            )
            if layout == 3:
                old.execute("ALTER TABLE score ADD COLUMN tbattle TEXT")
                old.execute("ALTER TABLE score ADD COLUMN tseal TEXT")
                insert = (
                    "INSERT INTO score (iscore, tname, tdate, tversion, tbattle, tseal) VALUES (?, ?, ?, ?, ?, ?)"
                )
                old.execute(insert, (*new, seal(*new)))
            if layout == 3:
                old.execute("CREATE UNIQUE INDEX battle ON score (tbattle)")
            old.execute(f"PRAGMA user_version = {layout}")
            old.commit()
            old.close()
            for _ in range(2):
                base = Database(path)
                self.assertEqual([row[3] for row in base.scores("2.x")], ["2.0"])
                self.assertEqual(len(base.scores()), 2 + (layout == 3))
            if layout == 3:
                (kept,) = base.for_export()
                self.assertEqual((kept.player, kept.points, kept.record), ("Bob", game.points(), record))
                self.assertEqual((kept.hits, kept.first), (26, game.first))


    def test_random_battles(self):
        """A table for every possible score, that only grows; the fourth layout did not have it."""
        start = [list(column) for column in zip(*starting_counts())][1:]
        base = Database(self.path)
        base.add("Ann", battle(1), "2026-12-28")
        self.assertEqual(base.random_scores(), start)
        rows = base.scores(), base.battles(), base.for_export()
        old = sqlite3.connect(self.path)
        old.execute("DROP TABLE random_score")
        old.execute("PRAGMA user_version = 4")
        old.commit()
        old.close()
        for _ in range(2):
            base = Database(self.path)
            self.assertEqual(base.random_scores(), start)
            self.assertEqual((base.scores(), base.battles(), base.for_export()), rows)
        won, lost = ([0] * len(column) for column in start)
        won[0], won[7], lost[-1] = 5, 10**12, 3
        for _ in range(2):
            base.add_random(won, lost, LOWEST)
        added = [[new - old for new, old in zip(*columns)] for columns in zip(base.random_scores(), start)]
        self.assertEqual(added, [[2 * number for number in column] for column in (won, lost)])
        self.assertEqual(Database(self.path).random_scores(), base.random_scores())
        # Once erased they do not come back at the next start, and nothing else is lost
        base.reset_random()
        for _ in range(2):
            self.assertEqual(base.random_scores(), [[0] * len(column) for column in start])
            self.assertEqual((base.scores(), base.battles(), base.for_export()), rows)
            base = Database(self.path)
        base.add_random(won, lost, LOWEST)
        self.assertEqual(base.random_scores(), [won, lost])


def results(wins, battles, engine="2.0", first=PLAYER, player="Ann"):
    """As many battles, the wins spread among them."""
    return [
        Battle(player, "2026-12-28", engine, WON if number * wins // battles < (number + 1) * wins // battles
               else LOST, 0, 300, first, 9, 200, 26)
        for number in range(battles)
    ]  # fmt: skip


class Players(unittest.TestCase):
    def test_statistics(self):
        games = [battle(1), battle(2), battle(3, winner=COMPUTER), left_battle(4), battle(5), assisted(battle(6))]
        with tempfile.TemporaryDirectory() as folder:
            base = Database(Path(folder) / "scores.s3db")
            for number, game in enumerate(games):
                base.add("Ann", game, f"2026-12-28T10:0{number}")
            found = statistics(base.battles("Ann"))
        won = [games[0], games[1], games[4]]
        points = [game.points() for game in won]
        self.assertEqual((found.battles, found.won, found.lost, found.left, found.assisted), (5, 3, 2, 1, 1))
        self.assertEqual((found.streak, found.best_streak), (1, 2))
        self.assertEqual((found.best, found.average), (max(points), round(sum(points) / 3)))
        self.assertAlmostEqual(found.volleys, sum(game.turns[PLAYER] for game in won) / 3)
        shots = [game.seas[COMPUTER].shots for game in games[:5]]
        hits = sum(len(fired & set().union(*game.seas[COMPUTER].fleet)) for fired, game in zip(shots, games))
        self.assertAlmostEqual(found.accuracy, hits / sum(map(len, shots)))
        self.assertAlmostEqual(share(found), 0.6)

    def test_nobody_yet(self):
        empty = statistics([])
        self.assertEqual((empty.battles, empty.best, share(empty), empty.accuracy), (0, None, None, None))
        self.assertIsNone(rating([]))
        self.assertEqual(progress([]), [])

    def test_rating_finds_the_level_again(self):
        """Players of a known level, who win as often as that level says."""
        for level in (900, 1100, 1300):
            for engine, first in (("2.0", PLAYER), ("2.0", COMPUTER), ("1.22", PLAYER)):
                gap = level - ENGINES[engine].rating + (START if first == PLAYER else -START)
                wins = round(50 * expected(gap))
                found = rating(results(wins, 50, engine, first))
                self.assertLess(abs(found.value - level), 2 * found.error, (level, engine, first))
                self.assertLess(found.error, 90)
                self.assertTrue(found.settled)

    def test_rating_moves_the_right_way(self):
        few = rating(results(3, 3))
        self.assertFalse(few.settled)
        self.assertGreater(few.error, 100)
        self.assertGreater(few.value, rating(results(0, 3)).value)
        self.assertGreater(rating(results(5, 9)).value, rating(results(5, 9, "1.22")).value)
        self.assertGreater(rating(results(5, 9, first=COMPUTER)).value, rating(results(5, 9)).value)
        # Only the last battles count, and none that was won with help
        old, new = results(0, 80), results(players.RECENT, players.RECENT)
        self.assertEqual(rating(old + new), rating(new))
        self.assertEqual(rating(new + [row._replace(assisted=1) for row in old]), rating(new))
        self.assertEqual(progress(new)[-1], rating(new).value)


class InProgress(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        patch = mock.patch.dict(os.environ, XDG_DATA_HOME=self.folder.name)
        patch.start()
        self.addCleanup(patch.stop)

    def test_battle_is_found_again(self):
        self.assertIsNone(unfinished.load())
        unfinished.forget()
        for seed in range(12):
            game = left_battle(seed, 2 + seed % 2)
            game.assisted = seed % 3 == 0
            free = [index for index in range(400) if index not in game.seas[COMPUTER].shots]
            aims = random.Random(seed).sample(free, 5) if game.turn == PLAYER else []
            self.assertTrue(unfinished.save(game, aims, True))
            again, placed, helping = unfinished.load()
            self.assertEqual(json.dumps(again.record()), json.dumps(game.record()))
            self.assertEqual((placed, helping, again.turn), (aims, True, game.turn))
            self.assertEqual(again.turns, game.turns)
            if again.turn == COMPUTER:
                again.fire(COMPUTER, again.engine.choose(again.analyse(), again.shots(COMPUTER)))
        unfinished.forget()
        self.assertIsNone(unfinished.load())

    def test_engine_of_1997_goes_on(self):
        """It counts its volleys: the first one is spread out, and one out of five is left to chance."""
        game = left_battle(3, 7, "1.22")
        unfinished.save(game, [], False)
        again = unfinished.load()[0]
        self.assertEqual(again.engine_name, "1.22")
        self.assertEqual(again.engine.turn, game.turns[COMPUTER])
        self.assertGreater(again.engine.turn, 2)

    def test_the_file_gives_nothing_away(self):
        unfinished.save(left_battle(1), [], False)
        data = unfinished.path().read_bytes()
        self.assertNotIn(b"fleets", data)
        unfinished.path().write_bytes(data[:-3] + b"abc")
        self.assertIsNone(unfinished.load(), "a modified file was accepted")

    def test_nowhere_to_write(self):
        with mock.patch.object(Path, "write_bytes", side_effect=OSError("full")):
            self.assertFalse(unfinished.save(left_battle(1), [], False))


if __name__ == "__main__":
    unittest.main()
