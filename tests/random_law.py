"""Makes tests/random_law.csv: the exact probability of each score when both sides play at random.

    python3 tests/random_law.py        (GCC, about 15 seconds)

The random battles of the game are compared with it. Each line is a score, then its probability for
the side that starts and for the other one. Zero: this score is impossible.
"""

import subprocess
import sys
import tempfile
from math import comb
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from battleships.rules import CELLS, SHIP_CELLS  # noqa: E402

ALL = 2 ** len(SHIP_CELLS) - 1  # a set of ships is a number of six bits
WATER = CELLS - sum(SHIP_CELLS)


def ships(chosen):
    return [size for number, size in enumerate(SHIP_CELLS) if chosen >> number & 1]


def ways(total, chosen):
    return comb(total, chosen) if 0 <= chosen <= total else 0


def unfinished(chosen):
    """[k]: number of ways to hit k cells of these ships without sinking any."""
    result = [1]
    for size in ships(chosen):
        longer = [0] * (len(result) + size)
        for hits, number in enumerate(result):
            for more in range(size):
                longer[hits + more] += number * comb(size, more)
        result = longer
    return result


UNFINISHED = [unfinished(chosen) for chosen in range(ALL + 1)]
SUNK = [sum(ships(chosen)) for chosen in range(ALL + 1)]
# [sunk][shots / 4]: number of ways to fire so many shots that sink exactly these ships
SEAS = [
    [
        sum(number * ways(WATER, shots - SUNK[sunk] - hits) for hits, number in enumerate(UNFINISHED[ALL ^ sunk]))
        for shots in range(0, CELLS + 1, 4)
    ]
    for sunk in range(ALL + 1)
]


def volleys():
    """What each volley can sink, with its probability: whole numbers until the last division."""
    start, number = np.zeros((2, ALL + 1, CELLS // 4 + 1, 7), np.int32)
    following, chances = [], []
    for sunk in range(ALL):
        for quarter in range(CELLS // 4):
            shots = 4 * quarter
            for afloat in range(1, 7) if SEAS[sunk][quarter] else ():
                after = min(shots + 4 * afloat, CELLS)
                start[sunk, quarter, afloat] = len(following)
                whole, total = SEAS[sunk][quarter] * comb(CELLS, after) * comb(after, shots), 0
                more = others = ALL ^ sunk
                while True:  # all the sets of ships still afloat
                    # Among the shots of the sea reached, those that were already fired
                    before = sum(
                        count * ways(after - SUNK[sunk | more], shots - SUNK[sunk] - hits)
                        for hits, count in enumerate(UNFINISHED[more])
                    )
                    part = SEAS[sunk | more][after // 4] * before * comb(CELLS, shots)
                    if part:
                        total += part
                        following.append(sunk | more)
                        chances.append(part / whole)
                    if not more:
                        break
                    more = (more - 1) & others
                assert total == whole, "the probabilities do not add up to 1"
                number[sunk, quarter, afloat] = len(following) - start[sunk, quarter, afloat]
    return {"start": start, "number": number, "next": np.array(following, np.int32), "chance": np.array(chances)}


def bonus():
    """[sunk][shots / 4][n]: probability that ships never hit and cells not hit are worth 5 n points."""
    result = np.zeros((ALL + 1, CELLS // 4 + 1, 2 * sum(SHIP_CELLS) + 1))
    for sunk in range(ALL):
        found = {(0, 0): 1}  # (cells hit, value): number of ways
        for size in ships(ALL ^ sunk):
            longer = {}
            for (hits, value), number in found.items():
                for more in range(size):
                    key = hits + more, value + size - more + (0 if more else size)
                    longer[key] = longer.get(key, 0) + number * comb(size, more)
            found = longer
        for quarter, whole in enumerate(SEAS[sunk]):
            for (hits, value), number in found.items() if whole else ():
                result[sunk, quarter, value] += number * ways(WATER, 4 * quarter - SUNK[sunk] - hits) / whole
    return result


def main():
    here = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as folder:
        for name, table in {**volleys(), "bonus": bonus()}.items():
            table.tofile(Path(folder) / name)
        command = ["gcc", "-O3", "-ffast-math", "-march=native", "-fopenmp", "-Wall", "-Wextra"]
        subprocess.run([*command, here.with_suffix(".c"), "-o", "law"], cwd=folder, check=True)
        law = subprocess.run(["./law"], cwd=folder, check=True, capture_output=True, text=True).stdout
    here.with_suffix(".csv").write_text(law)
    table = np.array([[float(value) for value in line.split(",")] for line in law.splitlines()])
    scores, first, second = table.T
    possible = scores[first + second > 0]
    print(f"{len(possible)} scores, from {possible[0]:.0f} to {possible[-1]:.0f}; sum {first.sum() + second.sum():.12f}")
    print(f"average {scores @ (first + second):.6f}; {first.sum():.6%} won by the side that starts")


if __name__ == "__main__":
    main()
