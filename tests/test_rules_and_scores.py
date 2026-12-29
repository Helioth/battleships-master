"""The rules, the score and the course of a game."""

import json
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from battleships.game import COMPUTER, PLAYER, Game  # noqa: E402
from battleships.rules import (  # noqa: E402
    CELLS,
    Sea,
    around,
    label,
    placements,
    random_fleet,
    ship_at,
)
from battleships.scores import (  # noqa: E402
    breakdown,
    rank,
    rating,
    statistics,
    total,
)

REFERENCE = json.loads(Path(__file__).with_name("score_reference.json").read_text())


class Rules(unittest.TestCase):
    def test_number_of_placements(self):
        turned = {"Carrier": 608, "Battleship": 640, "Destroyer": 1368, "Submarine": 720, "Corvette": 760}
        fixed = {"Carrier": 304, "Battleship": 320, "Destroyer": 342, "Submarine": 360, "Corvette": 380}
        for kind in turned:
            self.assertEqual(len(placements(kind)), turned[kind])
            self.assertEqual(len(placements(kind, rotation=False)), fixed[kind])

    def test_shapes_of_the_first_version(self):
        self.assertEqual(
            sorted(label(index) for index in ship_at("Carrier", 9, 8)),
            sorted(["H9", "I9", "J9", "K9", "I10", "J10", "K10", "L10"]),
        )
        self.assertIsNone(ship_at("Battleship", 1, 5))
        self.assertIsNotNone(ship_at("Battleship", 1, 5, 1))
        self.assertEqual(ship_at("Destroyer", 9, 9, 4), ship_at("Destroyer", 9, 9))

    def test_random_fleets_are_legal_and_turned(self):
        rng, upright = random.Random(2), 0
        for _ in range(300):
            fleet = random_fleet(rng)
            Sea(fleet)
            upright += len({index % 20 for index in fleet[1]}) == 1
        self.assertTrue(100 < upright < 200)

    def test_illegal_fleets_are_refused(self):
        fleet = list(random_fleet(random.Random(3)))
        with self.assertRaises(ValueError):
            Sea(fleet[:5])
        with self.assertRaises(ValueError):
            Sea(fleet[:5] + [frozenset([0, 2])])
        corner = next(
            ship for ship in placements("Corvette")
            if not around(fleet[0]).isdisjoint(ship) and fleet[0].isdisjoint(ship)
        )  # fmt: skip
        with self.assertRaises(ValueError):
            Sea(fleet[:5] + [corner])

    def test_knowledge(self):
        sea = Sea(random_fleet(random.Random(4)))
        corvette, submarine = sorted(sea.fleet[5]), sorted(sea.fleet[4])
        for index in corvette + submarine[:1]:
            self.assertTrue(sea.receive(index))
        with self.assertRaises(ValueError):
            sea.receive(corvette[0])
        known = sea.knowledge()
        self.assertEqual(known.sunk, ((5, sea.fleet[5]),))
        self.assertEqual(known.hits, frozenset(submarine[:1]))
        self.assertEqual((sea.afloat, known.fired), (5, sea.shots))


class Score(unittest.TestCase):
    def test_same_score_as_the_turbo_pascal_version(self):
        for number, case in enumerate(REFERENCE):
            with self.subTest(case=number):
                sea = Sea(case["fleet"])
                sea.shots = set(case["shots_received"])
                parts = breakdown(sea, case["shots_fired"], len(sea.shots), case["computer_turns"])
                self.assertEqual(total(parts), case["score"])

    def test_ratings(self):
        self.assertEqual(
            [rating(n) for n in (-1, 0, 100, 320, 399, 400, 670, 900)],
            ["Dreadful", "Very poor", "Poor", "Good", "Very good", "Excellent", "Unique", "Unbelievable"],
        )


class Distribution(unittest.TestCase):
    def test_statistics(self):
        games, average, steps = statistics([-150, -100, -51, -50, 0, 49, 899, 950])
        self.assertEqual((games, average), (8, 193))
        self.assertEqual([number for _, number in steps if number], [3, 1, 2, 2])

    def test_rank(self):
        rows = [(670,), (639,), (581,)]
        self.assertEqual([rank(points, rows) for points in (1000, 670, 600, 0)], [1, 1, 3, 4])


class Course(unittest.TestCase):
    def play(self, first, seed):
        game = Game(random_fleet(random.Random(seed)), first, seed)
        rng = random.Random(seed)
        while game.winner is None:
            side = game.turn
            target = game.seas[game.enemy(side)]
            if side == COMPUTER:
                cells = game.engine.choose(game.analyse(), game.shots(side))
            else:
                left = [index for index in range(CELLS) if index not in target.shots]
                cells = rng.sample(left, game.shots(side))
            self.assertEqual(game.shots(side), 4 * game.seas[side].afloat)
            game.fire(side, cells)
        return game

    def test_starts_at_once(self):
        """The window makes the battle, and would freeze while the tables of the engine are prepared."""
        self.assertNotIn("engine", vars(Game(random_fleet(random.Random(1)))))

    def test_turns_and_end(self):
        for first in (PLAYER, COMPUTER):
            game = self.play(first, 5)
            self.assertEqual(game.winner, COMPUTER, "random shots beat the engine")
            self.assertEqual(
                game.turns[COMPUTER] - game.turns[PLAYER], 0 if first == PLAYER else 1
            )
            with self.assertRaises(ValueError):
                game.score()
            with self.assertRaises(ValueError):
                game.fire(PLAYER, [0])

    def test_wrong_volleys_are_refused(self):
        game = Game(random_fleet(random.Random(6)), PLAYER, 6)
        for cells in (range(23), range(25), [0] * 24, range(-1, 23), range(377, 401)):
            with self.assertRaises(ValueError):
                game.fire(PLAYER, cells)
        with self.assertRaises(ValueError):
            game.fire(COMPUTER, range(24))
        self.assertEqual(game.seas[COMPUTER].shots, set())

    def test_score_of_a_perfect_game(self):
        """Won at the second volley without a hit: the turns count only the computer's volleys."""
        game = Game(random_fleet(random.Random(7)), PLAYER, 7)
        enemy = [index for ship in game.seas[COMPUTER].fleet for index in sorted(ship)]
        water = [i for i in range(CELLS) if game.seas[PLAYER].ship_on(i) is None]
        game.fire(PLAYER, enemy[:24])
        game.fire(COMPUTER, water[: game.shots(COMPUTER)])
        others = [i for i in range(CELLS) if i not in enemy]
        game.fire(PLAYER, enemy[24:] + others[:22])
        self.assertEqual(game.winner, PLAYER)
        self.assertEqual(
            game.points(), 40 + 260 + 130 + 130 + (48 - len(game.seas[PLAYER].shots)) - 3 + 100
        )


if __name__ == "__main__":
    unittest.main()
