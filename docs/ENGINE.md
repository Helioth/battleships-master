# The engine

The engine is the part of the game that chooses the shots of the computer. Two can be chosen in the preferences:

| Engine | How it chooses | Rating |
| --- | --- | --- |
| **2.2** (default) | probability of each cell and habits of the player, then the whole volley at once | **1095** |
| 1.22, of 1997 | special cases around the hits, lists of good cells elsewhere | 950 |

Neither of them looks at your ships. What changed from one engine to the next is in [ENGINE_HISTORY.md](ENGINE_HISTORY.md), with a description of engine 1.22. This page explains the rating, then engine 2.2 ([`battleships/engine.py`](../battleships/engine.py)).

## The rating

It works like the Elo rating of chess: only the difference between two players counts, and it gives the share of games that each one wins.

| Difference | 0 | 50 | 100 | 200 | 400 |
| --- | --- | --- | --- | --- | --- |
| Games won by the stronger one | 50 % | 57 % | 64 % | 76 % | 91 % |

- **The reference**: engine 1.22 is worth 1000 with its own rules, where ships are never turned.
- **The measure**: games between engines, with the real rules (four shots per ship afloat). Each pair of fleets is played twice, the engines changing sides, so that luck counts less.
- **The link between both rules**: a simple player, who fires beside its hits and otherwise at random, plays the same way whether ships are turned or not. Its rating is therefore the same in both.
- **The limit**: this rates the engines against each other, to within about 20 points. It is not a rating of chess, and says nothing about yours.

| Player | Ships never turned | Ships turned |
| --- | --- | --- |
| Simple player | 795 ± 10 | 795 |
| Highest probabilities, one by one | 970 ± 10 | |
| Engine 1.22 | 1000 (reference) | 950 ± 12 |
| Engine 2.0 | 1160 ± 10 | 1115 ± 20 |
| Engine 2.1 | | 1100 ± 15 |
| **Engine 2.2** | | **1095 ± 15** |

The preferences show the last column: those are the rules of the game today. Both engines lose points there, since ships that turn are harder to find. The games behind these numbers:

| Games won | Ships never turned | Ships turned |
| --- | --- | --- |
| Engine 2.0 against 1.22 | 71.8 % ± 1.0 | 74.6 % ± 1.2 |
| Engine 2.0 against the simple player | | 83.8 % ± 1.1 |
| Engine 2.1 against 1.22 | | 73.8 % ± 1.6 |
| Engine 2.1 against the simple player | | 82.2 % ± 1.3 |
| Engine 2.2 against 1.22 | | 70.5 % ± 1.6 |
| Engine 2.2 against the simple player | | 84.8 % ± 1.5 |
| Engine 2.2 against 2.1 | | 48.5 % ± 1.7 |
| Simple player against 1.22 | 23.5 % ± 0.9 | 28.9 % ± 1.0 |

Engines 1.22 and the simple player place their ships at random, so there is no habit to guess in these games: this rating does not show what engines 2.1 and 2.2 gain against people (see [the habits](#the-habits-of-the-player) and [its own ships](#its-own-ships)).

With ships turned, engines 2.x also hide their own ships their own way (see below). With its ships at random, engine 2.0 wins 68.9 % ± 1.6 against 1.22.

`python3 tests/rating.py` measures the current engine again.

# Engine 2.2

The documentation of version 1.23 already said what a better engine would be: “an algorithm that gives each cell a probability of being occupied, according to the shots already fired and the ships already sunk”. This is that algorithm.

## What it knows

A `Knowledge` object: the misses, the hits on ships still afloat, and the ships sunk. Nothing else is passed to it, and a test checks that two different fleets that gave the same answers receive the same volley.

## The probability of each cell

Looking at each ship alone is not enough, because the ships constrain each other. The engine counts *whole fleets*. A fleet agrees with what is known when:

- no ship is on a miss, nor beside a sunk ship;
- two ships never touch, so hits that touch each other belong to the same ship;
- each hit belongs to a ship;
- no ship is hit on all its cells: it would have been announced as sunk.

The probability of a cell is the share of these fleets that have a ship on it, once each fleet is given its weight (see [the habits](#the-habits-of-the-player)). There are about 5 × 10¹⁶ possible fleets at the start and often only a few hundred at the end, hence two methods:

1. **Few fleets: all are listed**, and the probabilities are exact.
2. **Many fleets: weighted sample.** Ships are placed one after the other. Each place is drawn in proportion to the number of ways it leaves to explain the remaining hits, and each fleet carries the weight that corrects this choice (sequential importance sampling with systematic resampling). Then each ship is taken in turn and *all* the places that the others leave it are counted (Gibbs sweep with Rao-Blackwell averaging), which removes most of the noise.

There are only 4,096 ways to place one ship. Which pairs can be together is computed once, as bits: finding the places left to a ship is a few operations on 64-bit words. The analysis is done while the player places their shots.

## The habits of the player

People do not place their ships at random. Engine 2.0 supposed that they do, and counted every fleet for the same: with four ships already found on the edges, it still looked for the last two everywhere. Engine 2.2, as 2.1 before it, supposes that a fleet was placed:

- at random, once out of two;
- otherwise with one of 26 habits: near the edges, near one of them, in the corners, away from the edges, in one half or one part of the sea, mostly in one direction, well apart from each other. Three ships out of four then follow the habit, the others are anywhere, since nobody is perfectly regular. Only the room between the ships concerns them all.

A habit makes some fleets more likely than others. Nothing decides that “this player likes the edges”: each fleet of the sample is drawn together with the habit that placed it, and both must agree with the shots (Bayes' rule). Hits, misses and sunk ships therefore make each habit more or less likely, turn after turn, and the probabilities of the cells follow. Without any regularity, chance remains the best explanation and little changes.

The habits are in [`battleships/habits.py`](../battleships/habits.py). Only the battle in progress is used: the engine remembers nothing from one battle to the next, so that a score means the same for everybody.

Shots received until the last ship is sunk, 24 per turn, by 300 fleets of each kind, placed in several ways (`python3 tests/people.py`). These players are simulated, and written apart from the habits above; the last two follow none of them:

| Fleet | Engine 2.0 | Engine 2.1 | Engine 2.2 | 2.2 against 2.0 (± 3) |
| --- | --- | --- | --- | --- |
| at random | 169 | 172 | 168 | −1.9 (−1 %) |
| hidden by engine 2.1 | 181 | 172 | 173 | −8.1 (−4 %) |
| on the edges | 179 | 154 | 153 | −26.3 (−15 %) |
| along one side | 184 | 142 | 142 | −42.3 (−23 %) |
| in one part of the sea | 169 | 147 | 153 | −15.8 (−9 %) |
| around the middle | 164 | 157 | 157 | −6.6 (−4 %) |
| never near an edge | 161 | 154 | 158 | −3.1 (−2 %) |
| well apart | 168 | 174 | 163 | −4.8 (−3 %) |
| ships in the same direction | 168 | 169 | 169 | +0.8 (0 %) |
| along a diagonal | 172 | 169 | 169 | −3.0 (−2 %) |

The habit added in engine 2.2, ships well apart, has a small price elsewhere: against 300 other fleets placed in one part of the sea, it needed 156 shots, and engine 2.1 154.

In whole battles, engine 2.1 against engine 2.0:

| Fleets of both sides | Won by engine 2.1 |
| --- | --- |
| near the edges | 76.8 % ± 1.7 |
| hidden by the engines, as in the game | 59.5 % ± 1.9 |
| at random | 47.5 % ± 1.8 |

The last line is the price of looking for a habit that is not there.

## The volley

A volley is all the shots of one turn. They are fired before any answer is seen. The most probable cells are often neighbours that tell the same story, so taking the 24 highest probabilities wastes shots. The volley is built one shot at a time, each one being the most valuable *given the previous ones*, in each fleet of the sample:

- a hit is worth 1;
- the first hit on a ship is worth 6 more: a ship that was not found cannot be sunk;
- the last hit on a ship is worth 2 more, the one before 1 more, and so on: each ship sunk takes four shots from the enemy.

## Its own ships

A ship near the edge is harder to find: fewer ships fit there, so its cells are less likely. Engines 2.0 and 2.1 draw twelve legal fleets at random and keep the one whose cells are the least likely on average, which often puts three ships on the edge. But a player who has seen it a few times looks there first, and then finds them *sooner* than ships placed at random.

Engine 2.2 looks for the balance: ships hidden so that knowing how it is done hardly helps. Two programs learned from each other over many battles, one hiding the ships, the other looking for them while knowing how often each place is used. What they agreed on is simple enough to be written in one line: a ship is put along an edge three times as often as elsewhere, in a corner four times.

Shots received until the last ship is sunk, 24 per turn (± 1), so more is better:

| Ships hidden | looked for by engine 2.0 | by engine 2.1 | by a player who knows how they are hidden |
| --- | --- | --- | --- |
| at random | 168 | 171 | 167 |
| by engines 2.0 and 2.1 | 180 | 172 | **163** |
| by engine 2.2 | 177 | 174 | **171** |

The worst case is what counts: 171 instead of 163. Engine 1.22 places its ships entirely at random.

## What was measured

Average number of volleys of 24 shots needed to sink a whole fleet:

| Engine | Ships never turned | Ships turned |
| --- | --- | --- |
| 1.22 | 8.26 ± 0.02 | 9.16 ± 0.10 |
| 2.0 | **7.12 ± 0.08** | **7.77 ± 0.08** |

Volleys of the engine against variants of itself, with the full rule (four shots per ship afloat), 600 games per line:

| Variant | Games won against the engine |
| --- | --- |
| fires at the highest probabilities, one by one | 28.0 % ± 1.8 |
| finding a ship is worth 4 instead of 6, sinking it 1 instead of 2 | 46.5 % ± 1.8 |
| finding a ship is worth 8, sinking it 3 | 50.7 % ± 1.8 |
| sample four times larger | 49.3 % ± 1.9 |

The same for engine 2.1 and the priority given to sinking a wounded ship, a natural wish when a ship that was hit is still afloat two turns later. The ships are sunk sooner, but fewer battles are won: the shots spent around a ship are missing elsewhere. Games won against engine 2.0, 500 games or more per line:

| Sinking a ship is worth | Fleets at random | Fleets near the edges | Ships afloat two turns or more after the first hit (edges) |
| --- | --- | --- | --- |
| 2 (kept) | 47.5 % ± 1.8 | 76.8 % ± 1.7 | 45 % |
| 4 | 45.0 % ± 1.9 | 73.0 % ± 1.9 | 35 % |

A value of 3 won 48.8 % ± 0.9 of 1,800 games against 2, with ships hardly sunk sooner.

Sinking counts more at the end: when two ships are left, one of them holds half of the enemy's shots. The engine already prefers to finish it, and stressing it further with the number of ships left (n) brings nothing. Games won against the engine itself, with a copy of it in C, twenty times faster:

| Sinking a ship is worth | Games won (± 0.8) |
| --- | --- |
| 2, always (kept) | 51.0 % |
| 2 × 6/n | 51.2 % |
| 2 × (6/n)² | 45.6 % |

Wider searches, with values for each kind of ship and for each stage of the battle, found nothing better: the settings and the precision of the sample no longer limit the engine. Looking further ahead does not help either (see [the history](ENGINE_HISTORY.md)): the best choice among eight good volleys would gain about 20 points in all, too little to be recognised reliably.

Time per volley on a laptop running on battery: 0.14 s on average, 0.45 s at most, with or without the habits. Engine 1.22 takes up to 0.34 s, because it looks from four sides.
