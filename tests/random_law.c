/* The exact probability of each score when both sides play at random: see random_law.py.

   With shots at random, a sea is described by its number of shots and by its sunk ships: what
   happens next depends on nothing else. The probabilities of all the pairs of seas are followed
   turn after turn, side 0 starting. Shots are counted by four: a volley is always a multiple. */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { SETS = 64, ALL = 63, COUNTS = 101, FULL = 100, LOWEST = -314, SCORES = 1263, BONUS = 53 };
#define TINY 1e-290 /* what is possible never becomes zero */

static const int SIZE[6] = {8, 5, 4, 4, 3, 2};
static int start[SETS][COUNTS][7], number[SETS][COUNTS][7], *next;
static double *chance, bonus[SETS][COUNTS][BONUS], law[2][SCORES];
static double (*state)[COUNTS][SETS][COUNTS]; /* sunk and shots of side 0, then of side 1 */

static void *load(const char *name, void *to, size_t size) {
    FILE *file = fopen(name, "rb");
    if (!file) abort();
    if (!to) {
        fseek(file, 0, SEEK_END);
        size = ftell(file);
        rewind(file);
        to = malloc(size);
    }
    if (fread(to, 1, size, file) != size) abort();
    fclose(file);
    return to;
}

/* side has won: its sunk ships, the shots that it fired and received, the turns of the other one. */
static void won(int side, int sunk, int fired, int received, int turns, double value) {
    int score = 40 + 4 * fired - 4 * received - 3 * turns + (sunk ? 0 : 100);
    for (int ship = 0; ship < 6; ship++) score += sunk >> ship & 1 ? 0 : 10 * SIZE[ship];
    for (int fives = 0; fives < BONUS; fives++)
        if (bonus[sunk][received][fives] > 0)
            law[side][score + 5 * fives - LOWEST] += value * bonus[sunk][received][fives];
}

static inline double least(double value) { return value < TINY ? TINY : value; }

int main(void) {
    load("start", start, sizeof start);
    load("number", number, sizeof number);
    load("bonus", bonus, sizeof bonus);
    next = load("next", NULL, 0);
    chance = load("chance", NULL, 0);
    state = calloc(SETS, sizeof *state);
    state[0][0][0][0] = 1;
    double left = 1;
    for (int turn = 0; left > 0; turn++) {
        int most = 6 * turn + 6 < FULL ? 6 * turn + 6 : FULL - 1;
        left = 0;
        #pragma omp parallel
        {
            static _Thread_local double ended[SETS][COUNTS][COUNTS]; /* sunk ships of the winner, shots of both */
            memset(ended, 0, sizeof ended);
            #pragma omp for schedule(dynamic) collapse(2)
            for (int own = 0; own < ALL; own++)
                for (int received = 0; received <= FULL; received++) {
                    int ships = __builtin_popcount(ALL ^ own);
                    for (int shots = most; shots >= 0; shots--)
                        for (int sunk = ALL - 1; sunk >= 0; sunk--) {
                            double value = state[own][received][sunk][shots];
                            if (value == 0) continue;
                            state[own][received][sunk][shots] = 0;
                            int first = start[sunk][shots][ships], after = shots + ships < FULL ? shots + ships : FULL;
                            for (int k = first; k < first + number[sunk][shots][ships]; k++) {
                                double part = least(value * chance[k]);
                                if (next[k] == ALL) ended[own][after][received] += part;
                                else state[own][received][next[k]][after] += part;
                            }
                        }
                }
            #pragma omp critical
            for (int own = 0; own < ALL; own++)
                for (int fired = 0; fired <= FULL; fired++)
                    for (int received = 0; received <= FULL; received++)
                        if (ended[own][fired][received] > 0)
                            won(0, own, fired, received, turn, ended[own][fired][received]);
            memset(ended, 0, sizeof ended);
            #pragma omp for schedule(dynamic) reduction(+ : left)
            for (int own = 0; own < ALL; own++) {
                int ships = __builtin_popcount(ALL ^ own);
                for (int shots = most; shots >= 0; shots--)
                    for (int sunk = ALL - 1; sunk >= 0; sunk--) {
                        double *from = state[sunk][shots][own], some = 0;
                        for (int i = 0; i <= FULL; i++) some += from[i];
                        if (some == 0) continue;
                        int first = start[sunk][shots][ships], after = shots + ships < FULL ? shots + ships : FULL;
                        for (int k = first; k < first + number[sunk][shots][ships]; k++) {
                            double *to = next[k] == ALL ? ended[own][after] : state[next[k]][after][own];
                            for (int i = 0; i <= FULL; i++) {
                                double part = from[i] > 0 ? least(from[i] * chance[k]) : 0;
                                to[i] += part;
                                left += next[k] == ALL ? 0 : part;
                            }
                        }
                        memset(from, 0, COUNTS * sizeof *from);
                    }
            }
            #pragma omp critical
            for (int own = 0; own < ALL; own++)
                for (int fired = 0; fired <= FULL; fired++)
                    for (int received = 0; received <= FULL; received++)
                        if (ended[own][fired][received] > 0)
                            won(1, own, fired, received, turn + 1, ended[own][fired][received]);
        }
    }
    for (int i = 0; i < SCORES; i++) printf("%d,%.12g,%.12g\n", i + LOWEST, law[0][i], law[1][i]);
}
