# Game history

The engine that chooses the shots of the computer has its own history: [docs/ENGINE_HISTORY.md](docs/ENGINE_HISTORY.md).

## Version 2.3.2 — December 2026

- Fixed: on a very busy computer, the window of the random battles could freeze for about three seconds when they were paused, reset or closed just after they had started.

## Version 2.3.1 — December 2026

- **“Reset statistics”**, in the window of the random battles, erases all of them after a confirmation, even those that came with the game, and the count starts again from 0. Your own battles and your high scores are kept.

## Version 2.3.0 — December 2026

- **High scores against chance.** On the chart, a dark line across each bar tells how likely this score is when both sides place their ships and fire at random, the player starting. The figures come from 10¹⁴ battles, already played.
- **“Run more random battles…”**, under the chart, goes on with them in the background. A small library in C plays all the battles that are in the same situation together, with the same chances as one by one: 10¹³ battles take one or two seconds on a recent computer. The window shows them falling on the pile of those already recorded, the probability of each score, what the current run changes in it, and the scores that nobody had ever seen. The results are stored with your scores.
- The list of the high scores shows all of them, only those against engines 1.x, or only those against engines 2.x.

## Version 2.2.2 — December 2026

- High scores: the numbers of the chart are centred on their bars.

## Version 2.2.1 — December 2026

- Fixed: the window froze, for up to several seconds, when the first battle started. The computer now prepares itself while you place your ships. It plays exactly as before.

## Version 2.2.0 — December 2026

- **The ships of the computer are harder to guess.** Engine 2.1 put them near the edges so often that a player who knew it could find them sooner. The new engine 2.2 hides them so that knowing how it does hardly helps.
- **It guesses one more habit**: ships placed well apart from each other, which people often take for chance.
- It replaces engine 2.1 in the preferences. The battles and the scores of engine 2.1 are kept, and a battle in progress goes on.
- Fixed: the seas became smaller when the text above them needed two lines.

## Version 2.1.0 — December 2026

- **The computer guesses your habits.** The new engine 2.1 no longer supposes that ships are placed at random. During a battle, it notices whether they are near the edges, along one side, in one part of the sea… and fires accordingly. It only uses the battle in progress: it remembers nothing from the previous ones.
- It replaces engine 2.0 in the preferences. The battles and the scores of engine 2.0 are kept, and a battle in progress goes on against it.
- “Show what the computer thinks” also tells the habit that it suspects.

## Version 2.0.0 — December 2026

The Turbo Pascal version, ported to Python for Linux by Claude, with the same score and the same high scores. It also draws on the plans of the unfinished VB.NET version (two seas side by side, ships that turn, probabilities, scores in a database). Everything is now in English.

- **Ships can be turned**, by the player and by the computer.
- **Two engines to play against**: the new 2.0, and the original 1.22 of 1997, now able to look for ships that are turned. The preferences show the rating of each.
- **Clearer window.** Both seas are always visible, with their coordinates and the state of each ship. The mouse and the keyboard both work. Shots and ships can be taken back until they are confirmed. Misses, hits and sunk ships differ by their shape, not only by their colour, and a ship turns purple once it is sunk.
- **Light or dark**, like the desktop or as you choose.
- New option to show what the computer thinks: the probabilities appear on your own sea.
- **Same score as version 1.23**, checked against the original program. The 494 scores won with versions 1.x are included.
- **Preferences**: name of the player, theme, sound, engine, course of the battle.
- **One menu** for the preferences, the rules, both histories and “About”, which also tells whether an update is available on GitHub and installs it.
- **High scores**: every battle won, with the engine that was beaten; those against engines 1.x can be hidden. The average and the distribution of the scores are shown too, like in the old tool ShipsScore.
- **Statistics of each player**: battles won, lost and given up, accuracy, results against each engine, and a rating on the same scale as the engines.
- **Battles can be exchanged** in an encrypted file. Each one is played again on import, then the scores and the statistics are computed again. This replaces ShipsAjout and the `ships.sco` files, which anyone could modify.
- **A battle in progress goes on** at the next start of the game. The window keeps its size and its place.
- **Help on request**: the likely cells of the enemy sea can be shown, but the battle then brings no score.
- **Installer for any Linux distribution**, with the icon and the menu entry.
- The computer may place its ships anywhere. It no longer avoids the edges: engine 2.0 even likes them.

## Version 2.0 for Windows — 2012, never finished

- VB.NET version: window with two seas, ships that turn, first computation of probabilities, database of scores. The score was not computed yet.

## Version 1.23 — September 2000

- With fewer than 10 scores, the missing places of the top ten show “--- Empty ---”.
- Fixed bugs in the management of the high scores.

## Version 1.22 — 1997

- Engine 1.22.

## Version 1.21 — 1997

- Small simplifications of the program.

## Version 1.20 — 1997

- Engine 1.20.
- Settings of the game: speed of the shots, ships visible or hidden while the computer fires, and the computer may start.

## Version 1.10 — 1997

- Added the high scores.
- Engine 1.10.
- Ships and shots can be moved diagonally.
- Fixed some bugs in the placement.

## Version 1.00 — February 1996

- First playable version, in Turbo Pascal 7.

## Tools of the 1.x versions

- **ShipsScore 1.01**: number of games and distribution of the scores. **1.00**: average of the scores.
- **ShipsAjout 1.00**: adds a list of scores to `ships.sco`, without the ones already there.
