"""How people hide their ships.

Nobody places a fleet entirely at random. Some like the edges, others keep away from them, or put
everything in one part of the sea. Each habit is described here by the places that it prefers; most
of the ships follow it, not all of them. One habit is about the room left between the ships. The
engine supposes that a fleet was placed either at random or with one of these habits, and lets the
shots tell which one is likely (see ``engine.py``).
"""

from dataclasses import dataclass

import numpy as np

from .rules import SIZE

FOLLOW = 0.75  # share of the ships that follow the habit of their owner
AT_RANDOM = 0.5  # share of the fleets supposed to have no habit at all
ROOM = 2  # the most that a habit wants between two ships


@dataclass(frozen=True)
class Habit:
    name: str  # “the ships are…”
    share: float  # among the fleets that have a habit, in proportion
    places: np.ndarray  # for each placement, whether the habit likes it
    room: int = 0  # free cells between two ships, besides the one of the rules


def habits(cells):
    """All the habits, for placements given as rows of cells; the cells out of the sea are ignored."""
    real = cells < SIZE * SIZE
    x, y = cells % SIZE, cells // SIZE
    left, top = (np.where(real, part, SIZE).min(axis=1) for part in (x, y))
    right, bottom = (SIZE - 1 - np.where(real, part, -1).max(axis=1) for part in (x, y))
    edge = np.minimum(np.minimum(left, right), np.minimum(top, bottom))
    width, height = SIZE - left - right, SIZE - top - bottom

    def inside(x, y, columns, rows):
        """In this part of the sea, whose top left corner is (x, y)."""
        return (left >= x) & (top >= y) & (right >= SIZE - x - columns) & (bottom >= SIZE - y - rows)

    corners = np.any([inside(x, y, 6, 6) for x in (0, 14) for y in (0, 14)], axis=0)
    found = [
        Habit("near the edges", 3, edge == 0),
        Habit("near the edges", 3, edge <= 1),
        Habit("near the left edge", 0.75, left <= 1),
        Habit("near the right edge", 0.75, right <= 1),
        Habit("near the top edge", 0.75, top <= 1),
        Habit("near the bottom edge", 0.75, bottom <= 1),
        Habit("in the corners", 1, corners),
        Habit("away from the edges", 1.5, edge >= 2),
        Habit("away from the edges", 1.5, edge >= 4),
        Habit("in the left half", 0.5, inside(0, 0, 10, 20)),
        Habit("in the right half", 0.5, inside(10, 0, 10, 20)),
        Habit("in the top half", 0.5, inside(0, 0, 20, 10)),
        Habit("in the bottom half", 0.5, inside(0, 10, 20, 10)),
        Habit("mostly horizontal", 1, width > height),
        Habit("mostly vertical", 1, height > width),
        # What people often take for chance
        Habit("well apart", 2, np.zeros(len(cells), bool), room=1),
        Habit("well apart", 1, np.zeros(len(cells), bool), room=2),
    ]
    rows, columns = ("top", "middle", "bottom"), ("left", "centre", "right")
    for row, across in enumerate(rows):
        for column, along in enumerate(columns):
            name = "in the centre" if row == column == 1 else f"in the {across} {along}"
            found.append(Habit(name, 0.33, inside(5 * column, 5 * row, 10, 10)))
    return found
