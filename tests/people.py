"""Does the computer guess the habits of people? Shots that it needs against several ways to place a fleet.

    python3 tests/people.py [fleets of each kind, 200 by default]

The people below are written apart from the habits that the engine supposes (battleships/habits.py):
some are close to them, others are not among them at all.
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
from battleships.rules import FLEET, SIZE, Sea, around, placements, random_fleet  # noqa: E402


def middle(ship):
    return (sum(index % SIZE for index in ship) / len(ship), sum(index // SIZE for index in ship) / len(ship))


def room(ship):
    """Free cells between a ship and the left, right, top and bottom edges."""
    x, y = [index % SIZE for index in ship], [index // SIZE for index in ship]
    return min(x), SIZE - 1 - max(x), min(y), SIZE - 1 - max(y)


def placed(rng, wishes):
    """A fleet whose ship number n is drawn with the weights wishes[n](ship)."""
    choices = [placements(kind) for kind in FLEET]
    weights = [[wish(ship) for ship in choice] for wish, choice in zip(wishes, choices)]
    while True:
        fleet, near = [], set()
        for choice, weight in zip(choices, weights):
            (ship,) = rng.choices(choice, weight)
            if not near.isdisjoint(ship):
                break
            fleet.append(ship)
            near |= around(ship)
        else:
            return tuple(fleet)


def mostly(rng, wish, others=1):
    """The same wish for all the ships but a few, placed anywhere."""
    free = set(rng.sample(range(len(FLEET)), others))
    return placed(rng, [(lambda ship: 1) if number in free else wish for number in range(len(FLEET))])


def edges(rng):
    return mostly(rng, lambda ship: {0: 1, 1: 0.4}.get(min(room(ship)), 0))


def one_side(rng):
    side = rng.randrange(4)
    return mostly(rng, lambda ship: {0: 1, 1: 0.6, 2: 0.3}.get(room(ship)[side], 0))


def one_part(rng):
    """A rectangle of 11 x 13 cells, anywhere."""
    width, height = rng.choice(((11, 13), (13, 11)))
    x, y = rng.randint(0, SIZE - width), rng.randint(0, SIZE - height)
    lowest = (x, SIZE - x - width, y, SIZE - y - height)
    return placed(rng, [lambda ship: all(map(int.__ge__, room(ship), lowest))] * len(FLEET))


def around_the_middle(rng):
    return placed(rng, [lambda ship: math.exp(-(math.dist(middle(ship), (9.5, 9.5)) ** 2) / 30)] * len(FLEET))


def never_the_edge(rng):
    return placed(rng, [lambda ship: min(room(ship)) >= 2] * len(FLEET))


def same_direction(rng):
    turned = rng.random() < 0.5

    def wish(ship):
        left, right, top, bottom = room(ship)
        return (left + right > top + bottom) == turned

    return mostly(rng, wish)


def diagonal(rng):
    way = rng.choice((1, -1))
    return placed(
        rng, [lambda ship: abs((middle(ship)[0] - 9.5) * way - (middle(ship)[1] - 9.5)) < 3.5] * len(FLEET)
    )


def well_apart(rng):
    """Not too close to each other: what people often take for chance."""

    def closest(fleet):
        return min(math.dist(middle(a), middle(b)) for a in fleet for b in fleet if a is not b)

    return max((random_fleet(rng) for _ in range(30)), key=closest)


PEOPLE = {
    "at random": random_fleet,
    "like the computer": balanced_fleet,
    "like engine 2.1": hidden_fleet,
    "on the edges": edges,
    "along one side": one_side,
    "in one part of the sea": one_part,
    "around the middle": around_the_middle,
    "never near an edge": never_the_edge,
    "ships in the same direction": same_direction,
    "along a diagonal": diagonal,
    "well apart": well_apart,
}


def shots(fleet, seed, tuning):
    """Shots received, 24 per turn, until the last ship is sunk."""
    sea, engine = Sea(fleet), Engine(seed, tuning)
    while True:
        for index in engine.volley(sea.knowledge(), 24):
            sea.receive(index)
            if not sea.afloat:
                return len(sea.shots)


# A smaller sample is as good, and faster.
WITHOUT, WITH = (Tuning(fleets=1000, sweeps=1, habits=habits) for habits in (False, True))


def compare(task):
    kind, seed = task
    fleet = PEOPLE[kind](random.Random(f"{kind} {seed}"))
    return [shots(fleet, seed, tuning) for tuning in (WITHOUT, WITH)]


def main():
    fleets = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    print(f"{'':28} without   with habits   difference")
    with Pool(max(1, (os.cpu_count() or 2) // 2)) as pool:
        for kind in PEOPLE:
            pairs = pool.map(compare, [(kind, seed) for seed in range(fleets)], chunksize=4)
            before, after = (sum(column) / fleets for column in zip(*pairs))
            gaps = [new - old for old, new in pairs]
            mean = sum(gaps) / fleets
            error = math.sqrt(sum((gap - mean) ** 2 for gap in gaps) / fleets / fleets)
            print(f"{kind:28} {before:6.1f} {after:10.1f} {mean:+12.1f} ± {error:.1f}  ({mean / before:+.0%})", flush=True)


if __name__ == "__main__":
    main()
