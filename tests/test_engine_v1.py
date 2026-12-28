"""Engine 1.22: the same volleys as the original program, then ships that are turned.

engine_v1_reference.json holds whole games of the original Turbo Pascal source, compiled with
Free Pascal and the random numbers of Turbo Pascal 7. In the last four, none of its rules left
a cell to fire at: the original would never have stopped, and it was completed in the same way.
"""

import json
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from battleships.engine_v1 import EngineV1  # noqa: E402
from battleships.game import COMPUTER, PLAYER, Game  # noqa: E402
from battleships.rules import CELLS, FLEET, Sea, placements, random_fleet  # noqa: E402

REFERENCE = json.loads(Path(__file__).with_name("engine_v1_reference.json").read_text())


class Original(unittest.TestCase):
    def test_same_volleys_as_the_original(self):
        self.assertEqual(len(REFERENCE), 24)
        for game in REFERENCE:
            sea, engine = Sea(game["fleet"]), EngineV1(game["seed"], sides=1)
            for number, volley in enumerate(game["volleys"], 1):
                with self.subTest(seed=game["seed"], volley=number):
                    self.assertEqual(engine.volley(sea.knowledge(), len(volley)), volley)
                for index in volley:
                    sea.receive(index)
            self.assertEqual(sea.afloat, 0)


class TurnedShips(unittest.TestCase):
    def test_whole_games_end(self):
        for seed in range(12):
            rng = random.Random(seed)
            game = Game(random_fleet(rng), COMPUTER, seed, "1.22")
            while game.winner is None:
                if game.turn == COMPUTER:
                    volley = game.engine.choose(game.analyse(), game.shots(COMPUTER))
                else:
                    left = sorted(set(range(CELLS)) - game.seas[COMPUTER].shots)
                    volley = rng.sample(left, game.shots(PLAYER))
                game.fire(game.turn, volley)
            self.assertEqual(game.winner, COMPUTER)
            self.assertLess(game.turns[COMPUTER], 20)

    def test_it_only_knows_what_it_is_told(self):
        """Two fleets that gave the same answers receive the same volley."""
        first = random_fleet(random.Random(5))
        moved = next(
            ship
            for ship in placements(FLEET[5])
            if ship != first[5] and self._legal((*first[:5], ship))
        )
        volleys = []
        for fleet in (first, (*first[:5], moved)):
            sea, engine = Sea(fleet), EngineV1(3)
            for index in sorted(set(range(0, CELLS, 7)) - first[5] - moved):
                sea.receive(index)
            volleys.append(engine.volley(sea.knowledge(), 24))
        self.assertEqual(*volleys)

    @staticmethod
    def _legal(fleet):
        try:
            return bool(Sea(fleet))
        except ValueError:
            return False

    def test_every_ship_is_known_from_a_side(self):
        """One of the four sides shows each ship as the engine knows it."""
        for kind in dict.fromkeys(FLEET):
            for ship in random.Random(kind).sample(placements(kind), 12):
                fits = [
                    look._fits(ship - {min(ship)}, Sea(random_fleet(random.Random(1))).knowledge())
                    for look in EngineV1(1).looks
                ]
                self.assertTrue(any(fits), (kind, sorted(ship)))


if __name__ == "__main__":
    unittest.main()
