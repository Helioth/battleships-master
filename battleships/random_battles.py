"""Battles where both sides place their ships and fire at random: how likely is each score?

The player always starts. These battles tell what chance alone gives, to compare with the high scores.
A small library without any dependency, made from random_battles.c, plays them together by thousands of
billions; on the computers that it does not know, NumPy plays them one by one. docs/GAME.md explains
the figures.
"""

from __future__ import annotations  # for Python 3.9

import csv
import ctypes
import math
import mmap
import os
import platform
import secrets
import threading
import time
from pathlib import Path
from typing import NamedTuple

import numpy as np

from .rules import CELLS, SHIP_CELLS, SHOTS_PER_SHIP
from .scores import by_steps

# The lowest and the highest scores that a winner can have; tests/random_law.py finds them.
LOWEST, HIGHEST = -314, 948
# Those that the player cannot have: the lowest ones are for the computer, who does not start.
IMPOSSIBLE = {*range(LOWEST, -290), 926, 930, 934, 937, 938, 941, 942, 943, 945, 946, 947}
SHAPE = 2, HIGHEST - LOWEST + 1  # battles won by the player, then those won by the computer; each score
START = Path(__file__).with_name("random_battles.csv")  # the battles already played when the game is installed
LIBRARY = Path(__file__).with_name("random_battles-x86_64.so")
FULL = 9 * 10**18  # battles: the numbers of the table have 64 bits
PAUSE = 0.1  # least time between two passes, in seconds
RAISED = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


def starting_counts():
    """(score, battles won by the player with it, battles won by the computer with it), for each score."""
    with START.open(newline="") as file:
        return [tuple(map(int, row)) for row in csv.reader(file)]


# ---------------------------------------------------------------------- playing


def _library():
    """The library, or None if this computer cannot run it."""
    address, whole = ctypes.c_void_p, ctypes.c_int64
    try:
        known = set(Path("/proc/cpuinfo").read_text().split())
        if platform.machine() != "x86_64" or not {"avx2", "fma"} <= known:
            return None
        library = ctypes.CDLL(str(LIBRARY))
        for name, result, *arguments in (
            ("pass_memory", whole),
            ("own_memory", whole),
            ("prepare", None, address),
            ("begin", None, address, ctypes.c_uint64, whole),
            ("play", None, address, address),
            ("next", ctypes.c_int, address),
            ("halt", None, address),
        ):
            function = getattr(library, name)
            function.restype, function.argtypes = result, arguments
    except (OSError, AttributeError):
        return None
    return library


FAST = _library()


def _zeros(size):
    """Memory filled with zeros, in large pages if the system has some: the passes are then 4 % shorter."""
    memory = mmap.mmap(-1, size, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS)
    try:
        memory.madvise(mmap.MADV_HUGEPAGE)
    except (AttributeError, OSError):
        pass
    return np.frombuffer(memory, np.int64)


class Together:
    """Passes of the library: some threads share the battles, all played at the same time."""

    # Of a pass. Ten times more battles take hardly longer, but the table would be full after two days
    MOST = 10**13

    def __init__(self, players):
        self.memory = _zeros(FAST.pass_memory())
        self.own = [np.zeros(FAST.own_memory() // 8, np.int64) for _ in range(players)]
        FAST.prepare(self.memory.ctypes.data)

    @staticmethod
    def players():
        return max(1, (os.cpu_count() or 1) // 2)

    def begin(self, seed, battles):
        FAST.begin(self.memory.ctypes.data, seed, battles)

    def play(self, player):
        """Takes a part of the present step, until nothing is left of it."""
        FAST.play(self.memory.ctypes.data, self.own[player].ctypes.data)

    def next(self):
        """When all the players are back: goes to the next step. False at the end of the pass."""
        return bool(FAST.next(self.memory.ctypes.data))

    def halt(self):
        """Makes the players come back at once: the pass is lost, and no other one can begin."""
        FAST.halt(self.memory.ctypes.data)

    def counts(self):
        """The scores of the pass, once it is over."""
        found = np.zeros(SHAPE, np.int64)
        for own in self.own:
            table = own[: found.size].reshape(SHAPE)
            found += table
            table[:] = 0
        return found


class OneByOne:
    """The same with NumPy, for the other computers: a single thread, that plays the battles one by one."""

    MOST = 2**16  # NumPy works on tables of this size: they must stay small

    def __init__(self, _players):
        self.found = np.zeros(SHAPE, np.int64)

    @staticmethod
    def players():
        return 1

    def begin(self, seed, battles):
        self.seed, self.battles = seed, battles

    def play(self, _player):
        self.found = play_with_numpy(self.seed, self.battles)

    def next(self):
        return False

    def halt(self):
        pass

    def counts(self):
        return self.found


TEAM = Together if FAST else OneByOne


def _sea(rng, battles):
    """When each part of the ships is hit, from 0 to 399, and when each ship is sunk.

    With shots at random the place of the ships does not matter, only this order.
    """
    parts = np.array([rng.integers(k, CELLS, battles, np.int16) for k in range(sum(SHIP_CELLS))])
    swapped = parts.copy()  # the first steps of a shuffle of the shots
    for k in range(len(parts) - 2, -1, -1):
        np.copyto(parts[k + 1 :], np.int16(k), where=parts[k + 1 :] == swapped[k])
    ends = np.cumsum(SHIP_CELLS)
    return parts, np.array([parts[end - size : end].max(axis=0) for end, size in zip(ends, SHIP_CELLS)])


def play_with_numpy(seed, battles):
    rng = np.random.default_rng(seed)
    parts, sunk = map(np.array, zip(_sea(rng, battles), _sea(rng, battles)))
    # Both sides fire all their shots until the first ship is sunk
    turns = np.array([sunk.min(axis=(0, 1)) // (SHOTS_PER_SHIP * len(SHIP_CELLS))] * 2)
    fired = turns * SHOTS_PER_SHIP * len(SHIP_CELLS)  # shots received by each side
    playing, second = np.ones(battles, bool), np.zeros(battles, bool)
    while playing.any():
        for side in (0, 1):
            other = 1 - side
            afloat = (sunk[side] >= fired[side]).sum(axis=0, dtype=np.int16)
            fired[other] = np.minimum(fired[other] + SHOTS_PER_SHIP * afloat * playing, CELLS)
            turns[side] += playing
            won = playing & (sunk[other].max(axis=0) < fired[other])
            second |= won & (side == 1)
            playing &= ~won
    # The score of the winner: see scores.py
    winner, every = second.astype(np.intp), np.arange(battles)
    received = fired[winner, every]
    hit = np.where(second, parts[1], parts[0]) < received
    score = 40 + fired[1 - winner, every].astype(int) - received - 3 * turns[1 - winner, every]
    lost, start = np.zeros(battles, bool), 0
    for size in SHIP_CELLS:
        hits = hit[start : start + size].sum(axis=0)
        start += size
        score += 5 * (size - hits) + 5 * size * (hits == 0) + 10 * size * (hits < size)
        lost |= hits == size
    score += 100 * ~lost
    return np.bincount(winner * SHAPE[1] + score - LOWEST, minlength=2 * SHAPE[1]).reshape(SHAPE)


class Workers:
    """Plays battles in the background, on half of the processors, whenever nothing else needs them.

    ``gently``: a single battle at first, then ten times more each second, to see the result take shape.
    """

    def __init__(self, gently=False):
        self.most = 1 if gently else TEAM.MOST  # battles of the next pass
        self.lock = threading.Lock()
        self.new = np.zeros(SHAPE, np.int64)  # the battles not taken yet
        self.threads = []
        self.stopped = None  # tells the threads of the last start to come back
        self.team = None

    @property
    def running(self):
        return self.stopped is not None and not self.stopped.is_set()

    def start(self):
        if self.running:
            return
        number = TEAM.players()
        self.stopped, self.over, self.began = threading.Event(), False, 0.0
        self.meeting = threading.Barrier(number, self._between)
        self.threads = [threading.Thread(target=self._work, args=(player,), daemon=True) for player in range(number)]
        for thread in self.threads:
            thread.start()

    def _work(self, player):
        self.meeting.wait()
        # Not sooner: what comes before a pass cannot be stopped, and a busy computer would make it last
        try:
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 19)  # this thread only
        except OSError:
            pass
        while not self.over:
            self.team.play(player)
            self.meeting.wait()

    def _between(self):
        """What the last thread to come back does while the other ones wait: the next step, or the next pass."""
        if self.team is None:
            self.team = TEAM(self.meeting.parties)
        elif not self.stopped.is_set():
            if self.team.next():
                return
            counts = self.team.counts()
            with self.lock:
                self.new += counts
            self.stopped.wait(PAUSE - (time.monotonic() - self.began))
            self.most = min(TEAM.MOST, self.most * 10 ** min(1, time.monotonic() - self.began))
        if self.stopped.is_set():
            self.over, self.team = True, None
        else:
            self.began = time.monotonic()
            self.team.begin(secrets.randbits(64), int(self.most))

    def stop(self):
        """The battles of the pass that was not over are lost."""
        if self.running:
            self.stopped.set()
            team = self.team
            if team:
                team.halt()
            for thread in self.threads:
                thread.join()

    def take(self):
        """The battles played since the last call."""
        with self.lock:
            new, self.new = self.new, np.zeros(SHAPE, np.int64)
        return new


# ---------------------------------------------------------------------- figures


def powers(number, digits=3, zeros=True):
    """A number too large or too small to be read at once: “1.20 × 10¹²”, or “1.2 × 10¹²” without the last zeros.

    The other ones are rounded to a whole number.
    """
    sign, number = "\u2212" if number < 0 else "", abs(number)
    rounded, exponent = f"{number:.{digits - 1}e}".split("e")
    if number < 10**6 and int(exponent) >= 0:
        return f"{sign}{number:,.0f}"
    power = "10" + str(int(exponent)).translate(RAISED)
    if math.isclose(number, 10.0 ** int(exponent), rel_tol=1e-12):
        return sign + power
    return f"{sign}{rounded if zeros else format(float(rounded), 'g')} × {power}"


def probability(value, decimals=4):
    """“16.9373%”; under 1%, as a power of ten too: “0.0077% (7.7 × 10⁻³%)”, or without the zeros that are left."""
    percentage, power = f"{value:.{decimals}%}", f"{powers(100 * value, 2)}%"
    if value >= 0.01:
        return percentage
    if value >= 10 ** -(decimals + 2):
        return f"{percentage} ({power})"
    return power if value else "never seen"


class Figures(NamedTuple):
    battles: int
    won: float  # share of the battles won by the player; what follows is only about them
    average: float
    lowest: int
    highest: int
    seen: int  # number of different scores


def figures(counts):
    """The main figures of a table of battles, or None if none was won."""
    battles, scores, won = int(counts.sum()), np.arange(LOWEST, HIGHEST + 1), counts[0]
    seen = scores[won > 0]
    if not len(seen):
        return None
    total = int(won.sum())
    average = float(won.astype(float) @ scores / total)  # the products are too large for 64 bits
    return Figures(battles, total / battles, average, int(seen[0]), int(seen[-1]), len(seen))


class Share(NamedTuple):
    low: int  # first score of the step
    value: float
    error: float  # 95 chances in 100 that the exact probability is not further


def shares(counts):
    """For a battle won, the probability of each step of the chart of the high scores."""
    total = int(counts[0].sum())
    result = []
    for low, number in by_steps(zip(range(LOWEST, HIGHEST + 1), counts[0].tolist())):
        value = number / total if total else 0.0
        result.append(Share(low, value, 1.96 * math.sqrt(value * (1 - value) / total) if total else 1.0))
    return result
