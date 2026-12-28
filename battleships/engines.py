"""The engines that the player may choose. docs/ENGINE.md explains them and their ratings."""

from collections.abc import Callable
from dataclasses import dataclass

from .engine import Engine, hidden_fleet
from .engine_v1 import EngineV1
from .rules import random_fleet


@dataclass(frozen=True)
class Choice:
    make: Callable
    fleet: Callable  # how the computer hides its own ships
    rating: int  # with the rules of this version, where the ships can be turned
    text: str


ENGINES = {
    "2.0": Choice(
        Engine,
        hidden_fleet,
        1115,
        "Works out the probability that each cell holds a ship, then chooses all the shots of a turn together. "
        "Hides its own ships where they are hard to find.",
    ),
    "1.22": Choice(
        EngineV1,
        random_fleet,
        950,
        "The original of 1997, with the same rules. It looks at the sea from its four sides "
        "to find the ships that are turned.",
    ),
}
DEFAULT = "2.0"
