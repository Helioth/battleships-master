"""The engines that the player may choose. docs/ENGINE.md explains them and their ratings."""

from collections.abc import Callable
from dataclasses import dataclass

from .engine import Engine, Tuning, balanced_fleet, hidden_fleet
from .engine_v1 import EngineV1
from .rules import random_fleet


@dataclass(frozen=True)
class Choice:
    make: Callable
    fleet: Callable  # how the computer hides its own ships
    rating: int  # with the rules of this version, where the ships can be turned
    text: str
    offered: bool = True  # or only known for the battles already played against it


def guessing(seed):
    return Engine(seed, Tuning(habits=True))


ENGINES = {
    "2.2": Choice(
        guessing,
        balanced_fleet,
        1095,
        "Works out the probability that each cell holds a ship, then chooses all the shots of a turn together. "
        "Guesses during the battle whether you have a habit: ships near the edges, well apart… "
        "Hides its own ships where they are hard to find, even for a player who knows how it does.",
    ),
    "2.1": Choice(guessing, hidden_fleet, 1100, "The same, but easier to find for a player who knows it.", False),
    "2.0": Choice(Engine, hidden_fleet, 1115, "The same, but supposes that ships are placed at random.", False),
    "1.22": Choice(
        EngineV1,
        random_fleet,
        950,
        "The original of 1997, with the same rules. It looks at the sea from its four sides "
        "to find the ships that are turned.",
    ),
}
OFFERED = {name: engine for name, engine in ENGINES.items() if engine.offered}
DEFAULT = "2.2"
