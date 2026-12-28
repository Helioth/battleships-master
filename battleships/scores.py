"""The score of a game.

The formula is the one of BattleShips Master 1.23, so that old and new scores compare.
The program and its documentation disagreed on the price of a turn; the value kept here (3)
is the one read in the program that made the old scores.
"""

from .rules import FLEET, SHIP_CELLS

BEST = 900  # the "maximum" that version 1.23 displayed

RATINGS = (
    (0, "Dreadful"),
    (100, "Very poor"),
    (200, "Poor"),
    (300, "Average"),
    (350, "Good"),
    (400, "Very good"),
    (500, "Excellent"),
    (600, "Exceptional"),
    (700, "Unique"),
    (800, "Almost impossible"),
)


def breakdown(winner_sea, winner_shots, loser_shots, computer_turns):
    """The parts of the score of the player who won, as (text, points).

    ``computer_turns``: number of volleys fired by the computer.
    """
    afloat = [number for number in range(len(FLEET)) if not winner_sea.is_sunk(number)]
    intact = [n for n in afloat if winner_sea.shots.isdisjoint(winner_sea.fleet[n])]
    cells_left = sum(len(ship - winner_sea.shots) for ship in winner_sea.fleet)
    return (
        ("Starting points", 40),
        ("Ships still afloat", 10 * sum(SHIP_CELLS[n] for n in afloat)),
        ("Ships never hit", 5 * sum(SHIP_CELLS[n] for n in intact)),
        ("Ship cells not hit", 5 * cells_left),
        ("Shots fired, compared with the computer", winner_shots - loser_shots),
        ("Turns of the computer", -3 * computer_turns),
        ("No ship lost", 100 if len(afloat) == len(FLEET) else 0),
    )


def total(parts):
    return sum(points for _, points in parts)


def rating(score):
    for limit, name in RATINGS:
        if score < limit:
            return name
    return "Unbelievable"


def rank(score, rows):
    """The place of a score in a list of scores."""
    return 1 + sum(row[0] > score for row in rows)


def statistics(values):
    """What SHSCORE displayed: number of games, average, and games by steps of 50 points."""
    steps = [[low, 0] for low in range(-100, 900, 50)]
    for value in values:
        steps[min(max((value + 100) // 50, 0), len(steps) - 1)][1] += 1
    average = round(sum(values) / len(values)) if values else 0
    return len(values), average, steps
