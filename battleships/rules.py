"""The rules of the game: the sea, the ships and the way they may be placed.

A sea is 20 x 20 cells. A cell is a number: ``y * 20 + x``, both from 0 to 19.
Six ships are hidden in each sea and two ships never touch, not even by a corner.
"""

import random
from dataclasses import dataclass

SIZE = 20
CELLS = SIZE * SIZE
SHOTS_PER_SHIP = 4

# Same shapes as in the Turbo Pascal version, as (x, y) around the centre of the ship.
SHAPES = {
    "Carrier": ((-2, 0), (-1, 0), (0, 0), (1, 0), (-1, 1), (0, 1), (1, 1), (2, 1)),
    "Battleship": ((-2, 0), (-1, 0), (0, 0), (1, 0), (2, 0)),
    "Destroyer": ((0, -1), (-1, 0), (0, 0), (1, 0)),
    "Submarine": ((-1, 0), (0, 0), (1, 0)),
    "Corvette": ((0, 0), (1, 0)),
}
FLEET = ("Carrier", "Battleship", "Destroyer", "Destroyer", "Submarine", "Corvette")
SHIP_CELLS = tuple(len(SHAPES[kind]) for kind in FLEET)


def cell(x, y):
    return y * SIZE + x


def position(index):
    """The (x, y) of a cell."""
    return index % SIZE, index // SIZE


def label(index):
    """Name of a cell as written around the sea: A1 is the top left corner."""
    x, y = position(index)
    return f"{'ABCDEFGHIJKLMNOPQRST'[x]}{y + 1}"


def rotated(kind, turns):
    """The shape after a number of quarter turns clockwise."""
    shape = SHAPES[kind]
    for _ in range(turns % 4):
        shape = tuple((-y, x) for x, y in shape)
    return shape


def ship_at(kind, x, y, turns=0):
    """Cells of a ship centred on (x, y), or None if a part of it is outside the sea."""
    cells = []
    for dx, dy in rotated(kind, turns):
        if not (0 <= x + dx < SIZE and 0 <= y + dy < SIZE):
            return None
        cells.append(cell(x + dx, y + dy))
    return frozenset(cells)


def around(cells):
    """The cells given and all those that touch them, corners included."""
    result = set()
    for index in cells:
        x, y = position(index)
        for ny in range(max(0, y - 1), min(SIZE, y + 2)):
            for nx in range(max(0, x - 1), min(SIZE, x + 2)):
                result.add(cell(nx, ny))
    return frozenset(result)


_placements = {}


def placements(kind, rotation=True):
    """Every different way to place a ship alone in the sea."""
    key = kind, rotation
    if key not in _placements:
        found = {}
        for turns in range(4 if rotation else 1):
            for y in range(SIZE):
                for x in range(SIZE):
                    cells = ship_at(kind, x, y, turns)
                    if cells is not None:
                        found.setdefault(cells)
        _placements[key] = tuple(found)
    return _placements[key]


def random_fleet(rng=random, rotation=True):
    """A legal fleet; every legal fleet has the same chance to be drawn."""
    choices = [placements(kind, rotation) for kind in FLEET]
    while True:
        fleet = []
        forbidden = set()
        for choice in choices:
            ship = rng.choice(choice)
            if not forbidden.isdisjoint(ship):
                break
            fleet.append(ship)
            forbidden |= around(ship)
        else:
            return tuple(fleet)


@dataclass(frozen=True)
class Knowledge:
    """What a player is allowed to know about the enemy sea. The shot engine sees nothing else."""

    misses: frozenset = frozenset()
    hits: frozenset = frozenset()  # hit, and the ship is still afloat
    sunk: tuple = ()  # (number of the ship in FLEET, its cells)

    @property
    def fired(self):
        cells = set(self.misses | self.hits)
        for _, ship in self.sunk:
            cells |= ship
        return cells


class Sea:
    """The sea of one player: a fleet and the shots received."""

    def __init__(self, fleet):
        self.fleet = tuple(frozenset(ship) for ship in fleet)
        if len(self.fleet) != len(FLEET):
            raise ValueError("a fleet has six ships")
        forbidden = set()
        for kind, ship in zip(FLEET, self.fleet):
            if ship not in placements(kind):
                raise ValueError(f"not a {kind.lower()} inside the sea")
            if not forbidden.isdisjoint(ship):
                raise ValueError("two ships touch each other")
            forbidden |= around(ship)
        self.shots = set()

    def is_sunk(self, number):
        return self.fleet[number] <= self.shots

    @property
    def afloat(self):
        return sum(not self.is_sunk(number) for number in range(len(self.fleet)))

    def ship_on(self, index):
        for number, ship in enumerate(self.fleet):
            if index in ship:
                return number
        return None

    def receive(self, index):
        """Takes one shot and tells whether a ship was hit."""
        if index in self.shots or not 0 <= index < CELLS:
            raise ValueError("this cell cannot be fired at")
        self.shots.add(index)
        return self.ship_on(index) is not None

    def knowledge(self):
        occupied = frozenset().union(*self.fleet)
        sunk = tuple(
            (number, ship) for number, ship in enumerate(self.fleet) if self.is_sunk(number)
        )
        gone = frozenset().union(*(ship for _, ship in sunk))
        return Knowledge(
            misses=frozenset(self.shots - occupied),
            hits=frozenset((self.shots & occupied) - gone),
            sunk=sunk,
        )
