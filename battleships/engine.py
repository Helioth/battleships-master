"""The shots of the computer.

The engine receives a ``Knowledge`` (misses, hits, sunk ships): exactly what the rules let
a player know. From it, it works out the probability that each cell holds a ship, by
reasoning on *whole fleets*: ships do not touch, every hit belongs to a ship, a ship hit
everywhere would have been announced as sunk.

1. The fleets that agree with everything known are listed ship after ship (``_fleets``).
   When they are few, all of them are listed and the probabilities are exact. When they are
   too many, a sample is drawn at each step in proportion to the number of ways to finish
   the fleet, and weighted so that the estimate stays unbiased (sequential importance
   sampling with systematic resampling).
2. In a sample, each ship is then put back in turn in *all* the places that the others leave
   it (Gibbs sweep). Counting all those places, not only the one drawn, removes most of the
   noise of the sample.
   With ``Tuning.habits``, the fleets are not all supposed as likely as each other: people have
   habits (``habits.py``). A fleet is then drawn with the habit that placed it, and the shots tell
   both where the ships are and which habit is likely.
3. A volley is fired in one go, without seeing the result of its first shots. The shots are
   therefore chosen together (``choose``): each one is the most valuable *given the
   previous ones*, fleet by fleet. Finding a new ship and finishing a wounded one are both
   worth more than one more hit, since each ship sunk takes four shots from the enemy.
"""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .habits import AT_RANDOM, FOLLOW, ROOM, habits
from .rules import CELLS, FLEET, SHAPES, SIZE, Knowledge, around, placements, random_fleet

KINDS = tuple(SHAPES)


@dataclass(frozen=True)
class Tuning:
    """What a shot is worth, on top of the hit itself. Chosen by games of the engine against itself."""

    fleets: int = 4000  # size of the sample when the fleets are too many to be all listed
    sweeps: int = 2
    discovery: float = 6.0  # first hit on a ship
    sinking: float = 2.0  # last hit on a ship
    approach: float = 0.5  # share of it kept by each hit further from the last
    habits: bool = False  # supposes that the fleet may have been placed with a habit


class _Tables:
    """Everything about the placements that never changes during a game.

    Placements are numbered; each kind of ship starts on a multiple of 64, so that a set of
    placements of one kind is a few whole 64-bit words, and "which places are left" a few ANDs.
    """

    def __init__(self, rotation):
        lists = {kind: placements(kind, rotation) for kind in KINDS}
        self.words, total = {}, 0
        for kind in KINDS:
            size = (len(lists[kind]) + 63) // 64
            self.words[kind] = slice(total, total + size)
            total += size
        self.total = total * 64
        self.cells = np.full((self.total, max(map(len, SHAPES.values()))), CELLS, np.int16)
        self.real = np.zeros(self.total, bool)
        for kind in KINDS:
            for number, ship in enumerate(lists[kind], self.words[kind].start * 64):
                self.cells[number, : len(ship)] = sorted(ship)
                self.real[number] = True
        self.length = (self.cells < CELLS).sum(axis=1)
        self.number = {
            ship: number
            for kind in KINDS
            for number, ship in enumerate(lists[kind], self.words[kind].start * 64)
        }
        # apart[room, a], bit b: ships a and b can be in the same sea, with this room between them,
        # besides the free cell of the rules
        self.apart = np.zeros((ROOM + 1, self.total, self.total // 64), np.uint64)
        zone = np.zeros((self.total, CELLS + 1), bool)
        zone[np.arange(self.total)[:, None], self.cells] = True
        zone[:, CELLS] = False
        for room in range(ROOM + 1):
            # The zone of each ship grows by one cell all around
            sea = np.pad(zone[:, :CELLS].reshape(-1, SIZE, SIZE), ((0, 0), (1, 1), (1, 1)))
            wider = [sea[:, y : y + SIZE, x : x + SIZE] for y in range(3) for x in range(3)]
            zone = np.pad(np.any(wider, axis=0).reshape(-1, CELLS), ((0, 0), (0, 1)))
            if room == 0:
                self.halo = zone
            # near[cell], bit b: this cell is in the zone of ship b
            near = _pack(np.ascontiguousarray(zone.T))
            self.apart[room] = ~np.bitwise_or.reduce(near[self.cells], axis=1)


def _pack(flags):
    return np.packbits(flags, axis=-1, bitorder="little").view("<u8")


_ONES = np.array([bin(value).count("1") for value in range(256)], np.uint8)
# _NTH[value, n]: position of the nth bit set in a byte
_NTH = np.zeros((256, 8), np.uint8)
for _value in range(256):
    for _n, _bit in enumerate(bit for bit in range(8) if _value >> bit & 1):
        _NTH[_value, _n] = _bit
_BITS = np.unpackbits(np.arange(256, dtype=np.uint8)[:, None], axis=1, bitorder="little").astype(float)


def _beside(fleets, sunk):
    """The fleets, completed by the ships already sunk."""
    return np.column_stack((fleets, np.repeat(sunk, len(fleets), axis=0)))


def _popcount(words):
    if hasattr(np, "bitwise_count"):
        return np.bitwise_count(words).astype(np.int64)
    words = words - ((words >> np.uint64(1)) & np.uint64(0x5555555555555555))
    words = (words & np.uint64(0x3333333333333333)) + (
        (words >> np.uint64(2)) & np.uint64(0x3333333333333333)
    )
    words = (words + (words >> np.uint64(4))) & np.uint64(0x0F0F0F0F0F0F0F0F)
    return ((words * np.uint64(0x0101010101010101)) >> np.uint64(56)).astype(np.int64)


def _nth(words, number, rank):
    """For each row of words, the position of its bit number ``rank``; ``number``: bits per word."""
    rows = np.arange(len(words))
    before = np.cumsum(number, axis=1)
    word = (before <= rank[:, None]).sum(axis=1)
    rank = rank - np.where(word > 0, before[rows, word - 1], 0)
    octets = words[rows, word][:, None].view(np.uint8)
    before = np.cumsum(_ONES[octets], axis=1, dtype=np.int64)
    octet = (before <= rank[:, None]).sum(axis=1)
    rank = rank - np.where(octet > 0, before[rows, octet - 1], 0)
    return word * 64 + octet * 8 + _NTH[octets[rows, octet], rank]


class _Styles:
    """The ways to place a fleet that are supposed: at random (number 0), or with a habit.

    A style makes a place more or less likely than chance does: ``liked`` times for those that it
    prefers, ``other`` times for the rest. Two values per kind of ship are enough, so that the places
    can still be counted as bits.
    """

    def __init__(self, tables):
        found = habits(tables.cells)
        self.room = np.array([0, *(habit.room for habit in found)])
        self.apart = tables.apart
        self.names = ("at random", *(habit.name for habit in found))
        likes = np.array([np.zeros(tables.total, bool), *(habit.places & tables.real for habit in found)])
        self.bits = _pack(likes)
        self.liked, self.other = np.ones((2, len(likes), len(FLEET)))
        self.factor = np.ones((len(likes), tables.total))  # the same for each placement
        for number, kind in enumerate(FLEET):
            part = slice(tables.words[kind].start * 64, tables.words[kind].stop * 64)
            share = likes[:, part].sum(axis=1) / tables.real[part].sum()
            some = (share > 0) & (share < 1)
            self.liked[some, number] = FOLLOW / share[some]
            self.other[some, number] = (1 - FOLLOW) / (1 - share[some])
            self.factor[:, part] = np.where(
                likes[:, part], self.liked[:, number, None], self.other[:, number, None]
            )
        shares = np.array([habit.share for habit in found])
        self.prior = np.append(AT_RANDOM, (1 - AT_RANDOM) * shares / shares.sum())
        # A style that crowds the ships has fewer legal fleets. What each of them weighs, all counted:
        self.total = np.ones(len(self.names))

    def factors(self, fleets):
        """How many times more likely than at random each style makes each fleet: [fleet, style]."""
        result = np.ones((len(fleets), len(self.names)))
        for ship in fleets.T:
            result *= self.factor[:, ship].T
        for style in np.flatnonzero(self.room):
            for number, ship in enumerate(fleets.T):
                for other in fleets.T[:number]:
                    word = self.apart[self.room[style], ship, other // 64]
                    result[:, style] *= word >> (other % 64).astype(np.uint64) & np.uint64(1)
        return result


@dataclass
class _Step:
    """The places of one ship, sorted by the hits that they would explain."""

    number: int
    words: slice
    found: np.ndarray
    sets: np.ndarray


@lru_cache(maxsize=2)
def _tables(rotation):
    return _Tables(rotation)


@lru_cache(maxsize=2)
def _styles(rotation):
    styles = _Styles(_tables(rotation))
    # Always the same draws, so that the engine is the same at each start
    counter = Engine(0, Tuning(fleets=30_000), rotation)
    steps, explains, everything = counter._steps(Knowledge())
    _, weight, style, _ = counter._fleets(steps, explains, everything, styles, styles.total)
    styles.total = np.bincount(style, weight, len(styles.names))
    return styles


@dataclass
class Analysis:
    """The result of the computation for a given knowledge."""

    probability: np.ndarray  # for each cell, that of holding a part of a ship still afloat
    exact: bool
    count: float  # number of fleets that agree with what is known
    cells: np.ndarray  # fleets kept: [fleet, ship, part], CELLS where there is no part
    weight: np.ndarray  # share of each of these fleets, the sum is 1
    fired: np.ndarray
    ships: tuple  # numbers of the ships afloat
    habits: tuple = ()  # (name, probability) of each way to place a fleet, if they were supposed

    @property
    def chances(self):
        """The probabilities worth showing: those of the cells not fired at yet."""
        return self.probability * ~self.fired

    @property
    def suspicion(self):
        """The habit of the player and its probability, once it is more likely than not. Or None."""
        chances = {}
        for name, chance in self.habits[1:]:
            chances[name] = chances.get(name, 0) + chance
        name = max(chances, key=chances.get, default=None)
        return (name, chances[name]) if name and chances[name] > 0.5 else None


def _groups(hits):
    """Hits that touch each other: they belong to the same ship."""
    left, groups = set(hits), []
    while left:
        group, edge = set(), {left.pop()}
        while edge:
            group |= edge
            edge = (around(edge) & left) - group
            left -= edge
        groups.append(sorted(group))
    return groups


@lru_cache(maxsize=None)
def _exposure():
    """For each cell, about the chance that it holds a ship when nothing is known: less near the edges."""
    exposure = np.zeros(CELLS)
    for kind in FLEET:
        ships = placements(kind)
        exposure += np.bincount([index for ship in ships for index in ship], minlength=CELLS) / len(ships)
    return exposure.tolist()


def hidden_fleet(rng, draws=12):
    """The fleet of the computer: the best hidden of a few random ones.

    One cell of each ship is enough to find it: what counts is the average of its cells. With more
    draws, the fleet would last longer against an engine, but a player would soon know where to look.
    """
    exposure = _exposure()
    return min(
        (random_fleet(rng) for _ in range(draws)),
        key=lambda fleet: sum(sum(exposure[index] for index in ship) / len(ship) for ship in fleet),
    )


@lru_cache(maxsize=None)
def _attraction(kind):
    """How many times more often than elsewhere a ship is put at each of its places: see ``balanced_fleet``."""
    weights = []
    for ship in placements(kind):
        x, y = [index % SIZE for index in ship], [index // SIZE for index in ship]
        along, across = (min(min(part), SIZE - 1 - max(part)) for part in (x, y))
        if max(x) - min(x) < max(y) - min(y):
            along, across = across, along
        weights.append(1 if across else 3 if along else 4)
    return weights


def balanced_fleet(rng):
    """The fleet of the computer: along an edge three times as often as elsewhere, in a corner four times.

    The edges hide a ship better, but a player who expects it there finds it sooner. These weights are
    where both effects cancel out: knowing them hardly helps. They come from a program that hid ships
    and another that looked for them, each one learning from the other (docs/ENGINE.md).
    """
    choices = [(placements(kind), _attraction(kind)) for kind in FLEET]
    while True:
        fleet, forbidden = [], set()
        for places, weights in choices:
            (ship,) = rng.choices(places, weights)
            if not forbidden.isdisjoint(ship):
                break
            fleet.append(ship)
            forbidden |= around(ship)
        else:
            return tuple(fleet)


class Engine:
    def __init__(self, rng=None, tuning=Tuning(), rotation=True):
        self.rng = rng if isinstance(rng, np.random.Generator) else np.random.default_rng(rng)
        self.tuning = tuning
        self.tables = _tables(rotation)
        self.styles = _styles(rotation) if tuning.habits else None
        self.turn = 0  # as engine 1.22, which counts its volleys; not used here

    # ------------------------------------------------------------------ probabilities

    def analyse(self, knowledge):
        tables, styles = self.tables, self.styles
        steps, explains, everything = self._steps(knowledge)
        ships = tuple(step.number for step in steps)
        fleets, weight, _, exact = self._fleets(steps, explains, everything, only_all=bool(styles))
        opinion = ()
        if styles:
            # The ships sunk already make some styles more likely than others.
            sunk = np.array([[tables.number[ship] for _, ship in knowledge.sunk]], np.int64)
            belief = styles.prior / styles.total
        if exact:
            count = float(weight.sum())
            if styles and count:
                share = styles.factors(_beside(fleets, sunk)) * belief
                weight = weight * share.sum(axis=1)
                opinion = share.sum(axis=0) / share.sum()
        elif styles:
            first = belief * styles.factors(sunk)[0]
            fleets, weight, style, _ = self._fleets(steps, explains, everything, styles, first, sunk[0])
            count = float((weight / (styles.factors(_beside(fleets, sunk)) @ belief)).sum())
        else:
            count = float(weight.sum())
        if not len(weight):
            raise ValueError("no fleet agrees with these shots")
        twins = sum(FLEET[number] == "Destroyer" for number in ships) == 2
        weight = weight / weight.sum()
        if exact:
            probability = np.bincount(
                tables.cells[fleets].ravel(),
                np.repeat(weight, fleets.shape[1] * tables.cells.shape[1]),
                CELLS + 1,
            )[:CELLS]
        elif styles:
            fleets, weight, probability, opinion = self._sweep(
                steps, explains, everything, fleets, weight, style, belief, sunk
            )
        else:
            fleets, weight, probability, _ = self._sweep(steps, explains, everything, fleets, weight)
        fired = np.zeros(CELLS, bool)
        fired[list(knowledge.fired)] = True
        return Analysis(
            probability=np.clip(probability, 0, 1),
            exact=exact,
            count=count / 2 if twins else count,
            cells=tables.cells[fleets],
            weight=weight,
            fired=fired,
            ships=ships,
            habits=tuple(zip(styles.names, map(float, opinion))) if styles else (),
        )

    def _steps(self, knowledge):
        """For each ship afloat, the hits that it can explain, and by which placements."""
        tables = self.tables
        sunk = {number for number, _ in knowledge.sunk}
        empty = np.zeros(CELLS + 1, bool)
        empty[list(knowledge.misses)] = True
        for _, ship in knowledge.sunk:
            empty[list(around(ship))] = True
        hit = np.zeros(CELLS + 1, bool)
        hit[list(knowledge.hits)] = True
        covered = hit[tables.cells].sum(axis=1)
        possible = (
            tables.real
            & ~empty[tables.cells].any(axis=1)
            & (tables.halo[:, hit].sum(axis=1) == covered)  # no hit beside the ship
            & (covered < tables.length)  # it would be sunk
        )
        groups = _groups(knowledge.hits)
        explains = np.zeros(tables.total, np.int64)
        for bit, group in enumerate(groups):
            explains |= (tables.cells == group[0]).any(axis=1).astype(np.int64) << bit
        steps = []
        for number in range(len(FLEET)):
            if number not in sunk:
                words = tables.words[FLEET[number]]
                part = slice(words.start * 64, words.stop * 64)
                found = np.unique(explains[part][possible[part]])
                sets = _pack(possible[part] & (explains[part] == found[:, None]))
                steps.append(_Step(number, words, found, sets))
        return steps, explains, (1 << len(groups)) - 1

    def _free(self, step, fleets, skip=None, room=0, sunk=()):
        """Places left to a ship by the others, as bits.

        ``room``: for each fleet, the free cells that its style wants between two ships, besides the
        one of the rules. The ships sunk only matter then: the shots already exclude what touches them.
        """
        free = None
        for other, ship in enumerate((*fleets.T, *sunk)):
            if other != skip:
                row = self.tables.apart[room, ship, step.words]
                free = row if free is None else np.bitwise_and(free, row, out=free)
        return free

    def _fleets(self, steps, explains, everything, styles=None, belief=None, sunk=(), only_all=False):
        """Fleets that agree with the shots: all of them, or a weighted sample.

        Returns the fleets, their weights, their styles, and whether they are all there. With styles,
        a fleet is drawn with the style that placed it; ``belief`` is the weight of each style.
        ``only_all``: gives up as soon as they are too many to be listed.
        """
        limit = self.tuning.fleets
        weight = np.ones(1) if styles is None else belief
        count = len(weight)
        style = np.arange(count)
        tallies = []  # for each ship: the hits explained, and the weight of the places that do, per style
        for step in steps:
            if styles is None:
                mass = _popcount(step.sets).sum(axis=1)[:, None].astype(float)
            else:
                every = _popcount(step.sets).sum(axis=1)[:, None]
                liked = _popcount(step.sets[:, None] & styles.bits[None, :, step.words]).sum(axis=2)
                mass = liked * styles.liked[:, step.number] + (every - liked) * styles.other[:, step.number]
            tallies.append(list(zip(step.found.tolist(), mass)))

        @lru_cache(maxsize=None)
        def ways(number, left):
            """About how many ways the ships from this one on can explain the hits left, per style."""
            if number == len(steps):
                return np.full(count, float(left == 0))
            total = np.zeros(count)
            for value, size in tallies[number]:
                if value & ~left == 0:
                    total = total + size * ways(number + 1, left & ~value)
            return total

        fleets = np.zeros((len(weight), 0), np.int64)
        left = np.full(len(weight), everything)
        exact = True
        for number, step in enumerate(steps):
            if styles is None:
                free = self._free(step, fleets)
            else:
                free = self._free(step, fleets, None, styles.room[style], sunk)
            if free is None:
                free = np.full((len(fleets), step.sets.shape[1]), ~np.uint64(0))
            # With styles, the places that they prefer are counted apart from the others.
            if styles is None:
                parts, rate = [free], np.ones((len(fleets), 1))
            else:
                likes = styles.bits[style, step.words]
                parts = [free & likes, free & ~likes]
                rate = np.column_stack((styles.liked[style, step.number], styles.other[style, step.number]))
            states, state = np.unique(left, return_inverse=True)
            # One column for each set of hits that the ship may explain
            found = step.found.tolist()
            promise = np.zeros((len(states), count, len(found)))
            for column, value in enumerate(found):
                for row, hits in enumerate(states.tolist()):
                    if value & ~hits == 0:
                        promise[row, :, column] = ways(number + 1, hits & ~value)
            promise = promise[state, style]
            sizes = np.zeros((len(fleets), len(found), len(parts)), np.int64)
            for column in range(len(found)):
                rows = np.flatnonzero(promise[:, column])
                for part, places in enumerate(parts):
                    sizes[rows, column, part] = _popcount(places[rows] & step.sets[column]).sum(axis=1)
            shape, flat = sizes.shape, sizes.ravel()
            children = int(flat.sum())
            if children <= limit:
                pairs = np.repeat(np.arange(flat.size), flat)
                rank = np.arange(children) - np.repeat(np.cumsum(flat) - flat, flat)
                parent, column, part = np.unravel_index(pairs, shape)
                weight = weight[parent] * rate[parent, part]
            elif only_all:
                return fleets, weight, style, False
            else:
                exact = False
                unit = (promise[:, :, None] * rate[:, None] * weight[:, None, None]).ravel()  # one child
                ends = np.cumsum(unit * flat)
                slot = ends[-1] / limit
                ticks = (np.arange(limit) + self.rng.random()) * slot
                pairs = np.searchsorted(ends, ticks, "right")
                pairs = np.minimum(pairs, np.flatnonzero(unit * flat)[-1])
                size = flat[pairs]
                rank = (ticks - ends[pairs]) / unit[pairs] + size
                rank = np.clip(rank.astype(np.int64), 0, size - 1)
                parent, column, part = np.unravel_index(pairs, shape)
                weight = slot / promise[parent, column]
            if not len(parent):
                return fleets[:0], weight[:0], style[:0], exact
            words = np.stack(parts)[part, parent] & step.sets[column]
            child = step.words.start * 64 + _nth(words, _popcount(words), rank)
            fleets = np.column_stack((fleets[parent], child))
            left = left[parent] & ~explains[child]
            style = style[parent]
        return fleets, weight, style, exact

    def _sweep(self, steps, explains, everything, fleets, weight, style=None, belief=None, sunk=None):
        """Moves each ship in turn, and counts every place it could have taken.

        With styles, that of each fleet is then drawn again, from the places of its ships.
        """
        tables, styles = self.tables, self.styles
        fleets = fleets.copy()
        places = np.zeros(tables.total)
        opinion = 0
        kept = []
        for _ in range(self.tuning.sweeps):
            for number, step in enumerate(steps):
                if style is None:
                    free = self._free(step, fleets, number)
                else:
                    free = self._free(step, fleets, number, styles.room[style], sunk[0])
                if free is None:
                    free = np.full((len(fleets), step.sets.shape[1]), ~np.uint64(0))
                others = np.zeros(len(fleets), np.int64)
                for other in range(len(steps)):
                    if other != number:
                        others |= explains[fleets[:, other]]
                free &= step.sets[np.searchsorted(step.found, everything & ~others)]
                start = step.words.start * 64
                if style is None:
                    parts, rates = [free], [1.0]
                else:
                    likes = styles.bits[style, step.words]
                    parts = [free & likes, free & ~likes]
                    rates = [styles.liked[style, step.number], styles.other[style, step.number]]
                bits = [_popcount(part) for part in parts]
                sizes = [part.sum(axis=1) for part in bits]
                whole = sum(size * rate for size, rate in zip(sizes, rates))
                # Weighted count of each bit, one byte of the sets at a time, and one style at a time
                octets = free.view(np.uint8)
                columns = octets.shape[1]
                key = octets + np.arange(columns, dtype=np.int32) * 256
                if style is not None:
                    key += style[:, None].astype(np.int32) * (columns * 256)
                rows = 1 if style is None else len(belief)
                tally = np.bincount(key.ravel(), np.repeat(weight / whole, columns), rows * columns * 256)
                tally = (tally.reshape(rows, columns, 256) @ _BITS).reshape(rows, columns * 8)
                if style is not None:
                    tally = tally * styles.factor[:, start : start + columns * 8]
                places[start : start + columns * 8] += tally.sum(axis=0)
                draw = self.rng.random(len(fleets)) * whole
                if style is not None:
                    first = sizes[0] * rates[0]
                    second = (draw >= first) & (sizes[1] > 0) | (sizes[0] == 0)
                    draw = np.where(second, (draw - first) / rates[1], draw / rates[0])
                    free = np.where(second[:, None], parts[1], parts[0])
                    bits = [np.where(second[:, None], bits[1], bits[0])]
                    sizes = [np.where(second, sizes[1], sizes[0])]
                rank = np.clip(draw.astype(np.int64), 0, sizes[0] - 1)
                fleets[:, number] = start + _nth(free, bits[0], rank)
            if style is not None:
                share = styles.factors(_beside(fleets, sunk)) * belief
                ends = np.cumsum(share, axis=1)
                opinion = opinion + weight @ (share / ends[:, -1:])
                draw = self.rng.random(len(fleets)) * ends[:, -1]
                style = np.minimum((ends <= draw[:, None]).sum(axis=1), len(belief) - 1)
            kept.append(fleets.copy())
        probability = np.bincount(
            tables.cells.ravel(), np.repeat(places, tables.cells.shape[1]), CELLS + 1
        )[:CELLS]
        return (
            np.concatenate(kept),
            np.tile(weight, len(kept)) / len(kept),
            probability / self.tuning.sweeps,
            opinion / self.tuning.sweeps,
        )

    # ------------------------------------------------------------------ volley

    def choose(self, analysis, shots):
        """The cells to fire at together, the most valuable first."""
        cells, weight = analysis.cells, analysis.weight
        fired = np.append(analysis.fired, True)
        real = cells < CELLS
        alive = real & ~fired[cells]
        remaining = alive.sum(axis=2)
        touched = remaining < real.sum(axis=2)
        count = np.bincount(cells.ravel(), (alive * weight[:, None, None]).ravel(), CELLS + 1)
        # The frequency of a cell in the sample is replaced by its computed probability.
        ratio = np.divide(
            analysis.probability, count[:CELLS], out=np.zeros(CELLS), where=count[:CELLS] > 0
        )
        value = self._value(remaining, touched) * weight[:, None]
        gain = np.bincount(cells.ravel(), (alive * value[:, :, None]).ravel(), CELLS + 1)
        closed = analysis.fired.copy()
        tie = self.rng.random(CELLS) * 1e-9
        volley = []
        for _ in range(min(shots, CELLS - int(closed.sum()))):
            best = int(np.argmax(np.where(closed, -1.0, gain[:CELLS] * ratio + tie)))
            volley.append(best)
            closed[best] = True
            # Only the ships struck by this shot change the value of the next ones.
            fleet, ship, part = np.nonzero(cells == best)
            theirs, open_parts = cells[fleet, ship], alive[fleet, ship]
            gain -= np.bincount(
                theirs.ravel(), (open_parts * value[fleet, ship, None]).ravel(), CELLS + 1
            )
            alive[fleet, ship, part] = False
            remaining[fleet, ship] -= 1
            value[fleet, ship] = self._value(remaining[fleet, ship], True) * weight[fleet]
            gain += np.bincount(
                theirs.ravel(),
                (alive[fleet, ship] * value[fleet, ship, None]).ravel(),
                CELLS + 1,
            )
        return volley

    def _value(self, remaining, touched):
        """What one more hit on a ship is worth, from its parts not hit yet."""
        tuning = self.tuning
        value = 1 + tuning.discovery * ~np.asarray(touched, bool)
        return value + tuning.sinking * tuning.approach ** (remaining - 1.0)

    def volley(self, knowledge, shots):
        return self.choose(self.analyse(knowledge), shots)
