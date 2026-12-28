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
3. A volley is fired in one go, without seeing the result of its first shots. The shots are
   therefore chosen together (``choose``): each one is the most valuable *given the
   previous ones*, fleet by fleet. Finding a new ship and finishing a wounded one are both
   worth more than one more hit, since each ship sunk takes four shots from the enemy.
"""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .rules import CELLS, FLEET, SHAPES, around, placements, random_fleet

KINDS = tuple(SHAPES)


@dataclass(frozen=True)
class Tuning:
    """What a shot is worth, on top of the hit itself. Chosen by games of the engine against itself."""

    fleets: int = 4000  # size of the sample when the fleets are too many to be all listed
    sweeps: int = 2
    discovery: float = 6.0  # first hit on a ship
    sinking: float = 2.0  # last hit on a ship
    approach: float = 0.5  # share of it kept by each hit further from the last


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
        halo = np.zeros((self.total, CELLS + 1), bool)
        self.cells = np.full((self.total, max(map(len, SHAPES.values()))), CELLS, np.int16)
        self.real = np.zeros(self.total, bool)
        for kind in KINDS:
            for number, ship in enumerate(lists[kind], self.words[kind].start * 64):
                halo[number, list(around(ship))] = True
                self.cells[number, : len(ship)] = sorted(ship)
                self.real[number] = True
        self.length = (self.cells < CELLS).sum(axis=1)
        touching = np.zeros((self.total, self.total), bool)
        for part in self.cells.T:
            touching |= halo[:, part]
        self.halo = halo
        # apart[a], bit b: ships a and b can be in the same sea
        self.apart = _pack(~touching)


def _pack(flags):
    return np.packbits(flags, axis=-1, bitorder="little").view("<u8")


_ONES = np.array([bin(value).count("1") for value in range(256)], np.uint8)
# _NTH[value, n]: position of the nth bit set in a byte
_NTH = np.zeros((256, 8), np.uint8)
for _value in range(256):
    for _n, _bit in enumerate(bit for bit in range(8) if _value >> bit & 1):
        _NTH[_value, _n] = _bit
_BITS = np.unpackbits(np.arange(256, dtype=np.uint8)[:, None], axis=1, bitorder="little")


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


@dataclass
class _Step:
    """The places of one ship, sorted by the hits that they would explain."""

    words: slice
    found: np.ndarray
    sets: np.ndarray


@lru_cache(maxsize=2)
def _tables(rotation):
    return _Tables(rotation)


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

    @property
    def chances(self):
        """The probabilities worth showing: those of the cells not fired at yet."""
        return self.probability * ~self.fired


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


class Engine:
    def __init__(self, rng=None, tuning=Tuning(), rotation=True):
        self.rng = rng if isinstance(rng, np.random.Generator) else np.random.default_rng(rng)
        self.tuning = tuning
        self.tables = _tables(rotation)
        self.turn = 0  # as engine 1.22, which counts its volleys; not used here

    # ------------------------------------------------------------------ probabilities

    def analyse(self, knowledge):
        tables = self.tables
        sunk = {number for number, _ in knowledge.sunk}
        ships = tuple(number for number in range(len(FLEET)) if number not in sunk)
        fired = np.zeros(CELLS, bool)
        fired[list(knowledge.fired)] = True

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
        everything = (1 << len(groups)) - 1

        # For each ship afloat: the hits that it can explain, and by which placements.
        steps = []
        for number in ships:
            words = tables.words[FLEET[number]]
            part = slice(words.start * 64, words.stop * 64)
            found = np.unique(explains[part][possible[part]])
            sets = _pack(possible[part] & (explains[part] == found[:, None]))
            steps.append(_Step(words, found, sets))
        fleets, weight, exact = self._fleets(steps, explains, everything)
        if not len(weight):
            raise ValueError("no fleet agrees with these shots")
        count = float(weight.sum())
        twins = sum(FLEET[number] == "Destroyer" for number in ships) == 2
        weight = weight / count
        if exact:
            probability = np.bincount(
                tables.cells[fleets].ravel(),
                np.repeat(weight, fleets.shape[1] * tables.cells.shape[1]),
                CELLS + 1,
            )[:CELLS]
        else:
            fleets, weight, probability = self._sweep(steps, explains, everything, fleets, weight)
        return Analysis(
            probability=np.clip(probability, 0, 1),
            exact=exact,
            count=count / 2 if twins else count,
            cells=tables.cells[fleets],
            weight=weight,
            fired=fired,
            ships=ships,
        )

    def _free(self, step, fleets, skip=None):
        """Places left to a ship by the others, as bits."""
        free = None
        for other, ship in enumerate(fleets.T):
            if other != skip:
                row = self.tables.apart[ship, step.words]
                free = row if free is None else np.bitwise_and(free, row, out=free)
        return free

    def _fleets(self, steps, explains, everything):
        """Fleets that agree with the shots: all of them, or a weighted sample."""
        limit = self.tuning.fleets
        tallies = [
            list(zip(step.found.tolist(), _popcount(step.sets).sum(axis=1).tolist()))
            for step in steps
        ]

        @lru_cache(maxsize=None)
        def ways(number, left):
            """About how many ways the ships from this one on can explain the hits left."""
            if number == len(steps):
                return float(left == 0)
            return sum(
                size * ways(number + 1, left & ~value)
                for value, size in tallies[number]
                if value & ~left == 0
            )

        fleets = np.zeros((1, 0), np.int64)
        weight = np.ones(1)
        left = np.full(1, everything)
        exact = True
        for number, step in enumerate(steps):
            free = self._free(step, fleets)
            if free is None:
                free = np.full((1, step.sets.shape[1]), ~np.uint64(0))
            states, state = np.unique(left, return_inverse=True)
            # One column for each set of hits that the ship may explain
            sizes = np.zeros((len(fleets), len(step.found)), np.int64)
            promise = np.zeros((len(states), len(step.found)))
            for column, value in enumerate(step.found.tolist()):
                for row, hits in enumerate(states.tolist()):
                    if value & ~hits == 0:
                        promise[row, column] = ways(number + 1, hits & ~value)
                rows = np.flatnonzero(promise[state, column])
                sizes[rows, column] = _popcount(free[rows] & step.sets[column]).sum(axis=1)
            children = int(sizes.sum())
            if children <= limit:
                pairs = np.repeat(np.arange(sizes.size), sizes.ravel())
                rank = np.arange(children) - np.repeat(
                    np.cumsum(sizes.ravel()) - sizes.ravel(), sizes.ravel()
                )
                parent, column = np.divmod(pairs, len(step.found))
                weight = weight[parent]
            else:
                exact = False
                unit = (promise[state] * weight[:, None]).ravel()  # one child of each pair
                ends = np.cumsum(unit * sizes.ravel())
                slot = ends[-1] / limit
                ticks = (np.arange(limit) + self.rng.random()) * slot
                pairs = np.searchsorted(ends, ticks, "right")
                pairs = np.minimum(pairs, np.flatnonzero(unit * sizes.ravel())[-1])
                size = sizes.ravel()[pairs]
                rank = (ticks - ends[pairs]) / unit[pairs] + size
                rank = np.clip(rank.astype(np.int64), 0, size - 1)
                parent, column = np.divmod(pairs, len(step.found))
                weight = slot / promise[state[parent], column]
            if not len(parent):
                return fleets[:0], weight[:0], exact
            words = free[parent] & step.sets[column]
            child = step.words.start * 64 + _nth(words, _popcount(words), rank)
            fleets = np.column_stack((fleets[parent], child))
            left = left[parent] & ~explains[child]
        return fleets, weight, exact

    def _sweep(self, steps, explains, everything, fleets, weight):
        """Moves each ship in turn, and counts every place it could have taken."""
        tables = self.tables
        fleets = fleets.copy()
        places = np.zeros(tables.total)
        kept = []
        for _ in range(self.tuning.sweeps):
            for number, step in enumerate(steps):
                free = self._free(step, fleets, number)
                if free is None:
                    free = np.full((len(fleets), step.sets.shape[1]), ~np.uint64(0))
                others = np.zeros(len(fleets), np.int64)
                for other in range(len(steps)):
                    if other != number:
                        others |= explains[fleets[:, other]]
                free &= step.sets[np.searchsorted(step.found, everything & ~others)]
                bits = _popcount(free)
                size = bits.sum(axis=1)
                # Weighted count of each bit, one byte of the sets at a time
                octets = free.view(np.uint8)
                columns = octets.shape[1]
                share = np.repeat(weight / size, columns)
                tally = np.bincount(
                    (octets + np.arange(columns, dtype=np.int32) * 256).ravel(), share, columns * 256
                )
                start = step.words.start * 64
                places[start : start + columns * 8] += (tally.reshape(columns, 256) @ _BITS).ravel()
                rank = (self.rng.random(len(fleets)) * size).astype(np.int64)
                fleets[:, number] = start + _nth(free, bits, rank)
            kept.append(fleets.copy())
        probability = np.bincount(
            tables.cells.ravel(), np.repeat(places, tables.cells.shape[1]), CELLS + 1
        )[:CELLS]
        return (
            np.concatenate(kept),
            np.tile(weight, len(kept)) / len(kept),
            probability / self.tuning.sweeps,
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
