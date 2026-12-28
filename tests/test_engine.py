"""The probabilities, against a plain enumeration written apart, and the choice of the shots."""

import random
import sys
import unittest
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from battleships.engine import Engine, Tuning, hidden_fleet  # noqa: E402
from battleships.rules import (  # noqa: E402
    CELLS,
    FLEET,
    Knowledge,
    Sea,
    around,
    cell,
    placements,
    random_fleet,
)


def enumerate_fleets(knowledge):
    """Every fleet that agrees with the shots, one by one, straight from the rules."""
    sunk = dict(knowledge.sunk)
    afloat = [number for number in range(len(FLEET)) if number not in sunk]
    banned = set(knowledge.misses).union(*(around(ship) for ship in sunk.values()))
    places = [
        [
            (ship, around(ship))
            for ship in placements(FLEET[number])
            if banned.isdisjoint(ship) and not ship <= knowledge.hits
        ]
        for number in afloat
    ]
    seen, count = Counter(), 0

    def go(step, used, near):
        nonlocal count
        if step == len(places):
            if knowledge.hits <= used:
                count += 1
                seen.update(used)
            return
        for ship, halo in places[step]:
            if near.isdisjoint(ship):
                go(step + 1, used | ship, near | halo)

    go(0, frozenset(), frozenset())
    twins = [FLEET[number] for number in afloat].count("Destroyer") == 2
    return np.array([seen[index] / count for index in range(CELLS)]), count / (2 if twins else 1)


def positions(ships_left, seed, shots):
    """A state of play with few ships afloat: some water, some hits."""
    rng = random.Random(seed)
    sea = Sea(random_fleet(rng))
    for number in range(len(FLEET)):
        if number not in ships_left:
            sea.shots |= sea.fleet[number]
    for number in ships_left:
        if rng.random() < 0.7:
            sea.shots |= set(rng.sample(sorted(sea.fleet[number]), 1))
    body = set().union(*sea.fleet)
    water = [index for index in range(CELLS) if index not in body]
    sea.shots |= set(rng.sample(water, shots))
    return sea


class Probabilities(unittest.TestCase):
    CASES = (
        ((0,), 1, 60), ((5,), 2, 120), ((4, 5), 3, 200), ((2, 3), 4, 220),
        ((1, 2), 5, 180), ((2, 3, 5), 6, 285), ((0, 4, 5), 7, 280), ((1, 2, 3), 8, 280),
    )  # fmt: skip

    def test_exact_when_all_fleets_are_listed(self):
        for ships, seed, shots in self.CASES:
            with self.subTest(ships=ships):
                knowledge = positions(ships, seed, shots).knowledge()
                expected, count = enumerate_fleets(knowledge)
                analysis = Engine(0, Tuning(fleets=3_000_000)).analyse(knowledge)
                self.assertTrue(analysis.exact)
                self.assertAlmostEqual(analysis.count, count)
                np.testing.assert_allclose(analysis.probability, expected, atol=1e-9)

    def test_sample_is_not_biased(self):
        for ships, seed, shots in self.CASES[2:]:
            with self.subTest(ships=ships):
                knowledge = positions(ships, seed, shots).knowledge()
                expected, count = enumerate_fleets(knowledge)
                runs = [Engine(n, Tuning(fleets=60)).analyse(knowledge) for n in range(60)]
                mean = np.mean([run.probability for run in runs], axis=0)
                np.testing.assert_allclose(mean, expected, atol=0.03)
                average = np.mean([run.count for run in runs])
                self.assertAlmostEqual(average / count, 1, delta=0.08)

    def test_first_volley_follows_the_symmetries_of_the_sea(self):
        analysis = Engine(3).analyse(Knowledge())
        sea = analysis.probability.reshape(20, 20)
        self.assertAlmostEqual(sea.sum(), 26, places=6)
        # The carrier exists in one hand only: half a turn changes nothing, a mirror would.
        np.testing.assert_allclose(sea, sea[::-1, ::-1], atol=0.004)

    def test_impossible_shots_are_refused(self):
        everywhere = frozenset(range(CELLS))
        with self.assertRaises(ValueError):
            Engine(0).analyse(Knowledge(misses=everywhere))


class Volleys(unittest.TestCase):
    def test_shots_are_different_and_new(self):
        sea = positions((0, 1, 2, 3, 4, 5), 11, 100)
        for shots in (24, 8, 4):
            volley = Engine(5).volley(sea.knowledge(), shots)
            self.assertEqual(len(set(volley)), shots)
            self.assertTrue(sea.shots.isdisjoint(volley))

    def test_all_the_sea_can_be_fired_at(self):
        sea = positions((5,), 12, 200)
        left = CELLS - len(sea.shots)
        self.assertEqual(len(Engine(5).volley(sea.knowledge(), 999)), left)

    def test_certain_ship_is_finished(self):
        """Three hits in a row and water at one end: four cells of the battleship are known."""
        row = [cell(x, 10) for x in range(5, 8)]
        others = (0, 2, 3, 4, 5)
        fleet = random_fleet(random.Random(1))
        while not around(cell(x, 10) for x in range(3, 13)).isdisjoint(
            set().union(*(fleet[number] for number in others))
        ):
            fleet = random_fleet(random.Random(random.random()))
        knowledge = Knowledge(
            misses=frozenset([cell(4, 10)]),
            hits=frozenset(row),
            sunk=tuple((number, fleet[number]) for number in others),
        )
        self.assertEqual(set(Engine(0).volley(knowledge, 2)), {cell(8, 10), cell(9, 10)})

    def test_only_the_rules_information_is_used(self):
        """Two different fleets that gave the same answers so far receive the same volley."""
        rng, found = random.Random(8), 0
        while found < 3:
            first, second = Sea(random_fleet(rng)), Sea(random_fleet(rng))
            bodies = set().union(*first.fleet, *second.fleet)
            water = [index for index in range(CELLS) if index not in bodies]
            for index in rng.sample(water, 48):
                first.receive(index)
                second.receive(index)
            self.assertEqual(first.knowledge(), second.knowledge())
            self.assertEqual(
                Engine(7).volley(first.knowledge(), 24), Engine(7).volley(second.knowledge(), 24)
            )
            found += 1


class OwnShips(unittest.TestCase):
    def test_hidden_fleet(self):
        fleets = [hidden_fleet(random.Random(seed)) for seed in range(150)]
        for fleet in fleets:
            Sea(fleet)  # refuses an illegal fleet
        self.assertEqual(len(set(fleets)), 150)
        used = {index for fleet in fleets for ship in fleet for index in ship}
        self.assertGreater(len(used), 390, "a player must not learn where it never is")

        def on_the_edge(fleet):
            return sum(any({0, 19} & {*divmod(index, 20)} for index in ship) for ship in fleet)

        usual = [random_fleet(random.Random(seed)) for seed in range(150)]
        self.assertGreater(sum(map(on_the_edge, fleets)), 1.5 * sum(map(on_the_edge, usual)))


class Games(unittest.TestCase):
    def finish(self, seeds):
        for seed in seeds:
            sea, engine, volleys = Sea(random_fleet(random.Random(seed))), Engine(seed), 0
            while sea.afloat:
                for index in engine.volley(sea.knowledge(), 24):
                    sea.receive(index)
                volleys += 1
            self.assertLessEqual(volleys, 14)

    def test_whole_games_end(self):
        self.finish(range(6))

    def test_other_games_end(self):
        self.finish(range(6, 12))


if __name__ == "__main__":
    unittest.main()
