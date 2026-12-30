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
| Engine of the computer | 2.2 or 1.22, see [ENGINE.md](ENGINE.md) | 2.2 |
| Show what the computer thinks | on, off: its probabilities on your sea, and the habit that it suspects (engine 2.2) | off |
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

“Scores and statistics” opens the list. Each score tells the version of the engine that was beaten. The 494 scores of versions 1.x are there from the first start. Their dates were never stored; they were won between 1997 and March 2001, without turning the ships. The list shows all the scores, only those against engines 1.x, or only those against engines 2.x; the average and the bars of the chart follow it.

### Compared with chance

On the chart, the dark line of each score tells how likely it is when **both** sides place their ships and fire at random, and the player starts. No engine takes part, so these figures are the same for versions 1.x and 2.x: they have the same fleet, the same number of shots and the same score, and turning the ships changes nothing when the shots are fired at random. Bars and lines have the same scale: the share of the battles won. The number above a bar counts your battles, the percentage under the chart is the probability at random, and the mouse over a bar shows both. Under 1 %, the probability is also given as a power of ten: 3.4 × 10⁻⁶ % for a score from 750 to 799.

- At random, the player wins 62.1 % of the battles, because they start, with 291 points on average. That is not a low score, since the loser fires at random too. These battles say nothing about the chance to beat an engine.
- Scores around 500 are more frequent than those around 430: losing no ship is worth 100 points at once.
- The lowest possible score is −290 and the highest one 948; 1,228 different scores are possible.

The game comes with 10¹⁴ battles already played: the margin of error of each percentage is then 10⁻⁵ % at most. “Run more random battles…” adds to them, for as long as its window is open, even if you close the scores and play. It uses half of the processors, and only when nothing else needs them. From top to bottom, its window shows:

- **the counters**: all the battles, and those of this run, as powers of ten from a million on;
- **the number of battles won with each score**, by steps of 10 points: each dot that falls is a packet of new ones, and the bright part of the pile is what this run has added;
- **the scores already seen**, one square each. A new one shines when it comes, but the rarest ones will always be missing: a victory with −290 points comes once in 7 × 10⁶¹ battles;
- **the probability of each score** before this run. What the run changes is drawn there too, at the same scale: it can hardly be seen;
- **the change of these probabilities**, magnified until it can be seen. The run begins with a few battles only, then they come faster and faster.

“Reset statistics” erases all the random battles, after a confirmation, even the 10¹⁴ that came with the game: the count starts again from 0, and the dark lines of the chart come back with the next battles. Your own battles and your high scores are kept. With the library, 10¹⁴ battles are played again in less than a minute on a recent computer; NumPy alone would need years.

How it works: with shots at random, the place of the ships does not matter. What can happen next only depends on the ships already sunk and on the number of shots received, on each side, so many battles are in the same situation. A small library in C (`random_battles.c`), without any dependency, plays these together, 10¹³ battles at a time: for each volley, random draws tell how many of them lose such or such ships, from the exact probabilities of this volley. The result is as random as if the battles had been played one by one, and it follows the same probabilities, but 10¹³ battles only take 2 × 10⁸ draws: one or two seconds on a recent computer.

The library needs a processor x86-64 with AVX2, and 80 MB of memory while the window is open. On the other processors, NumPy plays the battles one by one, about 10⁷ times more slowly. The numbers of the table can go up to 9 × 10¹⁸ battles: then the window stops. The tests compare the library, NumPy, and battles played with the real rules, with the exact probabilities, computed apart (`tests/random_law.py`).

## Players and statistics

Every battle is stored under the name of the player, asked before the first one and changed in the preferences: won, lost, or given up, which counts as lost. The “Players” tab shows for each player the battles, the share won, the scores, the accuracy and the results against each engine.

**The rating** compares a player with the engines, on their scale: 1095 for engine 2.2, 950 for engine 1.22 (see [ENGINE.md](ENGINE.md)).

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
| `~/.local/share/battleships-master/scores.s3db` | the battles, the high scores, and the number of random battles won and lost with each score (table `random_score`) |
| `~/.local/share/battleships-master/unfinished.bsm` | the battle in progress, encrypted since it holds the enemy fleet |
| `~/.config/battleships-master/settings.json` | the preferences and the place of the window |
| `~/.cache/battleships-master/` | the sounds, made again if needed |
