"""One game between the player and the computer, without any display."""

import random
from functools import cached_property

from .engines import DEFAULT, ENGINES
from .rules import CELLS, SHOTS_PER_SHIP, Sea
from .scores import breakdown, total

PLAYER, COMPUTER = "player", "computer"
WON, LOST, LEFT = "won", "lost", "left"  # how a battle ended, for the player


class Game:
    def __init__(self, player_fleet, first=PLAYER, seed=None, engine=DEFAULT, computer_fleet=None):
        rng = random.Random(seed)
        self.engine_name = engine
        self.seas = {PLAYER: Sea(player_fleet), COMPUTER: Sea(computer_fleet or ENGINES[engine].fleet(rng))}
        self.engine_seed = rng.getrandbits(64)
        self.first = first
        self.turn = first
        self.turns = {PLAYER: 0, COMPUTER: 0}
        self.winner = None
        self.volleys = []  # all of them, one side after the other
        self.assisted = False  # the player was shown where the enemy ships may be: no score

    @cached_property
    def engine(self):
        """Made when the computer first thinks, not with the battle: preparing its tables takes a while."""
        engine = ENGINES[self.engine_name].make(self.engine_seed)
        engine.turn = self.turns[COMPUTER]
        return engine

    @staticmethod
    def enemy(side):
        return COMPUTER if side == PLAYER else PLAYER

    def shots(self, side):
        """Number of shots of the next volley: four for each ship still afloat."""
        target = self.seas[self.enemy(side)]
        return min(SHOTS_PER_SHIP * self.seas[side].afloat, CELLS - len(target.shots))

    def fire(self, side, cells):
        """Fires a whole volley. Returns what happened: [(cell, hit)], [numbers of ships sunk]."""
        cells = list(cells)
        target = self.seas[self.enemy(side)]
        if self.winner or side != self.turn:
            raise ValueError("it is not the turn of this side")
        if len(set(cells)) != self.shots(side) or len(cells) != self.shots(side):
            raise ValueError(f"a volley of {self.shots(side)} shots is expected")
        if not target.shots.isdisjoint(cells) or not all(0 <= index < CELLS for index in cells):
            raise ValueError("a cell cannot be fired at")
        before = {number for number in range(6) if target.is_sunk(number)}
        results = [(index, target.receive(index)) for index in cells]
        sunk = [number for number in range(6) if target.is_sunk(number) and number not in before]
        self.turns[side] += 1
        self.volleys.append(sorted(cells))
        if target.afloat:
            self.turn = self.enemy(side)
        else:
            self.winner = side
        return results, sunk

    def analyse(self):
        """What the computer deduces. It only depends on what it is allowed to know."""
        return self.engine.analyse(self.seas[PLAYER].knowledge())

    def score(self):
        """Parts of the score of the player, once the game is won."""
        if self.winner != PLAYER:
            raise ValueError("only a game won by the player has a score")
        return breakdown(
            self.seas[PLAYER],
            len(self.seas[COMPUTER].shots),
            len(self.seas[PLAYER].shots),
            self.turns[COMPUTER],
        )

    def points(self):
        return total(self.score())

    @property
    def result(self):
        """A battle without a winner was left by the player."""
        return {PLAYER: WON, COMPUTER: LOST, None: LEFT}[self.winner]

    def record(self):
        """The whole battle, with nothing but texts, numbers and lists."""
        record = {
            "engine": self.engine_name,
            "first": self.first,
            "fleets": [[sorted(ship) for ship in self.seas[side].fleet] for side in (PLAYER, COMPUTER)],
            "volleys": self.volleys,
        }
        return record | {"assisted": True} if self.assisted else record


def replay(record, seed=0):
    """The battle of a record, played again with all the rules. ValueError if they were broken.

    It may be continued: ``seed`` is then that of the next shots of the computer.
    """
    if record["engine"] not in ENGINES or record["first"] not in (PLAYER, COMPUTER):
        raise ValueError("unknown engine or side")
    numbers = [*(ship for fleet in record["fleets"] for ship in fleet), *record["volleys"]]
    if not all(type(index) is int for cells in numbers for index in cells):
        raise ValueError("a cell is a whole number")
    own, enemy = record["fleets"]
    game = Game(own, record["first"], seed, record["engine"], enemy)
    for cells in record["volleys"]:
        game.fire(game.turn, cells)
    game.assisted = record.get("assisted") is True
    return game
