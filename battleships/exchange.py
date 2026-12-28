"""Exchange of battles between players: an encrypted file that holds the battles themselves.

A result is never believed, nor even written. Each battle is stored with its fleets and all its
volleys (``Game.record``); when a file is read, each battle is played again with the rules of the
game: who won, the score and the statistics come from there. The file is encrypted and authenticated
with AES-256-GCM: it cannot be read as it is, and it is refused if one bit of it was changed.

The key is in this file, since each copy of the game must be able to read the battles of the others.
Someone who writes a program from these sources can therefore still invent a whole battle: only a
server that referees the battles could prevent it.
"""

import datetime
import hashlib
import json
import os
import zlib

from .database import battle_of
from .game import PLAYER, replay

HEADER = b"BattleShips Master scores 1\n"
SUFFIX = ".bsm"
LIMIT = 50_000_000  # bytes, once decompressed
NAME_LENGTH = 40
_KEY = hashlib.sha256(b"BattleShips Master / exchange of scores / 1").digest()


class Unreadable(ValueError):
    """The reason, in plain words."""


def _cipher():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        raise Unreadable(
            "The Python package “cryptography” is missing. Run install.sh again: it installs it."
        ) from None
    return AESGCM(_KEY)


def checked(entry):
    """The battle of an entry of the file, played again; everything about it is computed from it."""
    try:
        name, date = entry["name"], entry["date"]
        if not isinstance(name, str) or not name.strip() or len(name) > NAME_LENGTH or not name.isprintable():
            raise ValueError("wrong name")
        moment = datetime.datetime.fromisoformat(date)
        if date not in (moment.date().isoformat(), moment.isoformat(timespec="minutes")):
            raise ValueError("wrong date")
        game = replay(entry["battle"])
        if not game.turns[PLAYER]:
            raise ValueError("the player did not play")
        return battle_of(name, game, date)
    except (ArithmeticError, AttributeError, LookupError, TypeError) as error:
        raise ValueError(f"not a battle: {error}") from None


def export(database):
    """The encrypted file of all the battles of this computer, and their number."""
    battles = [
        {"name": battle.player, "date": battle.date, "battle": json.loads(battle.record)}
        for battle in database.for_export()
    ]
    return encrypted(battles), len(battles)


def merge(database, data):
    """Adds the battles of a file to this computer. Returns how many are new, already known, refused."""
    good, refused = [], 0
    for entry in decrypted(data):
        try:
            good.append(checked(entry))
        except ValueError:
            refused += 1
    added = database.merge(good)
    return added, len(good) - added, refused


def encrypted(battles):
    nonce = os.urandom(12)
    data = zlib.compress(json.dumps(battles).encode(), 9)
    return HEADER + nonce + _cipher().encrypt(nonce, data, HEADER)


def decrypted(data):
    """The battles of a file, not checked yet."""
    if not data.startswith(HEADER):
        raise Unreadable("This file was not exported by BattleShips Master.")
    nonce, data = data[len(HEADER) :][:12], data[len(HEADER) + 12 :]
    cipher = _cipher()
    try:
        data = cipher.decrypt(nonce, data, HEADER)
    except Exception:  # InvalidTag, or a file cut short
        raise Unreadable("This file was damaged or modified after its export.") from None
    unpacker = zlib.decompressobj()
    try:
        text = unpacker.decompress(data, LIMIT)
        if not unpacker.eof:
            raise ValueError("too long")
        battles = json.loads(text)
        if not isinstance(battles, list):
            raise ValueError("not a list")
    except (ValueError, RecursionError, zlib.error):
        raise Unreadable("The contents of this file are not a list of battles.") from None
    return battles
