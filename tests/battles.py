"""Battles that end in no time, for the tests."""

import random

from battleships.game import COMPUTER, PLAYER, Game
from battleships.rules import CELLS, random_fleet


def battle(seed, engine="2.0", winner=PLAYER, first=None):
    """The winner knows where to fire, the other one fires at random."""
    rng = random.Random(f"player {seed}")  # not the fleet that the game draws
    game = Game(random_fleet(rng), first or rng.choice((PLAYER, COMPUTER)), seed, engine)
    while game.winner is None:
        side = game.turn
        target = game.seas[game.enemy(side)]
        left = [index for index in range(CELLS) if index not in target.shots]
        rng.shuffle(left)
        if side == winner:
            left.sort(key=lambda index: target.ship_on(index) is None or rng.random() < 0.5)
        game.fire(side, left[: game.shots(side)])
    assert game.winner == winner
    return game


def left_battle(seed, volleys=3, engine="2.0"):
    """A battle that nobody has won yet."""
    whole = battle(seed, engine)
    game = Game(whole.seas[PLAYER].fleet, whole.first, seed, engine, whole.seas[COMPUTER].fleet)
    for cells in whole.volleys[:volleys]:
        game.fire(game.turn, cells)
    return game


def assisted(game):
    game.assisted = True
    return game
