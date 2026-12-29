"""Random battles: the library, NumPy and the rules of the game must all follow the exact law.

tests/random_law.csv holds this law, computed apart by tests/random_law.py.
"""

import csv
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from battleships import random_battles  # noqa: E402
from battleships.game import COMPUTER, PLAYER, Game  # noqa: E402
from battleships.random_battles import (  # noqa: E402
    FAST, FULL, HIGHEST, IMPOSSIBLE, LIBRARY, LOWEST, SHAPE, OneByOne, Together, Workers,
    figures, play_with_numpy, powers, probability, shares, starting_counts,
)  # fmt: skip
from battleships.rules import CELLS, random_fleet  # noqa: E402
from battleships.scores import by_steps  # noqa: E402

with (ROOT / "tests" / "random_law.csv").open() as file:
    LAW = np.array([[float(value) for value in row[1:]] for row in csv.reader(file)]).T
SCORES = range(LOWEST, HIGHEST + 1)


def surprise(counts, law=LAW):
    """How far these battles are from the law, in standard deviations: chance rarely goes beyond 4."""
    wanted = law * counts.sum()
    often = wanted >= 10
    # The rare cases are put together
    pairs = [*zip(counts[often], wanted[often]), (counts[~often].sum(), wanted[~often].sum())]
    distance = sum((found - value) ** 2 / value for found, value in pairs if value)
    return (distance - len(pairs) + 1) / np.sqrt(2 * (len(pairs) - 1))


def played(team, seed, battles):
    """A pass of the library, shared by the threads of a team."""
    team.begin(seed, battles)
    players = range(len(team.own))
    with ThreadPoolExecutor(len(players)) as pool:
        going = True
        while going:
            list(pool.map(team.play, players))
            going = team.next()
    return team.counts()


def random_battle(rng):
    """A battle played with the rules of the game: the score of the player, or None if the computer wins."""
    game = Game(random_fleet(rng), PLAYER, 0, computer_fleet=random_fleet(rng))
    left = {side: rng.sample(range(CELLS), CELLS) for side in (PLAYER, COMPUTER)}
    while game.winner is None:
        side, shots = game.turn, game.shots(game.turn)
        game.fire(side, left[side][:shots])
        del left[side][:shots]
    return game.points() if game.winner == PLAYER else None


def with_the_rules(battles, seed=1):
    """How many battles are won with each score."""
    rng, won = random.Random(seed), np.zeros(SHAPE[1], np.int64)
    for _ in range(battles):
        score = random_battle(rng)
        if score is not None:
            won[score - LOWEST] += 1
    return won


class Law(unittest.TestCase):
    def test_table(self):
        self.assertEqual(LAW.shape, SHAPE)
        self.assertAlmostEqual(LAW.sum(), 1, 9)
        possible = np.flatnonzero(LAW.sum(axis=0))
        self.assertEqual((possible[0], possible[-1]), (0, HIGHEST - LOWEST))
        self.assertEqual({score for score, chance in zip(SCORES, LAW[0]) if not chance}, IMPOSSIBLE)

    def test_battles_with_the_rules_of_the_game(self):
        won = with_the_rules(600)
        self.assertLess(abs(won.sum() / 600 - LAW[0].sum()), 0.08)
        found, law = (np.array([number for _, number in by_steps(zip(SCORES, part))]) for part in (won, LAW[0]))
        self.assertLess(surprise(found, law / law.sum()), 4)
        self.assertFalse(won[LAW[0] == 0].any())

    def test_highest_and_lowest_scores(self):
        """Two battles made on purpose, with the rules of the game."""
        fleet = random_fleet(random.Random(5))
        cells = [index for ship in fleet for index in sorted(ship)]  # the corvette is the last one
        water = [index for index in range(CELLS) if index not in cells]
        # All the ships but one at once, then as many shots as possible, against four shots a turn
        game = Game(fleet, PLAYER, 0, computer_fleet=fleet)
        shots = {PLAYER: cells[:24] + water + cells[24:], COMPUTER: list(water)}
        while game.winner is None:
            game.fire(game.turn, [shots[game.turn].pop(0) for _ in range(game.shots(game.turn))])
        self.assertEqual((game.winner, game.points()), (PLAYER, HIGHEST))
        # One cell left to the winner, four shots a turn against as many as possible: three ships are
        # sunk by the last volley, the three others by the one before
        game = Game(fleet, COMPUTER, 0, computer_fleet=fleet)
        last = [cells[17], cells[21], cells[24], water[0], cells[0], cells[8], cells[13], water[1]]
        shots = {
            PLAYER: [index for index in cells if index not in last] + water[2:42] + last,
            COMPUTER: cells[:25] + water,
        }
        while game.winner is None:
            game.fire(game.turn, [shots[game.turn].pop(0) for _ in range(game.shots(game.turn))])
        self.assertEqual((game.winner, game.points()), (PLAYER, LOWEST))


@unittest.skipUnless(FAST, "this computer cannot run the library")
class Library(unittest.TestCase):
    def follows_the_law(self, counts, battles):
        self.assertEqual(counts.sum(), battles)
        self.assertLess(abs(surprise(counts)), 4)
        self.assertFalse(counts[LAW == 0].any())

    def test_large_pass(self):
        """The number of battles of the passes that the game asks for."""
        self.follows_the_law(played(Together(4), 12, Together.MOST), Together.MOST)

    def test_small_passes(self):
        """Few battles are in the same situation: the draws of small numbers are not made like the large ones."""
        team = Together(1)
        self.follows_the_law(played(team, 5, 4_000_000), 4_000_000)
        self.follows_the_law(sum(played(team, seed, 1000) for seed in range(300)), 300_000)
        alone = sum(played(team, seed, 1) for seed in range(300))
        self.assertEqual(alone.sum(), 300)
        self.assertFalse(alone[LAW == 0].any())
        self.assertLess(abs(alone[0].sum() / 300 - LAW[0].sum()), 0.12)

    def test_same_seed(self):
        """The same table, whatever the number of threads, and what was played before."""
        one, three = Together(1), Together(3)
        for battles in (10, 100_000, 10**9):
            counts = played(one, 77, battles)
            self.assertTrue((counts == played(three, 77, battles)).all())
            self.assertFalse((counts == played(three, 78, battles)).all())

    @unittest.skipUnless(shutil.which("gcc"), "GCC is missing")
    def test_made_from_its_source(self):
        source = ROOT / "battleships" / "random_battles.c"
        with tempfile.TemporaryDirectory() as folder:
            made = Path(folder) / "made.so"
            command = next(line[2:] for line in source.read_text().splitlines() if "    gcc -" in line).split()
            command[command.index("random_battles.c")] = str(source)
            command[command.index("random_battles-x86_64.so")] = str(made)
            subprocess.run(command, check=True)
            with mock.patch.object(random_battles, "LIBRARY", made):
                again = random_battles._library()
            with mock.patch.object(random_battles, "FAST", again):
                counts = played(Together(1), 77, 10**6)
        self.assertTrue((counts == played(Together(1), 77, 10**6)).all(), "make the library again: see random_battles.c")

    def test_needs_nothing(self):
        """No other library: it can be loaded with any distribution."""
        if not shutil.which("readelf"):
            self.skipTest("readelf is missing")
        table = subprocess.run(["readelf", "-d", "--dyn-syms", LIBRARY], capture_output=True, text=True, check=True).stdout
        self.assertNotIn("NEEDED", table)
        self.assertEqual([line for line in table.splitlines() if " UND " in line and line.split()[-1] != "UND"], [])


class Playing(unittest.TestCase):
    def test_numpy(self):
        counts = sum(play_with_numpy(seed, 50_000) for seed in range(8))
        self.assertEqual(counts.sum(), 400_000)
        self.assertLess(surprise(counts), 4)
        self.assertFalse(counts[LAW == 0].any())

    def test_workers(self):
        for team in (Together, OneByOne) if FAST else (OneByOne,):
            with mock.patch.object(random_battles, "TEAM", team), mock.patch.object(Together, "MOST", 10**6):
                workers, found = Workers(), np.zeros(SHAPE, np.int64)
                for _ in range(2):  # they can be stopped and started again
                    workers.start()
                    workers.start()
                    self.assertEqual(len(workers.threads), team.players())
                    limit = time.monotonic() + 60
                    while workers.new.sum() < 3 * team.MOST and time.monotonic() < limit:
                        time.sleep(0.05)
                    found += workers.take()
                    workers.stop()
                    self.assertFalse(any(thread.is_alive() for thread in workers.threads))
                    found += workers.take()
                self.assertFalse(workers.take().any())
                self.assertGreaterEqual(found.sum(), 6 * team.MOST)
                self.assertEqual(found.sum() % team.MOST, 0, "a pass that was not over was counted")
                self.assertLess(surprise(found), 5)

    def test_stopped_at_once(self):
        """In the middle of a pass, or before the first one."""
        workers = Workers()
        for wait in (0, 0.01, 0.3, 1):
            workers.start()
            time.sleep(wait)
            before = time.monotonic()
            workers.stop()
            self.assertLess(time.monotonic() - before, 2)
            self.assertFalse(workers.running or any(thread.is_alive() for thread in workers.threads))
            self.assertEqual(int(workers.take().sum()) % random_battles.TEAM.MOST, 0)

    def test_workers_begin_gently(self):
        """A battle, then more and more; they go on from there when they were stopped."""
        workers = Workers(gently=True)
        packets = []
        for wanted in (1000, 100_000):
            workers.start()
            limit = time.monotonic() + 60
            while sum(packets) < wanted and time.monotonic() < limit:
                time.sleep(0.02)
                packets += [number] if (number := int(workers.take().sum())) else []
            workers.stop()
        self.assertLess(packets[0], 10)
        self.assertGreater(packets[-1], 1000 * packets[0])


class Table(unittest.TestCase):
    def test_battles_that_the_game_starts_with(self):
        rows = starting_counts()
        self.assertEqual([row[0] for row in rows], list(SCORES))
        counts = np.array(rows)[:, 1:].T
        self.assertGreaterEqual(counts.sum(), 10**14)
        self.assertLess(abs(surprise(counts)), 4)
        self.assertFalse(counts[LAW == 0].any())
        # What the chart shows is exact to a hundred thousandth of a per cent
        exact = by_steps(zip(SCORES, LAW[0] / LAW[0].sum()))
        for share, (low, value) in zip(shares(counts), exact):
            self.assertEqual(share.low, low)
            self.assertLess(abs(share.value - value), 2.5 * share.error + 1e-9)
            self.assertLess(share.error, 1e-7)

    def test_powers_of_ten(self):
        for number, text in (
            (0, "0"), (1, "1"), (-12, "−12"), (999_999, "999,999"), (10**6, "10⁶"), (1_234_567, "1.23 × 10⁶"),
            (FULL, "9.00 × 10¹⁸"), (10**13 + 10**9, "1.00 × 10¹³"), (9.999e12, "1.00 × 10¹³"),
            (0.25, "2.50 × 10⁻¹"), (-3.21e-7, "−3.21 × 10⁻⁷"), (-3 * 1e-7 / 3, "−10⁻⁷"),
        ):  # fmt: skip
            self.assertEqual(powers(number), text)
        self.assertEqual(powers(1_234_567, 2), "1.2 × 10⁶")
        axis = [powers(number * 5e11, zeros=False) for number in range(5)]
        self.assertEqual(axis, ["0", "5 × 10¹¹", "10¹²", "1.5 × 10¹²", "2 × 10¹²"])
        for value, text in (
            (0.169373, "16.9373%"), (0.01, "1.0000%"), (0.001835, "0.1835% (1.8 × 10⁻¹%)"), (0.00999, "0.9990% (1%)"),
            (7.714e-05, "0.0077% (7.7 × 10⁻³%)"), (3.406e-08, "3.4 × 10⁻⁶%"), (0, "never seen"),
        ):  # fmt: skip
            self.assertEqual(probability(value), text)

    def test_full_table(self):
        """The figures are right up to the last battle that the table can count."""
        found = figures(np.round(LAW * FULL).astype(np.int64))
        self.assertAlmostEqual(found.battles / FULL, 1, 12)
        self.assertAlmostEqual(found.won, LAW[0].sum(), 12)
        self.assertAlmostEqual(found.average, LAW[0] @ SCORES / LAW[0].sum(), 9)

    def test_figures(self):
        self.assertIsNone(figures(np.zeros(SHAPE, np.int64)))
        self.assertEqual({share.value for share in shares(np.zeros(SHAPE, np.int64))}, {0})
        counts = np.zeros(SHAPE, np.int64)
        for side, score, number in ((0, -200, 1), (0, 100, 2), (0, 300, 4), (0, 948, 1), (1, 500, 2)):
            counts[side, score - LOWEST] = number
        found = figures(counts)
        self.assertEqual((found.battles, found.won, found.average), (10, 0.8, (-200 + 200 + 1200 + 948) / 8))
        self.assertEqual((found.lowest, found.highest, found.seen), (-200, 948, 4))
        steps = {share.low: share.value for share in shares(counts) if share.value}
        self.assertEqual(steps, {-100: 1 / 8, 100: 2 / 8, 300: 4 / 8, 850: 1 / 8})


if __name__ == "__main__":
    unittest.main()
