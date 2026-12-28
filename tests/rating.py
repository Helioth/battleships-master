"""Rating of the computer, by games against opponents that never change.

    python3 tests/rating.py [pairs of games against each opponent, 300 by default] [--never-turned]

docs/ENGINE.md explains the scale. With ``--never-turned``, the rules are those of versions 1.x.
"""

import math
import os
import random
import sys
from multiprocessing import Pool
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from battleships.engine import Engine, Tuning, balanced_fleet, hidden_fleet  # noqa: E402
from battleships.engine_v1 import EngineV1  # noqa: E402
from battleships.rules import CELLS, SHOTS_PER_SHIP, SIZE, Sea, around, random_fleet  # noqa: E402


class Simple:
    """Fires beside its hits, then at random, but never beside a ship that it has sunk."""

    def __init__(self, seed):
        self.rng = random.Random(seed)

    def volley(self, knowledge, shots):
        free = set(range(CELLS)) - knowledge.fired
        beside = {
            index
            for index in free
            for hit in knowledge.hits
            if abs(index % SIZE - hit % SIZE) + abs(index // SIZE - hit // SIZE) == 1
        }
        useless = {index for _, ship in knowledge.sunk for index in around(ship)}
        order = sorted(free)
        self.rng.shuffle(order)
        order.sort(key=lambda index: (index not in beside, index in useless))
        return order[:shots]


# Fires at the highest probabilities, one by one. A smaller sample is as good, and faster.
HIGHEST = Tuning(fleets=1000, sweeps=1, discovery=0, sinking=0)
# Each player is made from a number for its draws and from the rules: ships turned or not.
PLAYERS = {
    "engine": lambda seed, turned: Engine(seed, Tuning(habits=True), turned),
    "engine, ships at random": lambda seed, turned: Engine(seed, Tuning(habits=True), turned),
    "2.0": lambda seed, turned: Engine(seed, rotation=turned),
    "1.22": lambda seed, turned: EngineV1(seed, sides=4 if turned else 1),
    "highest": lambda seed, turned: Engine(seed, HIGHEST, rotation=turned),
    "simple": lambda seed, _turned: Simple(seed),
}
# How they hide their ships when they can be turned: at random for the others
HIDING = {"engine": balanced_fleet, "2.0": hidden_fleet}
# Ratings of the opponents that never change, with ships turned or not
RATINGS = {True: {"1.22": 950, "simple": 795}, False: {"1.22": 1000, "simple": 795}}


def pair(task):
    """Two games on the same fleets, each player having each fleet and starting once.

    The engine only hides its ships its own way when they can be turned: versions 1.x had other rules.
    """
    seed, names, turned = task
    rng = random.Random(seed)
    fleets = [random_fleet(rng, turned) for _ in range(2)]
    won = 0
    for swapped in (0, 1):
        order = names[::-1] if swapped else names
        seas = [Sea(fleet) for fleet in fleets]
        for side, name in enumerate(order):
            if turned and name in HIDING:
                seas[side] = Sea(HIDING[name](rng))
        players = [
            PLAYERS[name](4 * seed + 2 * swapped + side, turned)
            for side, name in enumerate(order)
        ]
        side = 0
        while True:
            target = seas[1 - side]
            shots = min(SHOTS_PER_SHIP * seas[side].afloat, CELLS - len(target.shots))
            volley = players[side].volley(target.knowledge(), shots)
            assert len(set(volley)) == shots
            for index in volley:
                target.receive(index)
            if not target.afloat:
                break
            side = 1 - side
        won += order[side] == names[0]
    return won


def share(wins):
    """Share of the games won, and its standard error: the two games of a pair are not independent."""
    mean = sum(wins) / len(wins) / 2
    spread = sum((won / 2 - mean) ** 2 for won in wins) / len(wins)
    return mean, math.sqrt(spread / len(wins))


def expected(gap):
    """Share of the games won by the player whose rating is higher by this gap."""
    return 1 / (1 + 10 ** (-gap / 400))


def rating(results):
    """The rating that explains best {rating of the opponent: share won}, with as many games each."""
    low, high = -4000, 4000
    while high - low > 0.01:
        middle = (low + high) / 2
        if sum(expected(middle - other) for other in results) < sum(results.values()):
            low = middle
        else:
            high = middle
    return low


def main():
    numbers = [int(argument) for argument in sys.argv[1:] if argument.isdigit()]
    pairs, turned = numbers[0] if numbers else 300, "--never-turned" not in sys.argv
    results, errors, slope = {}, 0, 0
    with Pool(max(1, (os.cpu_count() or 2) // 2)) as pool:
        for name, value in RATINGS[turned].items():
            tasks = [(seed, ("engine", name), turned) for seed in range(pairs)]
            wins = pool.map(pair, tasks, chunksize=2)
            results[value], error = share(wins)
            errors += error**2
            print(f"against {name} ({value}): {results[value]:.1%} ± {error:.1%} won", flush=True)
    found = rating(results)
    for value in results:
        chance = expected(found - value)
        slope += chance * (1 - chance) * math.log(10) / 400
    print(f"rating {found:.0f} ± {math.sqrt(errors) / slope:.0f}")


if __name__ == "__main__":
    main()
