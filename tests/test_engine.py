"""The probabilities, against a plain enumeration written apart, and the choice of the shots."""

import random
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from battleships.engine import Engine, Tuning, _attraction, balanced_fleet, hidden_fleet  # noqa: E402
from battleships.rules import (  # noqa: E402
    CELLS,
    FLEET,
    Knowledge,
    Sea,
    around,
    cell,
    placements,
    random_fleet,
    ship_at,
)


def enumerate_fleets(knowledge, styles=None):
    """Every fleet that agrees with the shots, one by one, straight from the rules.

    With styles, each fleet weighs what they give it; their probabilities are returned too.
    """
    numbers = Engine(0).tables.number

    def factor(ship):
        return styles.factor[:, numbers[ship]] if styles else np.ones(1)

    def apart(ships):
        """1 for each style that accepts the distance between these ships, 0 for the others."""
        if not styles or len(ships) < 2:
            return 1
        gap = min(
            max(abs(a % 20 - b % 20), abs(a // 20 - b // 20)) - 1
            for number, one in enumerate(ships) for other in ships[:number] for a in one for b in other
        )  # fmt: skip
        return styles.room < gap

    sunk = dict(knowledge.sunk)
    belief = styles.prior / styles.total if styles else np.ones(1)
    for ship in sunk.values():
        belief = belief * factor(ship)
    afloat = [number for number in range(len(FLEET)) if number not in sunk]
    banned = set(knowledge.misses).union(*(around(ship) for ship in sunk.values()))
    places = [
        [
            (ship, around(ship), factor(ship))
            for ship in placements(FLEET[number])
            if banned.isdisjoint(ship) and not ship <= knowledge.hits
        ]
        for number in afloat
    ]
    seen, count, total = np.zeros(CELLS), 0, np.zeros(len(belief))

    def go(step, used, near, weight, ships):
        nonlocal count, total
        if step == len(places):
            if knowledge.hits <= used:
                count += 1
                weight = weight * apart(ships)
                total += weight
                seen[list(used)] += weight.sum()
            return
        for ship, halo, more in places[step]:
            if near.isdisjoint(ship):
                go(step + 1, used | ship, near | halo, weight * more, [*ships, ship])

    go(0, frozenset(), frozenset(), belief, list(sunk.values()))
    twins = [FLEET[number] for number in afloat].count("Destroyer") == 2
    return seen / total.sum(), count / (2 if twins else 1), total / total.sum()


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
                expected, count, _ = enumerate_fleets(knowledge)
                analysis = Engine(0, Tuning(fleets=3_000_000)).analyse(knowledge)
                self.assertTrue(analysis.exact)
                self.assertAlmostEqual(analysis.count, count)
                np.testing.assert_allclose(analysis.probability, expected, atol=1e-9)

    def test_sample_is_not_biased(self):
        for ships, seed, shots in self.CASES[2:]:
            with self.subTest(ships=ships):
                knowledge = positions(ships, seed, shots).knowledge()
                expected, count, _ = enumerate_fleets(knowledge)
                runs = [Engine(n, Tuning(fleets=60)).analyse(knowledge) for n in range(60)]
                mean = np.mean([run.probability for run in runs], axis=0)
                np.testing.assert_allclose(mean, expected, atol=0.03)
                average = np.mean([run.count for run in runs])
                self.assertAlmostEqual(average / count, 1, delta=0.08)

    def test_habits_when_all_fleets_are_listed(self):
        for ships, seed, shots in self.CASES:
            with self.subTest(ships=ships):
                knowledge = positions(ships, seed, shots).knowledge()
                engine = Engine(0, Tuning(fleets=3_000_000, habits=True))
                expected, count, styles = enumerate_fleets(knowledge, engine.styles)
                analysis = engine.analyse(knowledge)
                self.assertTrue(analysis.exact)
                self.assertAlmostEqual(analysis.count, count)
                np.testing.assert_allclose(analysis.probability, expected, atol=1e-9)
                np.testing.assert_allclose([share for _, share in analysis.habits], styles, atol=1e-9)

    def test_sample_with_habits_is_not_biased(self):
        for ships, seed, shots in (self.CASES[1], self.CASES[2], self.CASES[5]):
            with self.subTest(ships=ships):
                knowledge = positions(ships, seed, shots).knowledge()
                expected, count, styles = enumerate_fleets(knowledge, Engine(0, Tuning(habits=True)).styles)
                runs = [Engine(n, Tuning(fleets=200, habits=True)).analyse(knowledge) for n in range(40)]
                self.assertFalse(any(run.exact for run in runs))
                np.testing.assert_allclose(np.mean([run.probability for run in runs], axis=0), expected, atol=0.03)
                found = np.mean([[share for _, share in run.habits] for run in runs], axis=0)
                np.testing.assert_allclose(found, styles, atol=0.03)
                self.assertAlmostEqual(np.mean([run.count for run in runs]) / count, 1, delta=0.08)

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
            guess = Tuning(fleets=1000, habits=True)
            self.assertEqual(
                Engine(7, guess).volley(first.knowledge(), 24), Engine(7, guess).volley(second.knowledge(), 24)
            )
            found += 1


class Habits(unittest.TestCase):
    EDGES = ((2, 0, 0), (0, 9, 1), (10, 19, 0), (4, 19, 0), (19, 5, 1), (18, 19, 0))  # x, y, quarter turns

    def after(self, places, sunk):
        """What is thought once the first ships are sunk, with some water around the middle."""
        sea = Sea([ship_at(kind, *place) for kind, place in zip(FLEET, places)])
        sea.shots |= {cell(x, y) for x in range(5, 16, 5) for y in range(5, 16, 5)}
        for ship in sea.fleet[:sunk]:
            sea.shots |= ship
        knowledge = sea.knowledge()
        return [Engine(1, Tuning(fleets=2000, habits=habits)).analyse(knowledge) for habits in (False, True)]

    def test_edges_are_guessed(self):
        border = [index for index in range(CELLS) if {0, 19} & {*divmod(index, 20)}]
        before, after = self.after(self.EDGES, 4)
        self.assertEqual((before.habits, before.suspicion), ((), None))
        self.assertEqual(after.suspicion[0], "near the edges")
        self.assertGreater(after.probability[border].sum(), 1.5 * before.probability[border].sum())

    def test_ships_well_apart_are_guessed(self):
        places = ((3, 3, 0), (15, 3, 0), (3, 10, 0), (10, 9, 0), (17, 10, 0), (10, 16, 0))
        before, after = self.after(places, 4)
        close = sorted(set().union(*(around(around(ship_at(kind, *place))) for kind, place in zip(FLEET[:4], places))))
        self.assertGreater(sum(share for name, share in after.habits if name == "well apart"), 0.15)
        self.assertLess(after.probability[close].sum(), before.probability[close].sum())

    def test_nothing_is_suspected_at_first(self):
        analysis = Engine(1, Tuning(fleets=2000, habits=True)).analyse(Knowledge())
        self.assertIsNone(analysis.suspicion)
        self.assertAlmostEqual(dict(analysis.habits)["at random"], 0.5, delta=0.05)
        self.assertAlmostEqual(sum(share for _, share in analysis.habits), 1)

    def test_every_habit_leaves_room_for_a_fleet(self):
        styles = Engine(1, Tuning(habits=True)).styles
        self.assertEqual(len(styles.names), 27)
        self.assertAlmostEqual(styles.prior.sum(), 1)
        self.assertTrue((styles.total > 0).all())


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

    def test_balanced_fleet(self):
        """Each place is drawn as often as its weight says, and the whole sea is used."""
        self.assertEqual(sorted(set(_attraction(FLEET[0]))), [1, 3, 4])
        fleets = [balanced_fleet(random.Random(seed)) for seed in range(600)]
        for fleet in fleets:
            Sea(fleet)
        self.assertEqual(len(set(fleets)), 600)
        self.assertEqual(len({index for fleet in fleets for ship in fleet for index in ship}), CELLS)
        for number, kind in enumerate(FLEET):
            places, weights = placements(kind), _attraction(kind)
            expected = sum(weight for weight in weights if weight > 1) / sum(weights)
            found = sum(weights[places.index(fleet[number])] > 1 for fleet in fleets) / len(fleets)
            self.assertAlmostEqual(found, expected, delta=0.1)  # a little more: ships at the edge leave more room


class Games(unittest.TestCase):
    def finish(self, seeds):
        for seed in seeds:
            sea, volleys = Sea(random_fleet(random.Random(seed))), 0
            engine = Engine(seed, Tuning(habits=seed % 2 == 0))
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
