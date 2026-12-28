"""The statistics of a player and their rating, from their battles. docs/GAME.md explains them."""

from __future__ import annotations  # for Python 3.9

import math
from typing import NamedTuple

from .engines import ENGINES
from .game import LEFT, PLAYER, WON

# With equal engines, the side that starts wins 67.5 % ± 1.5 of the battles (1,000 battles):
# as if its rating were higher by this number of points.
START = 125
RECENT = 50  # the rating is that of the last battles, so that it follows the progress of the player
SETTLED = 20  # before that many battles, it is highly inaccurate
# What is supposed of a player who has not played yet: about the level of the engines.
USUAL, SPREAD = 1000, 200
SLOPE = math.log(10) / 400


class Rating(NamedTuple):
    value: int
    error: int
    battles: int

    @property
    def settled(self):
        return self.battles >= SETTLED


def expected(gap):
    """Share of the battles won with a rating higher by this gap."""
    return 1 / (1 + 10 ** (-gap / 400))


def counted(battles):
    """Those that count in the rating: without help, against an engine whose rating is known."""
    return [battle for battle in battles if not battle.assisted and battle.engine in ENGINES]


def rating(battles):
    """The rating that explains best the last results, or None without any battle."""
    recent = counted(battles)[-RECENT:]
    if not recent:
        return None
    results = [
        (ENGINES[battle.engine].rating + (-START if battle.first == PLAYER else START), battle.result == WON)
        for battle in recent
    ]
    low, high = 0.0, 3000.0
    while high - low > 0.1:
        middle = (low + high) / 2
        surprise = sum(won - expected(middle - level) for level, won in results)
        if SLOPE * surprise > (middle - USUAL) / SPREAD**2:
            low = middle
        else:
            high = middle
    known = 1 / SPREAD**2
    for level, _ in results:
        chance = expected(low - level)
        known += SLOPE**2 * chance * (1 - chance)
    return Rating(round(low), round(1 / math.sqrt(known)), len(recent))


def progress(battles, last=100):
    """The rating after each of the last battles, for a chart."""
    battles = counted(battles)
    return [rating(battles[:end]).value for end in range(max(1, len(battles) - last + 1), len(battles) + 1)]


class Statistics(NamedTuple):
    battles: int  # without help; the five next ones too
    won: int
    lost: int  # those that were left included
    left: int
    streak: int  # battles won in a row, now and at best
    best_streak: int
    assisted: int
    best: int | None
    average: int | None
    volleys: float | None  # to win a battle
    accuracy: float | None  # share of the shots that hit


def share(statistics):
    """Share of the battles won, or None."""
    return statistics.won / statistics.battles if statistics.battles else None


def statistics(battles):
    own = [battle for battle in battles if not battle.assisted]
    won = [battle for battle in own if battle.result == WON]
    points = [battle.points for battle in won if battle.points is not None]
    lengths = [battle.volleys for battle in won if battle.volleys]
    shots = sum(battle.shots or 0 for battle in own)
    streak = best = 0
    for battle in own:
        streak = streak + 1 if battle.result == WON else 0
        best = max(best, streak)
    return Statistics(
        battles=len(own),
        won=len(won),
        lost=len(own) - len(won),
        left=sum(battle.result == LEFT for battle in own),
        streak=streak,
        best_streak=best,
        assisted=len(battles) - len(own),
        best=max(points, default=None),
        average=round(sum(points) / len(points)) if points else None,
        volleys=sum(lengths) / len(lengths) if lengths else None,
        accuracy=sum(battle.hits or 0 for battle in own) / shots if shots else None,
    )
