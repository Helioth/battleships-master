# BattleShips Master

**A naval battle for Linux against a computer that really looks for your ships.** First written in Turbo Pascal in 1996, rewritten in Python thirty years later, with the same score, the same high scores, and the original opponent still available.

![A battle in progress](docs/screenshot.png)

- Two seas of 20 × 20 cells, six ships each, up to 24 shots per turn.
- Two engines: the new one works out the probability of each cell, the other is the original of 1997.
- Statistics and a rating for each player, that friends can compare with a file.
- Light or dark, like your desktop. A battle in progress waits for you when you close the game.

## Installation

On any Linux distribution:

```bash
git clone https://github.com/Helioth/battleships-master.git
cd battleships-master
./install.sh
```

`install.sh` asks before it installs what is missing (Python 3.9 or later, GTK 3, NumPy, cryptography), then adds the game and its icon to the menu of your account. It also works from the ZIP archive of GitHub, but only a clone receives the updates.

- Distributions where it was tested: Debian 12, Ubuntu 22.04 and 24.04, Fedora, AlmaLinux 9, openSUSE Tumbleweed, Arch Linux, Void Linux and Alpine Linux. It also knows their relatives. Elsewhere, it tells what to install.
- To remove the game from the menu: `./install.sh --uninstall`. Scores and settings are kept.
- Without installing: `python3 battleships_master.py`.

## Documentation

| | The game | The engine |
| --- | --- | --- |
| How it works | [docs/GAME.md](docs/GAME.md): rules, controls, preferences, score, statistics | [docs/ENGINE.md](docs/ENGINE.md): how the computer chooses its shots, and its rating |
| History | [CHANGELOG.md](CHANGELOG.md) | [docs/ENGINE_HISTORY.md](docs/ENGINE_HISTORY.md) |

The rules and both histories can also be read in the game, in its **menu**.

## Tests

`./run_tests.sh` runs everything in less than a minute: probabilities against a plain enumeration, engine 1.22 against volleys of the original program, score against its results, random battles against their exact probabilities, rules, statistics and ratings, exchange of battles with modified files and false battles, updates from a repository on the disk, and whole battles played in the real window on a virtual screen (`xvfb-run` and `dbus-run-session`).

`tests/distributions.sh` installs the game in containers of other distributions, plays whole games there and removes it (Docker; several hundred MB to download).

GitHub runs both after each change.

## Contributing

Bug reports and pull requests are welcome, one subject at a time, with the tests passing. The score must not change: it is what makes thirty years of high scores comparable.

## Licence

[MIT](LICENSE). By Helioth.
