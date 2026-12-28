"""The shots of engine 1.22, from the Turbo Pascal version of 1997.

The rules are those of the original source, translated line by line: tests/test_engine_v1.py
compares its volleys with those of the original program. Three things only were needed:

- the original read outside its tables: here these tables lie side by side as they did in its
  memory, so that the same cells are read;
- it never stopped when none of its rules left a cell to fire at: a free cell is then drawn;
- it only knows ships that are never turned. It is not changed for the others: it looks at the
  sea from its four sides (``_Look``), and each ship is as it expects from one of them. The
  targets that it finds from the four sides are fired at in turn. A wounded ship is only shown
  to it from the sides where it may be one of the ships that it knows.
"""

import random
from dataclasses import dataclass
from functools import lru_cache

from .rules import FLEET, SIZE, around, cell, placements

MARGIN = 100  # cells read outside a table, on each side
FREE_SHOTS = 5000  # after so many refusals, the cells beside the left and right edges are allowed
LAST_RESORT = 30000


class _Random:
    """The numbers of Turbo Pascal 7."""

    def __init__(self, seed):
        self.state = seed & 0xFFFFFFFF

    def below(self, limit):
        self.state = (self.state * 0x08088405 + 1) & 0xFFFFFFFF
        return self.state * limit >> 32


@lru_cache(maxsize=None)
def _side(number):
    """For each place of the tables (column by column), the cell of the sea seen from this side."""
    cells = []
    for x in range(SIZE):
        for y in range(SIZE):
            a, b = x, y
            for _ in range(number):
                a, b = SIZE - 1 - b, a
            cells.append(cell(a, b))
    return tuple(cells)


@lru_cache(maxsize=None)
def _known(number, kind):
    """The ships of this kind that the engine knows, when it looks from this side."""
    side = _side(number)
    return tuple(
        frozenset(side[index % SIZE * SIZE + index // SIZE] for index in ship)
        for ship in placements(kind, False)
    )


@dataclass(frozen=True)
class Seen:
    """What the engine knows. It has no probability to show."""

    knowledge: object
    chances: None = None
    suspicion: None = None


class EngineV1:
    def __init__(self, seed=None, sides=4):
        if seed is None:
            seed = random.getrandbits(32)
        self.random = _Random(seed)
        self.turn = 0
        self.looks = [_Look(number, self.random) for number in range(sides)]

    def analyse(self, knowledge):
        return Seen(knowledge)

    def volley(self, knowledge, shots):
        return self.choose(self.analyse(knowledge), shots)

    def choose(self, seen, shots):
        """The cells to fire at together."""
        self.turn += 1
        knowledge = seen.knowledge
        groups = _groups(knowledge.hits) if len(self.looks) > 1 else None
        for look in self.looks:
            look.open_eyes(knowledge, groups, self.turn)
        targets = []
        for rank in range(max(len(look.targets) for look in self.looks)):
            targets += [
                (look, look.targets[rank]) for look in self.looks if rank < len(look.targets)
            ]
        targets.reverse()
        fired = set(knowledge.fired)
        volley = []
        tries = 0
        while len(volley) < shots:
            tries += 1
            if tries > LAST_RESORT:
                x, y = self.random.below(SIZE), self.random.below(SIZE)
                look, place = self.looks[0], x * SIZE + y
                allowed = True
            else:
                if self.turn > 1 and targets:
                    look, place = targets.pop()
                else:
                    look = self.looks[tries % len(self.looks)]
                    place = look.search(len(fired), volley)
                allowed = place is not None and not look.refused[place]
                if not allowed and place is not None and tries >= FREE_SHOTS:
                    allowed = not look.always_refused[place]
            if allowed and look.side[place] not in fired:
                fired.add(look.side[place])
                volley.append(look.side[place])
        return volley


def _groups(hits):
    left, groups = set(hits), []
    while left:
        group, edge = set(), {left.pop()}
        while edge:
            group |= edge
            edge = around(edge) & left
            left -= edge
        groups.append(group)
    return groups


class _Look:
    """The sea seen from one side, and what the engine deduces from it.

    Tables go column by column. In the rules, ``p`` is a place of a table: ``p + 20`` is the
    cell on its right and ``p + 1`` the cell below.
    """

    LISTS = ("grid", "corners", "diagonals", "wide", "narrow", "alone", "destroyer")

    def __init__(self, number, numbers):
        self.number, self.random = number, numbers
        self.side = _side(number)
        self.place = {index: place for place, index in enumerate(self.side)}
        # The lists keep their old contents from one turn to the next, as in the original.
        self.lists = {name: [None] * 402 for name in self.LISTS}
        self.length = dict.fromkeys(self.LISTS, 0)
        self.next = dict.fromkeys(self.LISTS, 0)

    # ------------------------------------------------------------------ what it sees

    def _table(self, cells):
        table = bytearray(SIZE * SIZE)
        for index in cells:
            table[self.place[index]] = 1
        return table

    def _fits(self, group, knowledge):
        """Whether these hits can be on a ship afloat that the engine knows from this side."""
        sunk = {number for number, _ in knowledge.sunk}
        closed = knowledge.misses.union(*(around(ship) for _, ship in knowledge.sunk))
        return any(
            ship >= group and closed.isdisjoint(ship)
            for kind in {FLEET[number] for number in range(len(FLEET)) if number not in sunk}
            for ship in _known(self.number, kind)
        )

    def open_eyes(self, knowledge, groups, turn):
        hits = knowledge.hits
        if groups is not None:
            hits = set().union(*(group for group in groups if self._fits(group, knowledge)))
        gone = frozenset().union(*(ship for _, ship in knowledge.sunk))
        sunk, water = self._table(gone), self._table(knowledge.misses)
        wounded, fired = self._table(hits), self._table(knowledge.fired)
        nothing = bytes(MARGIN)
        self.sunk = nothing + sunk + water[:MARGIN]
        self.water = sunk[-MARGIN:] + water + wounded[:MARGIN]
        self.hit = water[-MARGIN:] + wounded + fired[:MARGIN]
        self.fired = wounded[-MARGIN:] + fired + nothing
        self.gone = [any(number == lost for lost, _ in knowledge.sunk) for number in range(6)]
        self.turn = turn
        self.targets = []
        self._edges()
        self._wounded()
        self._refusals()
        self._searches()

    def _aim(self, x, y, *steps):
        for right, down in steps:
            column, row = x + right, y + down
            inside = 1 <= column <= SIZE and 1 <= row <= SIZE
            self.targets.append((column - 1) * SIZE + row - 1 if inside else None)

    def _refusals(self):
        """Cells that are never fired at: beside a ship sunk, or between misses."""
        sunk, water = self.sunk, self.water
        self.refused, self.always_refused = [], []
        for x in range(1, SIZE + 1):
            for y in range(1, SIZE + 1):
                p = 20 * x + y + 79
                always = any(
                    sunk[p + 20 * right + down]
                    for right in (-1, 0, 1)
                    for down in (-1, 0, 1)
                    if 1 <= x + right <= SIZE and 1 <= y + down <= SIZE
                )
                if 1 < x < SIZE and water[p + 20] and water[p - 20]:
                    always = always or y == SIZE or water[p + 1] or water[p - 19] and water[p + 21]
                beside = x == 1 and water[p + 20] or x == SIZE and water[p - 20]
                self.always_refused.append(bool(always))
                self.refused.append(bool(always or beside))

    # ------------------------------------------------------------------ where to look for ships

    def _add(self, name, x, y, apart=()):
        """Adds a cell to a list, unless one of its neighbours “apart” is already there."""
        places, length = self.lists[name], self.length[name]
        place = (x - 1) * SIZE + y - 1
        if any((x + a, y + b) in self.known for a, b in apart):
            return
        self.known.add((x, y))
        self.length[name] = length + 1
        places[length + 1] = place

    def _shuffle(self, name):
        places, length = self.lists[name], self.length[name]
        if length < 2:
            return
        mixed = {}
        for number in range(1, length + 1):
            while True:
                spot = min(max(self.random.below(length + 1), 1), length)
                if spot not in mixed:
                    mixed[spot] = places[number]
                    break
        for spot, place in mixed.items():
            places[spot] = place

    def _searches(self):
        self.length = dict.fromkeys(self.LISTS, 0)
        self.next = dict.fromkeys(self.LISTS, 0)
        fired, water, sunk = self.fired, self.water, self.sunk
        beside = ((1, 0), (-1, 0))
        near = [(a, b) for a in (-1, 0, 1) for b in (-1, 0, 1) if a or b]
        rules = {
            # Free cells above, below, left and right, and no hit in the corners
            "grid": lambda p: not (fired[p - 1] or fired[p + 1] or fired[p - 20] or fired[p + 20])
            and all(water[p + c] or not fired[p + c] for c in (-21, 19, -19, 21)),
            # Misses in the corners and below
            "corners": lambda p: not (fired[p - 1] or fired[p - 20] or fired[p + 20])
            and all(water[p + c] for c in (-21, 19, -19, 21, 1)),
            # Misses in the corners
            "diagonals": lambda p: not (
                fired[p - 1] or fired[p + 1] or fired[p - 20] or fired[p + 20]
            )
            and all(water[p + c] for c in (-21, 19, -19, 21)),
            # Room for six cells in a row
            "wide": lambda p: not (
                fired[p - 40] or fired[p - 20] or fired[p + 20] or fired[p + 40]
            )
            and not (fired[p - 60] and fired[p + 60]),
            # Room for three cells in a row
            "narrow": lambda p: not (fired[p - 20] or fired[p + 20]),
            # Nothing around
            "alone": lambda p: not any(fired[p + 20 * a + b] for a, b in near),
        }
        apart = {"wide": beside, "narrow": beside, "alone": () if self.turn == 2 else near}
        for name, rule in rules.items():
            self.known = set()
            for x in range(2, 20):
                for y in range(1, 21):
                    p = 20 * x + y + 79
                    if not fired[p] and rule(p):
                        self._add(name, x, y, apart.get(name, ()))
        for name in rules:
            self._shuffle(name)

        # Room for a destroyer, once the larger ships are sunk
        self.last_destroyers = self.gone[0] and self.gone[1] and not (self.gone[2] and self.gone[3])
        if not self.last_destroyers:
            return
        self.known = set()
        for x in range(2, 20):
            for y in range(2, 21):
                p = 20 * x + y + 79
                steps = near + [(0, 0)]
                steps += [(a, -2) for a in (-1, 0, 1) if y > 2]
                steps += [(-2, b) for b in (-1, 0, 1) if x > 2]
                steps += [(2, b) for b in (-1, 0, 1) if x < 19]
                if not (
                    any(water[p + c] for c in (0, -20, 20, -1))
                    or any(sunk[p + 20 * a + b] for a, b in steps)
                ):
                    self._add("destroyer", x, y, beside)
        self._shuffle("destroyer")

    def _take(self, name):
        """The next cell of a list, and whether the list is over."""
        self.next[name] = number = min(self.next[name] + 1, 400)
        return self.lists[name][number], number > self.length[name]

    def _anywhere(self, edges):
        """Any cell; the left and right edges are refused until they are drawn so many times."""
        drawn = 0
        while True:
            x, y = self.random.below(21), self.random.below(21)
            if not x or not y:
                continue
            if x in (1, SIZE):
                drawn += 1
                if drawn < edges:
                    continue
            return (x - 1) * SIZE + y - 1

    def _first(self, volley):
        """First volley: not beside the previous shots, nor less than four columns apart."""
        others = [divmod(self.place[index], SIZE) for index in volley]
        while True:
            place = self._anywhere(5)
            x, y = divmod(place, SIZE)
            # Near the left and right edges, the original compares less far.
            left, right = min(3, max(1, x)), min(3, max(1, SIZE - 1 - x))
            if all(
                not (y == b and (1 <= a - x <= left or 1 <= x - a <= right))
                and not (x == a and abs(y - b) == 1)
                for a, b in others
            ):
                return place

    def search(self, fired, volley):
        """A cell to look for a new ship; it may be refused."""
        place = self._anywhere(5)
        over = True
        if self.last_destroyers and fired > 90:
            place, over = self._take("destroyer")
        if self.turn == 1:
            place = self._first(volley)
        if self.turn % 5 == 1 or not over:  # one volley out of five is left to chance
            return place
        if fired < 110:
            place, _ = self._take("alone")
            # The original compares the position in one list with the length of another one.
            if self.next["grid"] <= self.length["alone"]:
                return place
        else:
            for name in ("corners", "diagonals", "alone", "wide" if fired < 160 else "narrow"):
                place, over = self._take(name)
                if not over:
                    return place
        place, over = self._take("grid")
        return self._anywhere(3) if over else place

    # ------------------------------------------------------------------ rules of the original

    # In these two methods, the names of the ships tell that they are sunk.

    def _edges(self):
        """Hits on the edges of the sea."""
        hit, water, aim = self.hit, self.water, self._aim
        carrier, battleship, destroyer1, destroyer2, submarine, corvette = self.gone
        for j in range(2, 20):
            if hit[20 * j + 80] and (hit[20 * j + 60] or hit[20 * j + 100]):
                if carrier:
                    aim(j, 0, (1, 1), (-1, 1))
                if not carrier:
                    aim(j, 0, (0, 2), (1, 1), (-1, 1), (1, 2))
            if hit[20 * j + 99] and (hit[20 * j + 79] or hit[20 * j + 119]):
                if carrier and destroyer1 and destroyer2:
                    aim(j, 0, (1, 20), (-1, 20))
                if not carrier or not destroyer1 or not destroyer2:
                    aim(j, 0, (0, 19), (1, 20), (-1, 20))
        for j in range(1, 21):
            for k in range(1, 21):
                p = 20 * j + k + 79
                if hit[p] and (j == 1 or j == 20 or k == 1 or k == 20):
                    if j == 1 and not hit[p+20]:
                        if water[k + 139]:
                            aim(0, k, (2, 0))
                        if carrier and battleship:
                            aim(0, k, (2, 0), (3, 0), (2, -1))
                        if not carrier or not battleship:
                            aim(0, k, (2, 0), (3, 0), (2, -1), (4, 0))
                    if j == 20 and not hit[p-20]:
                        if water[k + 439]:
                            aim(0, k, (19, 0))
                        if carrier and battleship:
                            aim(0, k, (19, 0), (18, 0), (19, -1))
                        if not carrier or not battleship:
                            aim(0, k, (19, 0), (18, 0), (19, -1), (17, 0))
                    if (
                        k == 1 and not (hit[20 * j + 100] and j < 20 or hit[20 * j + 60] and j > 1
                        or hit[20 * j + 81])
                    ):
                        if destroyer1 and destroyer2:
                            if carrier:
                                if battleship:
                                    if submarine:
                                        aim(j, 0, (1, 1), (-1, 1))
                                    if not submarine:
                                        aim(j, 0, (1, 1), (-1, 1), (2, 1), (-2, 1))
                                if not battleship:
                                    aim(j, 0, (1, 1), (-1, 1), (2, 1), (-2, 1), (3, 1), (-3, 1))
                            if not carrier:
                                aim(j, 0, (0, 2), (1, 2), (1, 1), (-1, 1), (2, 1), (-2, 1))
                        if not destroyer1 or not destroyer2:
                            if carrier:
                                if battleship:
                                    if corvette and submarine:
                                        aim(j, 0, (0, 2), (1, 2), (-1, 2))
                                    if not corvette or not submarine:
                                        aim(j, 0, (0, 2), (1, 1), (-1, 1), (2, 1), (-2, 1), (1, 2),
                                            (-1, 2))
                                if not battleship:
                                    aim(j, 0, (0, 2), (1, 2), (-1, 2), (1, 1), (-1, 1), (2, 1),
                                        (-2, 1), (3, 1), (-3, 1))
                            if not carrier:
                                aim(j, 0, (0, 2), (1, 2), (-1, 2), (1, 1), (-1, 1), (2, 1), (-2, 1))
                    if (
                        k == 20 and not (hit[20 * j + 119] and j < 20 or hit[20 * j + 79] and j > 1
                        or hit[20 * j + 98])
                    ):
                        if destroyer1 and destroyer2:
                            if carrier:
                                if battleship:
                                    if submarine:
                                        aim(j, 0, (1, 20), (-1, 20))
                                    if not submarine:
                                        aim(j, 0, (1, 20), (-1, 20), (2, 20), (-2, 20))
                                if not battleship:
                                    aim(j, 0, (1, 20), (-1, 20), (2, 20), (-2, 20), (3, 20), (-3, 20))
                            if not carrier:
                                aim(j, 0, (0, 19), (-1, 19), (1, 20), (-1, 20), (2, 20), (-2, 20))
                        if not destroyer1 or not destroyer2:
                            if carrier:
                                if battleship:
                                    if corvette and submarine:
                                        aim(j, 0, (0, 19), (1, 19), (-1, 19), (1, 20), (-1, 20))
                                    if not corvette or not submarine:
                                        aim(j, 0, (0, 19), (1, 19), (-1, 19), (1, 20), (-1, 20),
                                            (2, 20), (-2, 20))
                                if not battleship:
                                    aim(j, 0, (0, 19), (1, 19), (-1, 19), (1, 20), (-1, 20), (2, 20),
                                        (-2, 20), (3, 20), (-3, 20))
                            if not carrier:
                                aim(j, 0, (0, 19), (1, 19), (-1, 19), (1, 20), (-1, 20), (2, 20),
                                    (-2, 20))

    def _wounded(self):
        """Hits inside the sea."""
        hit, water, aim = self.hit, self.water, self._aim
        carrier, battleship, destroyer1, destroyer2, submarine, _ = self.gone
        found = None  # a carrier recognised for sure
        if not carrier:
            for j in range(2, 20):
                for k in range(2, 20):
                    p = 20 * j + k + 79
                    if hit[p]:
                        if hit[p+20] and hit[p-19]:
                            aim(j, k, (-2, 0), (-1, 0), (0, 1), (1, 1), (2, 1))
                            found = (j, k)
        if not carrier and not found:
            for j in range(2, 20):
                for k in range(2, 20):
                    p = 20 * j + k + 79
                    if hit[p]:
                        if hit[p+1] and water[p-19]:
                            aim(j, k, (-1, 0), (1, 0), (2, 0), (1, 1), (2, 1), (3, 1))
                            found = (j + 1, k)
        if not carrier and not found:
            for j in range(2, 20):
                for k in range(2, 20):
                    p = 20 * j + k + 79
                    if hit[p]:
                        if hit[p+21] and water[p+1]:
                            aim(j, k, (1, 0), (2, 0), (3, 0), (2, 1), (3, 1), (4, 1))
                            found = (j + 2, k)
        if not carrier and not found:
            for j in range(2, 20):
                for k in range(2, 20):
                    p = 20 * j + k + 79
                    if hit[p]:
                        if hit[p-39] and hit[p-19] and j > 2:
                            aim(j, k, (-3, 0), (-2, 0), (-1, 0), (0, 1), (1, 1))
                            found = (j - 1, k)
        if not carrier and not found:
            for j in range(2, 20):
                for k in range(2, 20):
                    p = 20 * j + k + 79
                    if hit[p]:
                        if hit[p-40] and hit[p-20] and hit[p+20] and hit[p+1] and j > 2:
                            aim(j, k, (-1, 1), (1, 1), (2, 1))
                            found = (j, k)
                        if hit[p-40] and hit[p-20] and hit[p+20] and hit[p+21] and j > 2:
                            aim(j, k, (-1, 1), (0, 1), (2, 1))
                            found = (j, k)
                        if hit[p-40] and hit[p-20] and hit[p+20] and hit[p+41] and j > 2 and j < 19:
                            aim(j, k, (-1, 1), (0, 1), (1, 1))
                            found = (j, k)
                        if hit[p-41] and hit[p-20] and hit[p+20] and hit[p+40] and j > 2 and j < 19:
                            aim(j, k, (-1, -1), (0, -1), (1, -1))
                            found = (j, k - 1)
                        if hit[p+1] and hit[p+21] and hit[p+41] and hit[p+61] and j < 18:
                            aim(j, k, (-1, 0), (1, 0), (2, 0))
                            found = (j + 1, k)
                        if hit[p-19] and hit[p+1] and hit[p+21] and hit[p+41] and j < 19:
                            aim(j, k, (-2, 0), (-1, 0), (1, 0))
                            found = (j, k)
        if not carrier and not found:
            for j in range(2, 20):
                for k in range(2, 20):
                    p = 20 * j + k + 79
                    if hit[p]:
                        if (
                            hit[p+20] and hit[p+41] and j < 19 and (water[p+40] or water[p+61]
                            and j < 18 or j == 18)
                        ):
                            aim(j, k, (-2, 0), (-1, 0), (-1, 1), (0, 1), (1, 1))
                            found = (j, k)
        done = set()  # the cells of a carrier that these targets are going to sink
        if found:
            x, y = found
            done = {(x + step, y) for step in (-2, -1, 0, 1)}
            done |= {(x + step, y + 1) for step in (-1, 0, 1, 2)}
        seen = [False] * 13
        general = True
        for j in range(2, 20):
            for k in range(2, 20):
                p = 20 * j + k + 79
                if hit[p]:
                    if carrier:
                        if hit[p+20] and hit[p+40] and hit[p+60] and j < 18:
                            seen[3] = True
                        if hit[p-20] and hit[p+20] and hit[p+40] and j < 19:
                            seen[3] = True
                            aim(j, k, (-2, 0), (3, 0))
                        if hit[p-40] and hit[p-20] and hit[p+20] and j > 2:
                            seen[3] = True
                        if hit[p-60] and hit[p-40] and hit[p-20] and j > 3:
                            seen[3] = True
                        if destroyer1 and destroyer2 and not seen[3]:
                            seen[1] = True
                            aim(j, k, (1, 0), (-1, 0), (2, 0), (-2, 0))
                        if hit[p+1]:
                            seen[2] = True
                            aim(j, k, (-1, 1), (1, 1))
                        if hit[p-1]:
                            seen[2] = True
                            aim(j, k, (-1, 0), (1, 0))
                        if hit[p+19]:
                            seen[2] = True
                            aim(j, k, (1, 0), (2, 0))
                        if hit[p-19]:
                            seen[2] = True
                        if hit[p-21]:
                            seen[2] = True
                            aim(j, k, (-1, 0), (-2, 0))
                        if hit[p+21]:
                            seen[2] = True
                        if battleship:
                            if hit[p+20] and hit[p+40] and j < 19:
                                seen[4] = True
                            if hit[p-20] and hit[p+20]:
                                seen[4] = True
                                aim(j, k, (0, -1))
                            if hit[p-40] and hit[p-20] and j > 2:
                                seen[4] = True
                        if not seen[3]:
                            if hit[p+20] and hit[p+40] and water[p+19] and j < 19:
                                seen[5] = True
                                aim(j, k, (-1, 0), (3, 0), (-2, 0), (4, 0))
                            if hit[p-20] and hit[p+20] and water[p-1]:
                                seen[5] = True
                            if hit[p-40] and hit[p-20] and water[p-21] and j > 2:
                                seen[5] = True
                    if water[p+60] and j < 18 and water[p-20] and water[p-19]:
                        if destroyer1 and destroyer2:
                            if submarine:
                                seen[6] = True
                                aim(j, k, (1, 0))
                            else:
                                seen[6] = True
                                aim(j, k, (1, 0), (2, 0))
                        if not destroyer1 or not destroyer2:
                            seen[6] = True
                            aim(j, k, (1, 0), (2, 0), (1, -1))
                    if water[p+40] and j < 19 and j > 2 and water[p-40] and water[p-39] and hit[p-20]:
                        seen[6] = True
                    if water[p-60] and j > 3 and water[p+20] and water[p+21]:
                        if destroyer1 and destroyer2:
                            if submarine:
                                seen[6] = True
                                aim(j, k, (-1, 0))
                            else:
                                seen[6] = True
                                aim(j, k, (-1, 0), (-2, 0))
                        if not destroyer1 or not destroyer2:
                            seen[6] = True
                            aim(j, k, (-1, 0), (-2, 0), (-1, -1))
                    if water[p-40] and j > 2 and j < 19 and water[p+40] and water[p+41] and hit[p+20]:
                        seen[6] = True
                    if not carrier and not found:
                        if hit[p+20] and hit[p+21]:
                            if water[p-20] or water[p+1] or j == 1:
                                seen[8] = True
                                aim(j, k, (2, 0), (3, 0), (2, 1), (3, 1), (4, 1))
                            else:
                                seen[8] = True
                                aim(j, k, (-1, 0), (2, 0), (0, 1), (2, 1), (3, 1), (-2, 0), (-1, 1),
                                    (3, 0), (4, 1))
                        if hit[p-20] and hit[p+1] and not seen[8]:
                            seen[8] = True
                        if hit[p-21] and hit[p-1] and not seen[8]:
                            seen[8] = True
                        if hit[p+20] and hit[p+41] and not seen[8]:
                            if water[p-20] or water[p+1] or j == 1:
                                seen[8] = True
                                aim(j, k, (2, 0), (3, 0), (1, 1), (3, 1), (4, 1))
                            else:
                                seen[8] = True
                                aim(j, k, (-1, 0), (2, 0), (0, 1), (1, 1), (3, 1), (3, 0), (4, 1),
                                    (-2, 0), (-1, 1))
                        if hit[p-20] and hit[p+21] and not seen[8]:
                            seen[8] = True
                        if hit[p-41] and hit[p-21] and not seen[8]:
                            seen[8] = True
                        if hit[p+60] and hit[p+21] and not seen[8]:
                            if water[p-20] or water[p+1] or j == 1:
                                seen[8] = True
                                aim(j, k, (1, 0), (3, 0), (2, 1), (3, 1), (4, 1))
                            else:
                                seen[8] = True
                                aim(j, k, (-1, 0), (1, 0), (0, 1), (2, 1), (3, 1), (3, 0), (4, 1))
                        if hit[p-40] and hit[p-19] and not seen[8]:
                            seen[8] = True
                        if hit[p-21] and hit[p+19] and not seen[8]:
                            seen[8] = True
                        if hit[p+20] and hit[p+1] and not seen[8]:
                            if water[p-40] and j > 2 or water[p-19] or j == 2:
                                seen[8] = True
                                aim(j, k, (-1, 0), (2, 0), (1, 1), (2, 1), (3, 1))
                            else:
                                seen[8] = True
                                aim(j, k, (-1, 0), (2, 0), (1, 1), (2, 1), (2, 1), (-2, 0), (-1, 1))
                        if hit[p-20] and hit[p-19] and not seen[8]:
                            seen[8] = True
                        if hit[p-1] and hit[p+19] and not seen[8]:
                            seen[8] = True
                        if hit[p+21] and not seen[8]:
                            if water[p+20] or water[p+41] and j < 19 or j == 19:
                                seen[8] = True
                                aim(j, k, (0, 1), (-1, 1), (-2, 1), (-1, 0), (-2, 0), (-3, 0))
                            else:
                                if hit[p+1]:
                                    seen[8] = True
                                    aim(j, k, (-1, 1), (-2, 0), (1, 0), (-1, 0), (2, 1), (-3, 0),
                                        (-2, 1), (2, 0), (3, 1))
                                if not water[p+1] and not hit[p+1]:
                                    if destroyer1 and destroyer2:
                                        seen[8] = True
                                        aim(j, k, (0, 1), (-1, 1), (2, 1), (-1, 0), (-2, 0), (1, 0),
                                            (2, 0), (3, 1), (-3, 0), (-2, 1), (3, 0), (4, 1))
                                    if not destroyer1 or not destroyer2:
                                        seen[8] = True
                                        aim(j, k, (0, 1), (-1, 1), (1, 0), (-1, 0), (-2, 0), (2, 1))
                        if hit[p+21] and not seen[8]:
                            seen[8] = True
                    stop = (j, k) in done
                    if not carrier and not battleship and not seen[8] and not stop:
                        if hit[p+20] and hit[p+40] and hit[p+60] and j < 18:
                            if (water[p+19] or water[p+39]) and (water[p+21] or water[p+41]):
                                seen[7] = True
                                aim(j, k, (-1, 0), (4, 0))
                        if hit[p-20] and hit[p+20] and hit[p+40] and j < 19:
                            if (water[p-1] or water[p+19]) and (water[p+1] or water[p+21]):
                                seen[7] = True
                        if hit[p-40] and hit[p-20] and hit[p+20] and j > 2:
                            if (water[p-21] or water[p-1]) and (water[p-19] or water[p+1]):
                                seen[7] = True
                        if hit[p-60] and hit[p-40] and hit[p-20] and j > 3:
                            if (water[p-41] or water[p-21]) and (water[p-39] or water[p-19]):
                                seen[7] = True
                        if not seen[7]:
                            if hit[p+20] and hit[p+40] and water[p+19] and water[p+21] and j < 19:
                                seen[11] = True
                            if hit[p-20] and hit[p+20] and water[p-1] and water[p+1]:
                                seen[11] = True
                                aim(j, k, (-2, 0), (2, 0), (-3, 0), (3, 0))
                            if hit[p-40] and hit[p-20] and water[p-21] and water[p-19] and j > 2:
                                seen[11] = True
                        if not seen[7] and not seen[11]:
                            if hit[p+20] and hit[p+40] and water[p+19] and j < 19:
                                aim(j, k, (-1, 0), (3, 0), (-2, 0), (4, 0))
                            if hit[p-20] and hit[p+20] and water[p-1]:
                                aim(j, k, (-2, 0), (2, 0), (-3, 0), (3, 0))
                            if hit[p-40] and hit[p-20] and water[p-21] and j > 2:
                                aim(j, k, (-3, 0), (1, 0), (-4, 0), (2, 0))
                    stop = (j, k) in done
                    if not seen[2] and not seen[8] and not stop:
                        if hit[p+1]:
                            seen[9] = True
                            aim(j, k, (-1, 1), (1, 1), (-1, 0), (1, 0))
                        if hit[p-1]:
                            seen[9] = True
                            aim(j, k, (-1, 0), (1, 0), (-1, -1), (1, -1))
                        if hit[p+20] and hit[p+19] and water[p-1]:
                            seen[9] = True
                        if hit[p+20] and hit[p+21] and water[p+1]:
                            seen[9] = True
                        if hit[p-20] and hit[p-21] and water[p-1]:
                            seen[9] = True
                        if hit[p-20] and hit[p-19] and water[p+1]:
                            seen[9] = True
                    if hit[p+20] and hit[p+40] and water[p-20] and water[p+60] and j < 18:
                        seen[12] = True
                    if hit[p-20] and hit[p+20] and water[p-40] and water[p+40] and j < 19 and j > 2:
                        seen[12] = True
                        aim(j, k, (0, -1))
                    if hit[p-40] and hit[p-20] and water[p+20] and water[p-60] and j > 3:
                        seen[12] = True
                    stop = False
                    if hit[p-40] and hit[p-39] and water[p-59] and j > 3:
                        stop = True
                    if hit[p-40] and hit[p-41] and water[p-60] and j > 3:
                        stop = True
                    if hit[p-60] and hit[p-61] and water[p-80] and j > 4:
                        stop = True
                    if hit[p-40] and hit[p-39] and hit[p-60] and j > 3:
                        stop = True
                    if hit[p-40] and hit[p-41] and hit[p-61] and j > 3:
                        stop = True
                    if hit[p-60] and hit[p-61] and hit[p-81] and j > 4:
                        stop = True
                    if hit[p+40] and hit[p+60] and hit[p+61] and j < 18:
                        stop = True
                    if hit[p-40] and hit[p-61] and hit[p-81] and j > 4:
                        stop = True
                    if hit[p+40] and hit[p+60] and hit[p+81] and j < 17:
                        stop = True
                    if hit[p-60] and hit[p-41] and hit[p-81] and j > 4:
                        stop = True
                    if hit[p+40] and hit[p+60] and hit[p+41] and j < 18:
                        stop = True
                    if hit[p-60] and hit[p-61] and hit[p-41] and j > 3:
                        stop = True
                    if (
                        not hit[p+1] and not hit[p-1] and not hit[p+20] and not hit[p-20]
                        and not hit[p+21] and not hit[p-21] and not hit[p+19] and not hit[p-19]
                        and not seen[1] and not seen[6] and not stop
                    ):
                        if (
                            (water[p-19] and water[p+41] and j < 19 or water[p-19] and water[p+61]
                            and j < 18 or water[p+21] and water[p-39] and j > 2 or water[p+21]
                            and water[p-59] and j > 3) and not water[p+20]
                        ):
                            seen[10] = True
                            aim(j, k, (1, 0), (-1, 0), (2, 0), (-2, 0), (0, -1), (1, -1), (-1, -1))
                        if (
                            (water[p-19] and water[p+41] and j < 19 or water[p-19] and water[p+61]
                            and j < 18 or water[p+21] and water[p-39] and j > 2 or water[p+21]
                            and water[p-59] and j > 3) and water[p+20]
                        ):
                            seen[10] = True
                            aim(j, k, (-1, 0), (-2, 0), (-1, -1))
                        if (
                            not (water[p-19] and water[p+41] and j < 19 or water[p-19] and water[p+61]
                            and j < 18 or water[p+21] and water[p-39] and j > 2 or water[p+21]
                            and water[p-59] and j > 3) and water[p+20]
                        ):
                            seen[10] = True
                            aim(j, k, (-1, 0), (-2, 0), (-1, -1), (-1, 1), (0, 1), (1, 1))
                        if not carrier and not seen[10]:
                            if water[p+21]:
                                seen[10] = True
                                aim(j, k, (1, 0), (-1, 0), (2, 0), (-2, 0), (0, -1), (1, -1), (-1, -1))
                            if water[p+1] and not seen[10]:
                                seen[10] = True
                                aim(j, k, (1, 0), (-1, 0), (2, 0), (-2, 0), (0, -1), (1, -1), (-1, -1),
                                    (1, 1))
                            if not seen[10]:
                                seen[10] = True
                                aim(j, k, (1, 0), (-1, 0), (2, 0), (-2, 0), (0, -1), (0, 1), (-1, -1),
                                    (1, -1), (-1, 1), (1, 1))
                        if carrier and not seen[10]:
                            if water[p+21] or water[p-19] or water[p+1]:
                                seen[10] = True
                                aim(j, k, (1, 0), (-1, 0), (2, 0), (-2, 0), (0, -1), (1, -1), (-1, -1))
                            if not seen[10]:
                                seen[10] = True
                                aim(j, k, (1, 0), (-1, 0), (2, 0), (-2, 0), (0, -1), (0, 1), (-1, -1),
                                    (1, -1), (-1, 1), (1, 1))
                    stop = any(seen) or (j, k) in done
                    if hit[p+21] and hit[p+40] and hit[p+60] and j < 18:
                        stop = True
                    if hit[p+1] and hit[p+20] and hit[p+40] and j < 19:
                        stop = True
                    if hit[p-20] and hit[p-1] and hit[p+19]:
                        stop = True
                    if hit[p+20] and hit[p+40] and hit[p+41] and j < 19:
                        stop = True
                    if hit[p-20] and hit[p-40] and hit[p-19] and j > 2:
                        stop = True
                    if hit[p+19] and hit[p+39] and hit[p+40] and j < 19:
                        stop = True
                    if hit[p-19] and hit[p-40] and hit[p-60] and j > 3:
                        stop = True
                    if hit[p+20] and hit[p+40] and hit[p+61] and j < 18:
                        stop = True
                    if hit[p-1] and hit[p+19] and hit[p+40] and j < 19:
                        stop = True
                    if hit[p-20] and hit[p-41] and hit[p-61] and j > 3:
                        stop = True
                    if hit[p+20] and hit[p+40] and hit[p+61] and j < 18:
                        stop = True
                    if hit[p+19] and hit[p+39] and hit[p+60] and j < 18:
                        stop = True
                    if hit[p-20] and hit[p-1] and hit[p-41] and j > 2:
                        stop = True
                    if hit[p-20] and hit[p-1] and hit[p-41] and j > 2:
                        stop = True
                    if hit[p-20] and hit[p+20] and hit[p-1]:
                        stop = True
                    if hit[p+20] and hit[p+40] and hit[p+19] and j < 19:
                        stop = True
                    if not stop:
                        if hit[p+20]:
                            general = False
                            if carrier:
                                if battleship:
                                    aim(j, k, (-1, 0), (0, -1), (2, 0), (1, -1))
                                if not battleship:
                                    aim(j, k, (-1, 0), (0, -1), (2, 0), (1, -1), (-2, 0), (3, 0))
                            if not carrier:
                                aim(j, k, (-1, 0), (0, -1), (0, 1), (2, 0), (1, -1), (1, 1), (-1, -1),
                                    (2, 1), (2, -1), (-1, 1))
                        if hit[p-20]:
                            general = False
                        if general:
                            aim(j, k, (1, 0), (-1, 0), (0, 1), (0, -1), (-1, -1), (1, 1), (-1, 1),
                                (1, -1))
                    seen = [False] * 13
                    general = True
