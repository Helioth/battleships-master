"""Makes battleships/random_battles.csv: the random battles that every copy of the game starts with.

    python3 tests/random_start.py [battles, 1e14 by default]
"""

import csv
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from battleships.random_battles import LOWEST, SHAPE, START, Workers, powers  # noqa: E402


def main():
    wanted = float(sys.argv[1]) if len(sys.argv) > 1 else 10**14
    counts, workers, before = np.zeros(SHAPE, np.int64), Workers(), time.monotonic()
    workers.start()
    while counts.sum() < wanted:
        time.sleep(0.1)
        counts += workers.take()
    workers.stop()
    with START.open("w", newline="") as file:
        rows = ((score, *row) for score, row in enumerate(counts.T.tolist(), LOWEST))
        csv.writer(file, lineterminator="\n").writerows(rows)
    print(f"{powers(int(counts.sum()))} battles in {time.monotonic() - before:.0f} seconds")


if __name__ == "__main__":
    main()
