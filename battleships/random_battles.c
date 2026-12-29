/* Battles where both sides place their ships and fire at random, by thousands of billions.
 *
 * With shots at random, the place of the ships does not matter: what can happen next only depends on the ships already
 * sunk and on the number of shots received, on each side. So all the battles that are in the same situation are played
 * together: a random draw tells how many of them lose such or such ships with the next volley, from the exact
 * probabilities of this volley. The table of the scores is as random as if the battles had been played one after the
 * other, and it follows the same law; but ten thousand billion battles only take two hundred million draws.
 *
 * A pass is a number of battles, played together from the first shot to the last one, by one thread or several:
 *
 *     prepare(pass);  begin(pass, seed, battles);
 *     do {
 *       in each thread: play(pass, its own memory);
 *       when they are all back:
 *     } while (next(pass));
 *
 * Then each thread has a part of the scores at the beginning of its own memory. The same seed gives the same table
 * whatever the number of threads. The caller gives the memory, filled with zeros.
 *
 * This file needs no library at all, not even that of C. To make the library again, in this folder (every version of GCC
 * then gives the same numbers, since -ffp-contract=off leaves the roundings as they are written here):
 *
 *     gcc -O2 -mavx2 -mfma -mtune=generic -ffp-contract=off -ffreestanding -nostdlib -shared -fPIC -fvisibility=hidden -s -Wall -Wextra random_battles.c -o random_battles-x86_64.so
 */

#define _MM_MALLOC_H_INCLUDED  // immintrin.h would ask for a header of the C library, of no use here
#include <immintrin.h>
#include <stdint.h>

#define EXPORTED __attribute__((visibility("default")))
#define INLINE static inline __attribute__((always_inline))

enum {
  LOWEST = -314, SCORES = 1263,  // the scores go from -314 to 948
  SHIP_CELLS = 26,
  QUADS = 100,                   // the shots go by four, a ship afloat fires so many: 400 cells are 100 quads
  KINDS = 5,                     // of ships
  FLEETS = 48, SUNK = 47,        // states of a fleet, that is, which ships are sunk; the last one: all of them
  BONUS_CELLS = 53,
  RESULTS = 365136,              // of all the volleys, and of the count of the cells not hit
  SITUATIONS = 5453296,          // places for the battles that are not over
  POINTS = 360,                  // places for 4 x shots received by the loser - 3 x turns
  ITEMS = 1000,                   // counts shared at the same time, more or less
  ROOM = ITEMS + 440,
  ROWS = 160,
};

static const int8_t cells_of[KINDS] = {8, 5, 4, 3, 2}, number_of[KINDS] = {1, 1, 2, 1, 1};

typedef struct {
  double p, log;     // probability of this result among those left, or of the next ones if that is less; ln(1 - p)
  int16_t to;        // state of the fleet after it
  int8_t next, last; // p is about the next ones; there are none
} Result;

typedef struct { int16_t x0, x1, y0, y1; } Box;  // the places in use

typedef struct {
  int64_t left;                // battles that are not over
  uint64_t seed;
  int32_t step, row, rows;     // two steps for each turn; rows of the present step: those already taken, all
  int32_t afloat[FLEETS], cells[FLEETS];  // number of ships afloat, of cells sunk
  int32_t depth[7], width[7];  // for each number of ships afloat of a side: places for the shots received by the other
  int32_t first[SUNK][QUADS][7], bonus[SUNK][QUADS];  // where the results of each volley begin
  int64_t place[SUNK][SUNK];   // where the situations begin
  Box box[SUNK][SUNK];
  Result results[RESULTS];
  double ended[2][SUNK][QUADS][POINTS];
  double situations[SITUATIONS];
} Pass;

typedef struct {
  const Result *result;
  int start, count, row;
  double *won;                 // where to count the battles that this volley ends
} Row;

typedef struct { double *to; long step; int stride; Box *box; int shift; } Target;

typedef struct {
  int64_t counts[2][SCORES];   // what this thread found: battles won by the side that starts, by the other one
  uint64_t random[16];
  double ended;
  int items, rows;
  Row row[ROWS];
  Target target[BONUS_CELLS];
  Box box[SUNK];
  // the counts to share, their place in the row, the part of the present result
  double count[ROOM], part[ROOM];
  int64_t place[ROOM];
  // draws of small numbers, of large ones, of large ones that need the exact formula
  double few_n[ROOM], few_ratio[ROOM], few_log[ROOM], few_u[ROOM];
  double many_n[ROOM], many_p[ROOM], near_n[ROOM], near_p[ROOM], near_u[ROOM], near_v[ROOM];
  int64_t few_at[ROOM], many_at[ROOM], near_at[ROOM];
  double k[ROOM], e[ROOM], w[ROOM], u[ROOM], v[ROOM], height[ROOM], limit[ROOM];
  double points[2][SCORES + 300];
} Own;

// ------------------------------------------------------------------ four numbers at once

typedef __m256d Real;
typedef __m256i Whole;

#define ALL(x) _mm256_set1_pd(x)
#define WHOLE(x) _mm256_set1_epi64x(x)
#define LOAD(p) _mm256_loadu_pd(p)
#define STORE(p, x) _mm256_storeu_pd(p, x)
#define LOAD_WHOLE(p) _mm256_loadu_si256((const Whole *)(p))
#define STORE_WHOLE(p, x) _mm256_storeu_si256((Whole *)(p), x)
#define LESS(a, b) _mm256_cmp_pd(a, b, _CMP_LT_OQ)
#define AND(a, b) _mm256_and_pd(a, b)
#define OR(a, b) _mm256_or_pd(a, b)
#define BUT(a, b) _mm256_andnot_pd(b, a)           // a and not b
#define PICK(m, a, b) _mm256_blendv_pd(b, a, m)    // m ? a : b
#define BITS(m) _mm256_movemask_pd(m)
#define ROUND(x) _mm256_round_pd(x, _MM_FROUND_TO_NEAREST_INT | _MM_FROUND_NO_EXC)
#define SIZE(x) BUT(x, ALL(-0.0))                  // without the sign
#define SUM(a, b, c) _mm256_fmadd_pd(a, b, c)      // a b + c, rounded once

static const int32_t packed[16][8] = {  // brings the chosen ones together at the beginning
  {7, 7, 7, 7, 7, 7, 7, 7}, {0, 1, 7, 7, 7, 7, 7, 7}, {2, 3, 7, 7, 7, 7, 7, 7}, {0, 1, 2, 3, 7, 7, 7, 7},
  {4, 5, 7, 7, 7, 7, 7, 7}, {0, 1, 4, 5, 7, 7, 7, 7}, {2, 3, 4, 5, 7, 7, 7, 7}, {0, 1, 2, 3, 4, 5, 7, 7},
  {6, 7, 7, 7, 7, 7, 7, 7}, {0, 1, 6, 7, 7, 7, 7, 7}, {2, 3, 6, 7, 7, 7, 7, 7}, {0, 1, 2, 3, 6, 7, 7, 7},
  {4, 5, 6, 7, 7, 7, 7, 7}, {0, 1, 4, 5, 6, 7, 7, 7}, {2, 3, 4, 5, 6, 7, 7, 7}, {0, 1, 2, 3, 4, 5, 6, 7},
};

INLINE void push(double *to, Real x, Whole order) {
  STORE(to, _mm256_castsi256_pd(_mm256_permutevar8x32_epi32(_mm256_castpd_si256(x), order)));
}

INLINE void push_whole(int64_t *to, Whole x, Whole order) { STORE_WHOLE(to, _mm256_permutevar8x32_epi32(x, order)); }

// ln u; less = u - 1, which is more precise than u when u is close to 1
INLINE Real logarithm(Real u, Real less) {
  Whole x = _mm256_castpd_si256(u), over = _mm256_sub_epi64(x, WHOLE(0x3FE6A09E667F3BCD));  // sqrt(1/2)
  Real exponent = _mm256_cvtepi32_pd(_mm256_castsi256_si128(
      _mm256_permutevar8x32_epi32(_mm256_srai_epi32(over, 20), _mm256_setr_epi32(1, 3, 5, 7, 1, 3, 5, 7))));
  Real f = _mm256_castsi256_pd(_mm256_sub_epi64(x, _mm256_and_si256(over, WHOLE((int64_t)0xFFF0000000000000)))) - ALL(1);
  f = PICK(_mm256_cmp_pd(exponent, ALL(0), _CMP_EQ_OQ), less, f);
  Real s = f / (ALL(2) + f), z = s * s, half = ALL(0.5) * f * f;
  Real r = SUM(z, ALL(1.479819860511658591e-01), ALL(1.531383769920937332e-01));
  r = SUM(r, z, ALL(1.818357216161805012e-01));
  r = SUM(r, z, ALL(2.222219843214978396e-01));
  r = SUM(r, z, ALL(2.857142874366239149e-01));
  r = SUM(r, z, ALL(3.999999999940941908e-01));
  r = SUM(r, z, ALL(6.666666666666735130e-01)) * z;
  return exponent * ALL(6.93147180369123816490e-01) +
         (f - (half - (s * (half + r) + exponent * ALL(1.90821492927058770002e-10))));
}

INLINE Real times_power_of_two(Real x, Real k) {
  Whole bits = _mm256_castpd_si256(k + ALL(0x1.8p52));
  return _mm256_castsi256_pd(_mm256_add_epi64(_mm256_castpd_si256(x), _mm256_slli_epi64(bits, 52)));
}

INLINE Real exponential(Real x) {
  Real k = ROUND(x * ALL(1.4426950408889634)), y = ALL(1 / 479001600.0);
  Real r = SUM(k, ALL(-1.90821492927058770002e-10), SUM(k, ALL(-6.93147180369123816490e-01), x));
  y = SUM(y, r, ALL(1 / 39916800.0));
  y = SUM(y, r, ALL(1 / 3628800.0));
  y = SUM(y, r, ALL(1 / 362880.0));
  y = SUM(y, r, ALL(1 / 40320.0));
  y = SUM(y, r, ALL(1 / 5040.0));
  y = SUM(y, r, ALL(1 / 720.0));
  y = SUM(y, r, ALL(1 / 120.0));
  y = SUM(y, r, ALL(1 / 24.0));
  y = SUM(y, r, ALL(1 / 6.0));
  y = SUM(y, r, ALL(0.5));
  y = SUM(y, r, ALL(1));
  return times_power_of_two(SUM(y, r, ALL(1)), k);
}

// ------------------------------------------------------------------ random numbers: xoshiro256+, four at once

typedef struct { Whole s[4]; } Random;

#define TURNED(x, k) _mm256_or_si256(_mm256_slli_epi64(x, k), _mm256_srli_epi64(x, 64 - k))

INLINE Real uniform(Random *g) {  // between 0 and 1, both excluded
  Whole *s = g->s, sum = _mm256_add_epi64(s[0], s[3]), t = _mm256_slli_epi64(s[1], 17);
  s[2] ^= s[0];
  s[3] ^= s[1];
  s[1] ^= s[2];
  s[0] ^= s[3];
  s[2] ^= t;
  s[3] = TURNED(s[3], 45);
  return _mm256_castsi256_pd(_mm256_or_si256(_mm256_srli_epi64(sum, 12), WHOLE(0x3FF0000000000000))) - ALL(1 - 0x1p-53);
}

INLINE Random resume(const Own *b) {
  const uint64_t *s = b->random;
  return (Random){{LOAD_WHOLE(s), LOAD_WHOLE(s + 4), LOAD_WHOLE(s + 8), LOAD_WHOLE(s + 12)}};
}

INLINE void suspend(Own *b, const Random *g) {
  for (int i = 0; i < 4; i++) STORE_WHOLE(b->random + 4 * i, g->s[i]);
}

static uint64_t mixed(uint64_t z) {  // splitmix64
  z = (z ^ z >> 30) * 0xBF58476D1CE4E5B9;
  z = (z ^ z >> 27) * 0x94D049BB133111EB;
  return z ^ z >> 31;
}

static void sow(Own *b, uint64_t seed, uint64_t part) {
  seed = mixed(seed + (part + 1) * 0x9E3779B97F4A7C15);
  for (int i = 0; i < 16; i++) b->random[i] = mixed(seed += 0x9E3779B97F4A7C15);
}

// ------------------------------------------------------------------ how many of n battles have a result of probability p?

// Less than 10 expected: the number whose cumulated probability reaches a number at random. Here p is not over 1/2.
static void draw_few(Own *b, int number) {
  for (int l = number; l < number + 7; l++) {  // the places left in the last eight: over at once
    b->few_n[l] = 0, b->few_ratio[l] = 1, b->few_log[l] = -1, b->few_u[l] = 2, b->few_at[l] = ROOM - 1;
  }
  for (int i = 0; i < number; i += 4) STORE(b->k + i, exponential(LOAD(b->few_n + i) * LOAD(b->few_log + i)));
  const Real one = ALL(1);
  for (int i = 0; i < number; i += 8) {
    Real n0 = LOAD(b->few_n + i), ratio0 = LOAD(b->few_ratio + i), u0 = LOAD(b->few_u + i), p0 = LOAD(b->k + i);
    Real n1 = LOAD(b->few_n + i + 4), ratio1 = LOAD(b->few_ratio + i + 4), u1 = LOAD(b->few_u + i + 4);
    Real p1 = LOAD(b->k + i + 4);
    Real rest0 = one - p0, more0 = LESS(u0, rest0), k0 = ALL(0), rest1 = one - p1, more1 = LESS(u1, rest1), k1 = ALL(0);
    Real j = ALL(0);
    for (int turn = 1; turn < 200 && BITS(OR(more0, more1)); turn++) {
      k0 += AND(more0, one);
      k1 += AND(more1, one);
      Real share = ALL(1.0 / turn);
      p0 *= (n0 - j) * share * ratio0;  // probability of one more
      p1 *= (n1 - j) * share * ratio1;
      j += one;
      rest0 -= p0;
      rest1 -= p1;
      more0 = LESS(u0, rest0);
      more1 = LESS(u1, rest1);
    }
    double k[8];
    STORE(k, _mm256_min_pd(k0, n0));
    STORE(k + 4, _mm256_min_pd(k1, n1));
    for (int l = 0; l < 8; l++) b->part[b->few_at[i + l]] = k[l];
  }
}

/* More: W. Hormann's transformed rejection (The generation of binomial random variates, 1993). A place u and a height v at
 * random give a number k; it is accepted if this height is under the probability of k, once stretched. The probability is
 * compared with (1 + (1/24 - 5pq/12) / npq) / sqrt(2 pi npq), which is never less than the highest one. */
#define HAT                                                                                                      \
  Real half = ALL(0.5), one = ALL(1), q = one - p, np = n * p, npq = np * q, us = half - SIZE(u), us2 = us * us; \
  Real sigma = _mm256_sqrt_pd(npq), s = SUM(ALL(2.53), sigma, ALL(1.15));                                        \
  Real a = SUM(ALL(0.0248), s, SUM(ALL(0.01), p, ALL(-0.0873)));

INLINE Real stirling(Real x) {  // ln k! - (k + 1/2) ln(k + 1) + k + 1 - ln(2 pi) / 2, for x = 1 / (k + 1)
  Real y = x * x;
  return x * (ALL(1 / 12.0) - y * (ALL(1 / 360.0) - y * (ALL(1 / 1260.0) - y * ALL(1 / 1680.0))));
}

// The exact comparison, for the few cases that the next function cannot tell. The refused ones go back to its queue.
static __attribute__((noinline)) int draw_near(Own *b, int number, int queue) {
  for (int l = number; l < number + 3; l++) {  // the places left: accepted at once
    b->near_n[l] = 1000, b->near_p[l] = 0.5, b->near_u[l] = 0, b->near_v[l] = 0.1, b->near_at[l] = ROOM - 1;
  }
  for (int i = 0; i < number; i += 4) {
    Real n = LOAD(b->near_n + i), p = LOAD(b->near_p + i), u = LOAD(b->near_u + i), v = LOAD(b->near_v + i);
    HAT
    Real k = _mm256_floor_pd(SUM((a + a) * (npq * (one / (us * npq))) + s, u, np + half)), nq = n * q;
    Real inside = AND(_mm256_cmp_pd(k, ALL(0), _CMP_GE_OQ), _mm256_cmp_pd(k, n, _CMP_LE_OQ));
    k = _mm256_min_pd(_mm256_max_pd(k, ALL(0)), n);
    Real e = k - np, less1 = (one + e) / np, less2 = (one - e) / nq, k1 = k + one, k2 = (n - k) + one;
    Real height = v * us2 * sigma * SUM(ALL(2.83), s, ALL(5.1)) / (s * SUM(s, us2, a));
    Real limit = ALL(2) + (p * q * half - ALL(1 / 24.0)) / npq - (k1 - half) * logarithm(one + less1, less1) -
                 (k2 - half) * logarithm(one + less2, less2) - stirling(one / k1) - stirling(one / k2);
    double found[4];
    STORE(found, k);
    for (int l = 0; l < 4; l++) b->part[b->near_at[i + l]] = found[l];
    int refused = 15 & ~BITS(AND(inside, _mm256_cmp_pd(logarithm(height, height - one), limit, _CMP_LE_OQ)));
    Whole order = LOAD_WHOLE(packed[refused]);
    push(b->many_n + queue, n, order);
    push(b->many_p + queue, p, order);
    push_whole(b->many_at + queue, LOAD_WHOLE(b->near_at + i), order);
    queue += _mm_popcnt_u32(refused);
  }
  return queue;
}

static void draw_many(Own *b, int queue) {
  Random g = resume(b);
  while (queue) {
    int number = queue, near = 0;
    queue = 0;
    for (int l = number; l < number + 3; l++) {  // the places left
      b->many_n[l] = 0, b->many_p[l] = 0.5, b->many_at[l] = ROOM - 1;
    }
    for (int i = 0; i < number; i += 4) {
      Real n = LOAD(b->many_n + i), p = LOAD(b->many_p + i), u = uniform(&g) - ALL(0.5), v = uniform(&g);
      HAT
      Real t = one / (us * npq), k = _mm256_floor_pd(SUM((a + a) * (npq * t) + s, u, np + half));
      Real e = (k - np) + (half - p);
      STORE(b->k + i, k);
      STORE(b->e + i, e);
      STORE(b->w + i, e * (us * t));
      STORE(b->u + i, u);
      STORE(b->v + i, v);
      STORE(b->height + i, v * us2 * sigma * SUM(ALL(2.83), s, ALL(5.1)));
      STORE(b->limit + i, s * SUM(s, us2, a));
    }
    for (int i = 0; i < number; i += 4) {
      Real n = LOAD(b->many_n + i), p = LOAD(b->many_p + i), e = LOAD(b->e + i), w = LOAD(b->w + i), k = LOAD(b->k + i);
      Real pq = p * (ALL(1) - p), d = ALL(1) - (p + p), w2 = w * w, w4 = w2 * w2, real = LESS(ALL(0), n);
      // ln(probability of k / the one above) = e w (-1/2 + (q-p) w / 6 - ...) + pq w^2 / 2, where w = e / npq
      Real x2 = SUM(w, d * ALL(1 / 6.0), ALL(-0.5)), x6 = SUM(pq * (ALL(1) - pq), ALL(1 / 6.0), ALL(-1 / 30.0));
      Real x4 = SUM(w * d, SUM(pq, ALL(-0.1), ALL(0.05)), SUM(pq, ALL(1 / 4.0), ALL(-1 / 12.0)));
      Real x = SUM(e * w, SUM(w2, SUM(w2, x6, x4), x2), ALL(0.5) * pq * w2);
      Real two = ROUND(x * ALL(1.4426950408889634)), r = SUM(two, ALL(-0.6931471805599453), x), r2 = r * r;
      Real y4 = SUM(r, ALL(1 / 120.0), ALL(1 / 24.0)), y2 = SUM(r, ALL(1 / 6.0), ALL(0.5));
      Real y = SUM(r2, SUM(r2, y4, y2), ALL(1) + r);
      Real limit = LOAD(b->limit + i) * times_power_of_two(y, _mm256_max_pd(two, ALL(-1000)));
      Real over = LOAD(b->height + i) - limit, doubt = limit * (ALL(0.003) + ALL(8) * w4 * w4);  // more than the error
      Real known = AND(LESS(w2, ALL(0.7)), real), no = AND(LESS(doubt, over), known), yes = AND(LESS(over, -doubt), known);
      double found[4];
      STORE(found, k);
      for (int l = 0; l < 4; l++) b->part[b->many_at[i + l]] = found[l];
      int refused = BITS(no), unknown = BITS(BUT(real, OR(yes, no)));
      Whole at = LOAD_WHOLE(b->many_at + i), order = LOAD_WHOLE(packed[refused]);
      push(b->many_n + queue, n, order);
      push(b->many_p + queue, p, order);
      push_whole(b->many_at + queue, at, order);
      queue += _mm_popcnt_u32(refused);
      if (unknown) {
        order = LOAD_WHOLE(packed[unknown]);
        push(b->near_n + near, n, order);
        push(b->near_p + near, p, order);
        push(b->near_u + near, LOAD(b->u + i), order);
        push(b->near_v + near, LOAD(b->v + i), order);
        push_whole(b->near_at + near, at, order);
        near += _mm_popcnt_u32(unknown);
      }
    }
    if (near) queue = draw_near(b, near, queue);
  }
  suspend(b, &g);
}

// ------------------------------------------------------------------ sharing counts between the results of a volley

// Draws the part of the present result of every row
static void draw(Own *b) {
  Random g = resume(b);
  int few = 0, many = 0;
  for (const Row *row = b->row, *end = row + b->rows; row < end; row++) {
    const Result *result = row->result;
    if (result->last) continue;
    Real p = ALL(result->p), ratio = ALL(result->p / (1 - result->p)), log = ALL(result->log);
    Whole at = _mm256_add_epi64(WHOLE(row->start), _mm256_setr_epi64x(0, 1, 2, 3));
    for (int i = row->start, stop = i + row->count; i < stop; i += 4, at = _mm256_add_epi64(at, WHOLE(4))) {
      Real n = LOAD(b->count + i), np = n * p, large = _mm256_cmp_pd(np, ALL(10), _CMP_GE_OQ);
      int chosen = BITS(large);
      Whole order = LOAD_WHOLE(packed[chosen]);
      push(b->many_n + many, n, order);
      STORE(b->many_p + many, p);
      push_whole(b->many_at + many, at, order);
      many += _mm_popcnt_u32(chosen);
      if (chosen == 15) continue;
      // one battle or more: less likely than np
      Real u = uniform(&g), some = LESS(u, np), single = _mm256_cmp_pd(n, ALL(1), _CMP_EQ_OQ);
      STORE(b->part + i, AND(AND(some, single), ALL(1)));
      chosen = BITS(BUT(BUT(some, single), large));
      order = LOAD_WHOLE(packed[chosen]);
      push(b->few_n + few, n, order);
      push(b->few_u + few, u, order);
      STORE(b->few_ratio + few, ratio);
      STORE(b->few_log + few, log);
      push_whole(b->few_at + few, at, order);
      few += _mm_popcnt_u32(chosen);
    }
  }
  suspend(b, &g);
  if (few) draw_few(b, few);
  if (many) draw_many(b, many);
}

INLINE void widen(Box *box, int x0, int x1, int y0, int y1) {
  if (x0 < box->x0) box->x0 = x0;
  if (x1 > box->x1) box->x1 = x1;
  if (y0 < box->y0) box->y0 = y0;
  if (y1 > box->y1) box->y1 = y1;
}

// Shares the counts of all the rows between their results. The places of a row are x if `across`, y if not.
INLINE void share(Own *b, const int across) {
  double *count = b->count;
  int64_t *place = b->place;
  Real ended = ALL(0);
  while (b->rows) {
    draw(b);
    int left = 0;
    for (int r = 0; r < b->rows; r++) {
      Row row = b->row[r];
      const Result *result = row.result++;
      int kept = row.start, stop = row.start + row.count, stride = POINTS, over = row.won && result->to == SUNK;
      double *to = row.won;
      if (!over) {
        const Target *target = b->target + result->to;
        to = target->to + row.row * target->step;
        stride = target->stride;
        int low = (int)place[kept] + target->shift, high = (int)place[stop - 1] + target->shift;
        if (across) widen(target->box, low, high, row.row, row.row);
        else widen(target->box, row.row, row.row, low, high);
      }
      Real other = _mm256_castsi256_pd(WHOLE(-(int64_t)result->next));
      Real all = _mm256_castsi256_pd(WHOLE(-(int64_t)result->last));
      for (int i = row.start; i < stop; i += 4) {
        Real n = LOAD(count + i), part = LOAD(b->part + i), rest = n - part;
        Real here = PICK(all, n, PICK(other, rest, part));
        Whole at = LOAD_WHOLE(place + i);
        double h[4];
        int64_t t[4];
        STORE(h, here);
        STORE_WHOLE(t, _mm256_mul_epu32(at, WHOLE(stride)));
        to[t[0]] += h[0];
        to[t[1]] += h[1];
        to[t[2]] += h[2];
        to[t[3]] += h[3];
        if (over) ended += here;
        rest = n - here;
        int some = BITS(LESS(ALL(0), rest));
        Whole order = LOAD_WHOLE(packed[some]);
        push(count + kept, rest, order);
        push_whole(place + kept, at, order);
        kept += _mm_popcnt_u32(some);
      }
      row.count = kept - row.start;
      for (; kept & 3; kept++) count[kept] = 0, place[kept] = place[row.start];  // the places left in the last four
      b->row[left] = row;
      left += row.count > 0;
    }
    b->rows = left;
  }
  b->ended += ended[0] + ended[1] + ended[2] + ended[3];
  b->items = 0;
}

INLINE void add_row(Own *b, int start, int count, const Result *result, int row, double *won) {
  if (!count) return;
  for (int l = start + count; l & 3; l++) b->count[l] = 0, b->place[l] = b->place[start];
  b->row[b->rows++] = (Row){result, start, count, row, won};
}

// ------------------------------------------------------------------ the volleys

/* A side with v ships afloat fired at least v quads at each of its turns: only what the other side received above this is
 * kept. So the battles do not move when nothing is sunk. The situations of the fleets A and B are a table: a row for each
 * number of shots received by A, a column for each number of shots received by B. */

static const Box NOTHING = {9999, -1, 9999, -1};

INLINE int least(int a, int b) { return a < b ? a : b; }

// The side that starts, with the fleet A, fires at all the fleets B.
static void first_side(Pass *p, Own *b, int A, int turn) {
  int volley = p->afloat[A], received_b = turn * volley, line = p->width[volley];
  if (received_b >= QUADS) return;
  for (int B = 0; B < SUNK; B++) b->box[B] = p->box[A][B];
  for (int B = SUNK - 1; B >= 0; B--) {
    Box box = b->box[B];
    if (box.x1 < 0) continue;
    b->box[B] = NOTHING;
    double *table = p->situations + p->place[A][B];
    int received_a = turn * p->afloat[B], high = box.x1 - box.x0 + 1, space = (high + 3) & ~3;
    for (int to = B; to < SUNK; to++) {
      int shift = turn * (p->afloat[B] - p->afloat[to]);
      b->target[to] = (Target){p->situations + p->place[A][to] + (long)shift * line, 1, line, b->box + to, shift};
    }
    for (int y = box.y0 & ~3; y <= box.y1; y += 4) {  // four columns at once
      int start[4], stop[4];
      for (int l = 0; l < 4; l++) start[l] = b->items + l * space;
      int s0 = start[0], s1 = start[1], s2 = start[2], s3 = start[3];
      for (int x = box.x0; x <= box.x1; x++) {
        double *four = table + x * line + y;
        Real n = LOAD(four);
        int some = BITS(LESS(ALL(0), n));
        if (!some) continue;
        STORE(four, ALL(0));
        __m128d low = _mm256_castpd256_pd128(n), up = _mm256_extractf128_pd(n, 1);
        _mm_storel_pd(b->count + s0, low), b->place[s0] = x, s0 += some & 1;
        _mm_storeh_pd(b->count + s1, low), b->place[s1] = x, s1 += some >> 1 & 1;
        _mm_storel_pd(b->count + s2, up), b->place[s2] = x, s2 += some >> 2 & 1;
        _mm_storeh_pd(b->count + s3, up), b->place[s3] = x, s3 += some >> 3;
      }
      stop[0] = s0, stop[1] = s1, stop[2] = s2, stop[3] = s3;
      for (int l = 0; l < 4; l++) {
        int before = received_b + y + l;
        if (stop[l] > start[l])
          add_row(b, start[l], stop[l] - start[l], p->results + p->first[B][before][volley], y + l,
                  &p->ended[0][A][received_a][4 * least(before + volley, QUADS) - 3 * turn]);
      }
      b->items += 4 * space;
      if (b->items >= ITEMS || b->rows > ROWS - 4) share(b, 1);
    }
    if (b->rows) share(b, 1);
    b->items = 0;
  }
  for (int B = 0; B < SUNK; B++) p->box[A][B] = b->box[B];
}

// The other side, with the fleet B, fires at all the fleets A.
static void second_side(Pass *p, Own *b, int B, int turn) {
  int volley = p->afloat[B], received_a = turn * volley;
  if (received_a >= QUADS) return;
  for (int A = 0; A < SUNK; A++) b->box[A] = p->box[A][B];
  for (int A = SUNK - 1; A >= 0; A--) {
    Box box = b->box[A];
    if (box.x1 < 0) continue;
    b->box[A] = NOTHING;
    double *table = p->situations + p->place[A][B];
    int received_b = (turn + 1) * p->afloat[A], line = p->width[p->afloat[A]];
    for (int to = A; to < SUNK; to++) {
      int shift = (turn + 1) * (p->afloat[A] - p->afloat[to]);
      b->target[to] = (Target){p->situations + p->place[to][B] + shift, p->width[p->afloat[to]], 1, b->box + to, shift};
    }
    for (int x = box.x0; x <= box.x1; x++) {
      int y = box.y0 & ~3, start = b->items, stop = start, before = received_a + x;
      Whole at = _mm256_add_epi64(WHOLE(y), _mm256_setr_epi64x(0, 1, 2, 3));
      for (; y <= box.y1; y += 4, at = _mm256_add_epi64(at, WHOLE(4))) {
        double *four = table + x * line + y;
        Real n = LOAD(four);
        int some = BITS(LESS(ALL(0), n));
        Whole order = LOAD_WHOLE(packed[some]);
        push(b->count + stop, n, order);
        push_whole(b->place + stop, at, order);
        STORE(four, ALL(0));
        stop += _mm_popcnt_u32(some);
      }
      add_row(b, start, stop - start, p->results + p->first[A][before][volley], x,
              &p->ended[1][B][received_b][4 * least(before + volley, QUADS) - 3 * (turn + 1)]);
      b->items = (stop + 3) & ~3;
      if (b->items >= ITEMS || b->rows == ROWS) share(b, 0);
    }
    if (b->rows) share(b, 0);
  }
  for (int A = 0; A < SUNK; A++) p->box[A][B] = b->box[A];
}

// ------------------------------------------------------------------ the scores

// The points of the winner: see scores.py. Those of the cells not hit remain to be drawn: 5 for each of them, and 5 for
// each cell of the ships that were never hit.
static void scores(Pass *p, Own *b, int winner, int fleet) {
  Box box = NOTHING;
  double *points = b->points[winner];
  for (int i = 0; i < SCORES + 300; i++) points[i] = 0;
  for (int received = 0; received < QUADS; received++) {
    double *ended = p->ended[winner][fleet][received];
    int stop = 0, base = 40 + 10 * (SHIP_CELLS - p->cells[fleet]) - 4 * received + (fleet ? 0 : 100) - LOWEST;
    for (int i = 0; i < POINTS; i++) {
      if (ended[i] > 0) b->count[stop] = ended[i], b->place[stop++] = i, ended[i] = 0;
    }
    if (!stop) continue;
    for (int cells = 0; cells < BONUS_CELLS; cells++) b->target[cells] = (Target){points + base + 5 * cells, 0, 1, &box, 0};
    add_row(b, 0, stop, p->results + p->bonus[fleet][received], 0, 0);
    share(b, 1);
  }
  for (int i = 0; i < SCORES; i++) b->counts[winner][i] += (int64_t)points[i];
}

// ------------------------------------------------------------------ the probabilities

typedef struct { int8_t of[KINDS]; } Ships;

// Number of ways to hit h cells of these ships without sinking one: ways[h], the product of the (1+x)^cells - x^cells
static void ways_to_hit(Ships ships, double *ways) {
  for (int h = 0; h <= SHIP_CELLS; h++) ways[h] = !h;
  for (int kind = 0; kind < KINDS; kind++) {
    for (int ship = 0; ship < ships.of[kind]; ship++) {
      for (int h = SHIP_CELLS; h >= 0; h--) {
        double sum = 0, choices = 1;  // among the cells of this ship
        for (int k = 0; k < cells_of[kind] && k <= h; k++) {
          sum += ways[h - k] * choices;
          choices = choices * (cells_of[kind] - k) / (k + 1);
        }
        ways[h] = sum;
      }
    }
  }
}

// Writes the results in the order of their probabilities, each one as its probability among those left
static int write_results(Pass *p, int first, int number, double *chance, int *to) {
  for (int i = 1; i < number; i++) {
    for (int j = i; j && chance[j] > chance[j - 1]; j--) {
      double c = chance[j];
      int t = to[j];
      chance[j] = chance[j - 1], to[j] = to[j - 1], chance[j - 1] = c, to[j - 1] = t;
    }
  }
  double after = 0;
  for (int i = number - 1; i >= 0; i--) {
    double all = after + chance[i], here = chance[i] / all, next = after / all, rarer = here < next ? here : next;
    Real log = logarithm(ALL(1) - ALL(rarer), -ALL(rarer));
    p->results[first + i] = (Result){rarer, log[0], (int16_t)to[i], here > next, i == number - 1};
    after = all;
  }
  return first + number;
}

EXPORTED void prepare(Pass *p) {
  Ships fleet[FLEETS];
  // The states of a fleet: the ships of a state can only be sunk as well in the next ones
  int number = 0;
  for (int code = 0; code < 3 * 16; code++) {
    Ships sunk = {{code / 24, code / 12 % 2, code / 4 % 3, code / 2 % 2, code % 2}};
    p->cells[number] = p->afloat[number] = 0;
    for (int kind = 0; kind < KINDS; kind++) {
      p->cells[number] += sunk.of[kind] * cells_of[kind];
      p->afloat[number] += number_of[kind] - sunk.of[kind];
    }
    fleet[number++] = sunk;
  }
  // Products n (n-1) (n-2)... of k numbers, for n = 4 x quads: number of ordered choices
  double product[QUADS + 1][SHIP_CELLS + 1];
  for (int quads = 0; quads <= QUADS; quads++) {
    product[quads][0] = 1;
    for (int k = 0; k < SHIP_CELLS; k++) product[quads][k + 1] = product[quads][k] * (4 * quads - k);
  }
  // Probability that these ships are sunk, and no other, after some shots
  double sunk[FLEETS][QUADS + 1];
  for (int s = 0; s < FLEETS; s++) {
    double ways[SHIP_CELLS + 1];
    Ships others;
    for (int kind = 0; kind < KINDS; kind++) others.of[kind] = number_of[kind] - fleet[s].of[kind];
    ways_to_hit(others, ways);
    for (int quads = 0; quads <= QUADS; quads++) {
      double sum = 0;
      for (int h = 0, c = p->cells[s], w = SHIP_CELLS - c; h <= w; h++) {
        sum += ways[h] * product[quads][c + h] * product[QUADS - quads][w - h] / product[QUADS][SHIP_CELLS];
      }
      sunk[s][quads] = sum;
    }
  }
  int end = 0;
  for (int s = 0; s < SUNK; s++) {
    // From s to each state t where more ships are sunk
    int next[FLEETS], states = 0;
    double ways[FLEETS][SHIP_CELLS + 1], times[FLEETS];
    for (int t = s; t < FLEETS; t++) {
      Ships more;
      int possible = 1;
      for (int kind = 0; kind < KINDS; kind++) {
        more.of[kind] = fleet[t].of[kind] - fleet[s].of[kind];
        possible &= more.of[kind] >= 0;
      }
      if (!possible) continue;
      ways_to_hit(more, ways[states]);
      times[states] = more.of[2] == 1 && !fleet[s].of[2] ? 2 : 1;  // either of the two destroyers
      next[states++] = t;
    }
    for (int before = 0; before < QUADS; before++) {
      if (!(sunk[s][before] > 0)) continue;
      for (int volley = 1; volley <= 6; volley++) {
        int after = least(before + volley, QUADS), found = 0, to[FLEETS];
        double chance[FLEETS];
        for (int i = 0; i < states; i++) {
          // All the cells of the ships of t are hit: were those of s hit before, and not all those of each other one?
          int c = p->cells[s], all = p->cells[next[i]];
          double sum = 0;
          for (int h = 0; c + h <= all; h++) {
            sum += ways[i][h] * product[before][c + h] * product[after - before][all - c - h];
          }
          double here = times[i] * sunk[next[i]][after] * sum / product[after][all] / sunk[s][before];
          if (here > 0) chance[found] = here, to[found++] = next[i];
        }
        p->first[s][before][volley] = end;
        end = write_results(p, end, found, chance, to);
      }
    }
    // The bonus of a winner in this state: cells not hit, those of the ships never hit counting twice
    double kept[SHIP_CELLS + 1][BONUS_CELLS];  // number of ways, for each number of cells hit
    for (int h = 0; h <= SHIP_CELLS; h++) for (int v = 0; v < BONUS_CELLS; v++) kept[h][v] = !h && !v;
    for (int kind = 0; kind < KINDS; kind++) {
      for (int ship = fleet[s].of[kind]; ship < number_of[kind]; ship++) {
        for (int h = SHIP_CELLS; h >= 0; h--) {
          for (int v = BONUS_CELLS - 1; v >= 0; v--) {
            double sum = 0, choices = 1;
            for (int k = 0, cells = cells_of[kind]; k < cells; k++) {
              int more = cells - k + (k ? 0 : cells);
              if (k <= h && more <= v) sum += kept[h - k][v - more] * choices;
              choices = choices * (cells - k) / (k + 1);
            }
            kept[h][v] = sum;
          }
        }
      }
    }
    for (int quads = 0; quads < QUADS; quads++) {
      if (!(sunk[s][quads] > 0)) continue;
      int found = 0, to[BONUS_CELLS];
      double chance[BONUS_CELLS];
      for (int v = 0; v < BONUS_CELLS; v++) {
        double sum = 0;
        for (int h = 0, c = p->cells[s], w = SHIP_CELLS - c; h <= w; h++) {
          sum += kept[h][v] * product[quads][c + h] * product[QUADS - quads][w - h] / product[QUADS][SHIP_CELLS];
        }
        if (sum > 0) chance[found] = sum / sunk[s][quads], to[found++] = v;
      }
      p->bonus[s][quads] = end;
      end = write_results(p, end, found, chance, to);
    }
  }
  // The places of the situations: with v ships afloat a side fired from v to 6 quads at each turn
  for (int afloat = 0; afloat <= 6; afloat++) {
    for (int turn = 0; turn < QUADS; turn++) {
      int places = least(6 * turn, QUADS - 1) - turn * afloat + 1;
      if (places > p->depth[afloat]) p->depth[afloat] = places;
    }
    p->width[afloat] = (p->depth[afloat] + 3) & ~3;
  }
  int64_t place = 0;
  for (int A = 0; A < SUNK; A++) {
    for (int B = 0; B < SUNK; B++) {
      p->place[A][B] = place;
      p->box[A][B] = NOTHING;
      place += p->depth[p->afloat[B]] * p->width[p->afloat[A]];
    }
  }
}

// ------------------------------------------------------------------ a pass

enum { SCORES_STEP = 1000 };

EXPORTED int64_t pass_memory(void) { return sizeof(Pass); }
EXPORTED int64_t own_memory(void) { return sizeof(Own); }

EXPORTED void begin(Pass *p, uint64_t seed, int64_t battles) {
  p->left = battles;
  p->seed = seed;
  p->step = p->row = 0;
  p->rows = SUNK;
  p->situations[0] = (double)battles;
  p->box[0][0] = (Box){0, 0, 0, 0};
}

// Plays the rows of the present step that no other thread has taken
EXPORTED void play(Pass *p, Own *b) {
  for (int row; (row = __atomic_fetch_add(&p->row, 1, __ATOMIC_RELAXED)) < __atomic_load_n(&p->rows, __ATOMIC_RELAXED);) {
    sow(b, p->seed, (uint64_t)p->step * 128 + row);
    if (p->step == SCORES_STEP) scores(p, b, row / SUNK, row % SUNK);
    else if (p->step % 2) second_side(p, b, row, p->step / 2);
    else first_side(p, b, row, p->step / 2);
  }
  __atomic_fetch_sub(&p->left, (int64_t)b->ended, __ATOMIC_RELAXED);
  b->ended = 0;
}

// Goes to the next step, once all the threads are back; 0 if the pass is over
EXPORTED int next(Pass *p) {
  if (p->step == SCORES_STEP) return 0;
  p->step = p->left ? p->step + 1 : SCORES_STEP;
  p->rows = p->left ? SUNK : 2 * SUNK;
  p->row = 0;
  return 1;
}

// The threads come back as soon as they have finished their row. This pass is lost, and its memory cannot be used again.
EXPORTED void halt(Pass *p) { __atomic_store_n(&p->rows, 0, __ATOMIC_RELAXED); }
