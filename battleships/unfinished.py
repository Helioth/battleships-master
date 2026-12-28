"""The battle in progress, kept from one start of the game to the next.

The file is encrypted like those of the exchange: it holds the place of the ships of the computer.
"""

import random
from pathlib import Path

from .database import default_path
from .exchange import decrypted, encrypted
from .game import COMPUTER, PLAYER, replay
from .rules import CELLS


def path():
    return default_path().with_name("unfinished.bsm")


def save(game, aims, helping):
    """Returns whether the battle is safe on the disk."""
    target = path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        data = encrypted([{"unfinished": game.record(), "aims": list(aims), "helping": helping}])
        temporary = target.with_suffix(".new")
        temporary.write_bytes(data)
        temporary.replace(target)
    except (OSError, ValueError):
        return False
    return True


def forget():
    Path(path()).unlink(missing_ok=True)


def load():
    """(game, shots placed but not fired, help shown) of the battle in progress, or None."""
    try:
        (entry,) = decrypted(path().read_bytes())
        game = replay(entry["unfinished"], random.getrandbits(64))
        aims = entry["aims"]
        free = set(range(CELLS)) - game.seas[COMPUTER].shots
        if game.turn != PLAYER or not free.issuperset(aims) or len(aims) > game.shots(PLAYER):
            aims = []
        return game, list(dict.fromkeys(aims)), entry["helping"] is True
    except (OSError, ValueError, LookupError, TypeError, AttributeError):
        return None
