# Engine history

The engine is the part of the game that chooses the shots of the computer. A “volley” is all the shots of one turn. It has its own version number, which is also the one written beside each score. How the current one works, and what the rating means: [ENGINE.md](ENGINE.md). History of the game itself: [CHANGELOG.md](../CHANGELOG.md).

## Engine 2.2 — December 2026

**Rating: 1095**, the same as engine 2.1 within the precision of the measure: it wins 48.5 % ± 1.7 of the games against it. Its progress is against people, who learn where the computer hides its ships and do not place theirs at random.

- **Its ships are harder to guess.** Engine 2.1 had about three ships out of six on an edge. A player who knows it needed 163 shots to sink them all; the same player now needs 171.
- **One more habit: ships well apart.** Against such fleets it needs 163 shots, instead of 174 for engine 2.1.

Tried, and not kept:

- **counting everything at the end of a battle**, when few fleets are left, to choose the volley that ends it soonest: over 27,000 ends of battle, 0.016 ± 0.011 turn sooner out of 3.86;
- **a priority to sinking that grows when few ships are left**, since each one then holds a larger part of the enemy's shots: 51.2 % ± 0.8 of the games won when it follows that part, as many as the engine against itself in the same measure (51.0 %), and 45.6 % ± 0.8 when it grows faster;
- **looking one turn ahead** with a small neural network that learned, from the engine's own games, the chance to win after each volley: five networks, the best one winning 50.6 % ± 0.4 of 10,000 new games;
- twelve settings of the volley searched together over 180,000 games: the present ones are as good as any.

## Engine 2.1 — December 2026

**Rating: 1100** against opponents whose ships are placed at random, about the same as engine 2.0. Its progress is elsewhere: against people, who do not place their ships at random.

- **It guesses the habits of the player.** Ships near the edges, along one side, in the corners, away from the edges, in one part of the sea, mostly in one direction: each habit makes some fleets more likely than others, and the shots tell which one is likely. Engine 2.0 counted all the fleets for the same.
- **What it gains.** It wins 77 % ± 2 of the games against engine 2.0 with fleets near the edges, and 60 % ± 2 when each engine hides its own ships, as in the game.
- **What it costs.** With fleets placed at random, it wins 47.5 % ± 1.8: it sometimes looks for a habit that is not there.
- **Wounded ships are sunk sooner**, near the edges: 45 % of them last two turns or more after the first hit, instead of 62 %.
- It remembers nothing from one battle to the next.

Tried, and not kept: a higher priority to sinking wounded ships. They are sunk sooner, but the engine wins about 3 games fewer out of 100.

## Engine 2.0 — December 2026

**Rating: 1115**, 165 more than engine 1.22 with the same rules. Reprogrammed from nothing by Claude: no special case is left. It wins 75 % of its games against engine 1.22, 72 % with the old rules, where ships are never turned.

- **Whole fleets instead of patterns.** It looks for all the fleets that agree with what is known: water, hits, ships sunk, ships that never touch. The probability of a cell is the share of these fleets that have a ship on it.
- **Exact, or sampled.** When few fleets are left, they are all listed. Otherwise, some thousands are drawn and weighted so that the estimate stays fair (importance sampling), then improved by moving each ship among all the places that the others leave it (Gibbs sampling).
- **A volley chosen as a whole.** The shots are fired together, before any answer. Each one is therefore chosen given the others, so that they do not all look for the same ship. Firing at the highest probabilities one by one is not enough: it wins only 46 % of its games against engine 1.22.
- **What a shot is worth.** Finding a new ship counts more than one more hit, and finishing a wounded one too, since each ship sunk takes four shots from the enemy. These values come from thousands of games of the engine against itself.
- **Its own ships are better hidden.** It draws twelve fleets and keeps the one whose cells are the least likely, often near the edges. A fleet hidden this way wins 62 % ± 2 of the games between two engines 2.0.
- **Ships that are turned** are known from the start, unlike in engine 1.22.

Tried, and not kept, because it did not win more games:

- other values for each kind of ship, searched over some 25,000 battles: the present ones are as good as any;
- moving the shots of a volley once it is complete;
- risking everything when the computer is about to lose: at most 0.5 % more games;
- values learned from its own games by a small statistical model: it won only one game out of three.

## Engine 1.22 — 1997

**Rating: 950.** The last engine in Turbo Pascal, more than 2,500 lines of special cases. It is still in the game (*Preferences*), rewritten in Python: over 3,000 games, its 31,936 volleys were the same as those of the original program.

- Fixed a bug in the shots around the carrier.

How it plays, from the documentation of the time:

- **Around the hits.** It recognises the ship from the pattern of its hits, then fires where the rest must be. The carrier comes first, as it has the most cells: 11 patterns are enough to sink it at the next volley. Then come 14 numbered cases, which depend on the ships already sunk, the shape of the hits and the known water. For example, once the carrier is sunk, two hits in a column can only be a destroyer. When no case applies, it fires at the eight cells around the hit. Hits on the edge of the sea have their own rules.
- **Without any hit.** The first volley is spread out. The next ones come from six lists of cells, from the best to the worst: cells with nothing around them, cells whose diagonals are free or in the water, room for a whole ship in the row. The list changes after 90, 110 and 160 shots. One volley out of five is left to chance, and the left and right edges are chosen five times less often.
- **Refused shots.** Cells already fired at, beside a sunk ship, or too closed in by water to hold a ship.

Its author already knew its limit: it is “stupid”, in the sense that it cannot adapt to a situation that was not programmed. The same documentation named the better way: give each cell a probability of being occupied. That became engine 2.0.

Changes for version 2.0 of the game, none of which changes its shots when ships are not turned:

- **Ships that are turned.** Its rules only know ships in one direction. It now looks at the sea from its four sides, applies the same rules each time, and fires in turn at the targets found from each side.
- **No more crash.** In about one game out of twenty, none of its rules left a cell to fire at, and the original program stopped. It now fires at a random free cell instead.

## Engine 1.20 — 1997

- New engine, more than 2,500 lines: the special cases and the lists of cells described above.

## Engine 1.10 — 1997

- Better shots, and fixed some bugs.

## Engine 1.00 — February 1996

- First engine.

Only the source of the last Turbo Pascal version was kept: engines 1.00 to 1.20 cannot be rated.
