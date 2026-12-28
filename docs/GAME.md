# The game

## Rules

Each side hides six ships in a sea of 20 × 20 cells:

| Ship | Cells | Shape |
| --- | --- | --- |
| Carrier | 8 | two rows of four, shifted by one cell |
| Battleship | 5 | a line |
| Destroyer (two of them) | 4 | a “T” |
| Submarine | 3 | a line |
| Corvette | 2 | a line |

- Ships can be turned. Two ships never touch, not even by a corner.
- **You fire 4 shots for each of your ships still afloat**, 24 at the start. All the shots of a turn are placed before the first one is fired.
- A ship is sunk when all its cells are hit, and it then turns purple.
- The first side to sink the six ships of the other wins.

## Controls

| | Mouse | Keyboard |
| --- | --- | --- |
| Move | pointer | arrows or numeric keypad, diagonals included |
| Place a ship or a shot, take it back | click | Enter, Space or 5 |
| Turn the ship | right click or wheel | R |
| Start the battle, fire the shots | main button | F |

## Preferences

| | Choices | Default |
| --- | --- | --- |
| Name | the one of your scores and statistics | asked before the first battle |
| Theme | Follow system, Light, Dark | Follow system |
| Sound of the shots | on, off | on |
| Engine of the computer | 2.1 or 1.22, see [ENGINE.md](ENGINE.md) | 2.1 |
| Show what the computer thinks | on, off: its probabilities on your sea, and the habit that it suspects (engine 2.1) | off |
| Who starts the next game | you, the computer | you |
| Time per shot | 0 (at once) to 9 (slow) | 1 |
| Show my ships during the battle | on, off | on |

## Score

Only a battle that you win without help has a score, as in the first versions. It is worth:

| | Points |
| --- | --- |
| Starting points | 40 |
| Each ship still afloat | 10 × its number of cells |
| Each ship never hit | 5 × its number of cells |
| Each cell of your ships not hit | 5 |
| Shots that you fired, minus those of the computer | 1 each |
| Each turn of the computer | −3 |
| No ship lost | 100 |

| Points | Rating | Points | Rating |
| --- | --- | --- | --- |
| below 0 | Dreadful | 350 to 399 | Very good |
| 0 to 99 | Very poor | 400 to 499 | Excellent |
| 100 to 199 | Poor | 500 to 599 | Exceptional |
| 200 to 299 | Average | 600 to 699 | Unique |
| 300 to 349 | Good | 700 to 799 | Almost impossible |

## High scores

“Scores and statistics” opens the list. Each score tells the version of the engine that was beaten. The 494 scores of versions 1.x are there from the first start. Their dates were never stored; they were won between 1997 and March 2001, without turning the ships. A box hides the scores against engines 1.x; the average and the chart follow the list.

## Players and statistics

Every battle is stored under the name of the player, asked before the first one and changed in the preferences: won, lost, or given up, which counts as lost. The “Players” tab shows for each player the battles, the share won, the scores, the accuracy and the results against each engine.

**The rating** compares a player with the engines, on their scale: 1100 for engine 2.1, 950 for engine 1.22 (see [ENGINE.md](ENGINE.md)).

- It is the level that best explains the last 50 battles. Beating the stronger engine is worth more.
- The side that starts has an advantage: between equal engines it won 67.5 % ± 1.5 of 1,000 battles, which is worth about 125 points. The rating takes it into account.
- It is marked “?” until 20 battles. With so few results it can be wrong by more than 100 points.

## Help during a battle

“Show likely cells” displays on the enemy sea where engine 2.0 would look, from what you know and nothing else. A battle won with this help brings no score and does not count in the rating. The game asks before showing it the first time.

## A battle in progress

You can close the game at any time: the next start continues the battle, with the shots already placed. It also restores the size and the place of the window (Wayland does not let a program choose its place; the size is still restored).

## Exchanging battles

In the “Export and import” tab:

1. “Export…” writes all the battles of this computer in a file `battleships-battles.bsm`.
2. Send this file to another player.
3. They choose “Import…” in their own game. Battles that they already have are not added twice.

The scores, the statistics and the ratings are then computed again from all the battles. Two players with the same name count as one. Only these files can be imported. The scores of versions 1.x are not exported: every copy of the game has them.

How false results are kept out:

- **The file is encrypted and sealed** with AES-256-GCM. It cannot be read as it is, and one changed bit is enough for it to be refused.
- **It holds battles, not results**: both fleets and every shot. On import, each battle is played again with the rules of the game, which gives the winner and the score. A battle that breaks a rule is refused.
- **A battle changed in the database** is not exported.

The limit: the program is open, so its key is too. Someone who writes a program for it can still make up a whole battle that follows the rules, or play with a modified game. Only a server that referees every battle could prevent that.

## Updates

“About”, the last line of the menu, compares your copy with GitHub each time it opens. It shows what is new, and installs it only if you accept. It needs a copy made with `git clone`, and never replaces a file that you modified.

## Files

| | |
| --- | --- |
| `~/.local/share/battleships-master/scores.s3db` | the battles and the high scores |
| `~/.local/share/battleships-master/unfinished.bsm` | the battle in progress, encrypted since it holds the enemy fleet |
| `~/.config/battleships-master/settings.json` | the preferences and the place of the window |
| `~/.cache/battleships-master/` | the sounds, made again if needed |
