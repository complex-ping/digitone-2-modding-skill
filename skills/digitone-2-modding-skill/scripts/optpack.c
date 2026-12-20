/* Optimal-parse packer for Elektron's aPLib variant (the stream dnfw codec/aplib.depack reads), after the idea in
 * mischa85/elektron-firmware-tool (cost-optimal forward DP). See references/setup.md "Packer headroom".
 * Forward DP over positions. Each position keeps its K cheapest states with distinct last offsets: a rep match (gamma 2,
 * 3 bits) is cheap only from a path whose last offset fits, so a path a few bits dearer at i can win later. On modded
 * DN2 sections K = 8 saved ~16 KB (MAIN OS) + ~8 KB (section 7) over one state; K = 1 gives the one-state streams byte
 * for byte. No new token kinds: Elektron's own stock streams use rep-after-match too.
 * usage: optpack IN OUT [chain] [PARSE]          (cc -O2 -o optpack optpack.c; -DK=4: half the time, ~0.4 KB less saved)
 * PARSE: the chosen path as varints -- a literal run of n: 2n; a match of L at offset o: 2L + 1, then o. It holds no input
 * bytes: a patcher can ship it and replay it over the user's own input to write OUT exactly, in seconds. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>

#define BIAS 767u
#define FAR 3328u
#define MINM 2u
#define MAXM 2048u
#define MAXOFF 1044480u
#define HS (1 << 16)
#ifndef K
#define K 8                      /* states per position (4: ~0.4 KB less saved, 2x faster) */
#endif

static int gc(uint32_t v) { int n = 0; for (; v; v >>= 1) n++; return 2 * (n - 1); }
static int lcost(uint32_t off, uint32_t L) { uint32_t base = L - 1 - (off > FAR); return base <= 3 ? 2 : 2 + gc(base - 2); }
static int ocost(uint32_t off, uint32_t lo) { return 1 + (off == lo ? 2 : gc((off + BIAS) >> 8) + 8); }

static uint8_t *out; static size_t on, tagp; static int tagb;
static void bit(int v) { if (!tagb) { tagp = on; out[on++] = 0; tagb = 8; } if (v) out[tagp] |= 1 << (tagb - 1); tagb--; }
static void byte(uint8_t v) { out[on++] = v; }
static void gam(uint32_t v) { int w = 0; for (uint32_t t = v; t; t >>= 1) w++; for (int i = w - 2; i >= 0; i--) { bit((v >> i) & 1); bit(i == 0); } }

/* a state at position p: the path's cost in bits, its last offset, the step into p (len 0: a literal from p - 1, else a
 * match of len at offset lo from p - len) and the state there it came from */
typedef struct { uint32_t cost, lo; uint16_t len; uint8_t fs; } St;
static St *S;
static uint8_t *ns;

static void relax(size_t p, uint32_t c, uint32_t lo, uint32_t len, int fs) {
    St *a = S + p * K; int m = ns[p], w = 0;
    for (int k = 0; k < m; k++)
        if (a[k].lo == lo) { if (c < a[k].cost) a[k] = (St){c, lo, (uint16_t)len, (uint8_t)fs}; return; }
    if (m < K) { a[m] = (St){c, lo, (uint16_t)len, (uint8_t)fs}; ns[p] = (uint8_t)(m + 1); return; }
    for (int k = 1; k < K; k++) if (a[k].cost > a[w].cost) w = k;
    if (c < a[w].cost) a[w] = (St){c, lo, (uint16_t)len, (uint8_t)fs};
}

int main(int argc, char **argv) {
    FILE *f = fopen(argv[1], "rb"); fseek(f, 0, 2); size_t n = ftell(f); rewind(f);
    uint8_t *d = malloc(n + 8); if (fread(d, 1, n, f) != n) return 1; fclose(f);
    int chain = argc > 3 ? atoi(argv[3]) : 256;
    S = malloc((n + 1) * K * sizeof(St)); ns = calloc(n + 1, 1);
    int32_t *prev = malloc(n * 4), *head = malloc(HS * 4);
    if (!S || !ns || !prev || !head) { fprintf(stderr, "optpack: out of memory\n"); return 1; }
    for (int i = 0; i < HS; i++) head[i] = -1;
    S[0] = (St){0, 1, 0, 0}; ns[0] = 1;
    for (size_t i = 0; i < n; i++) {
        St *a = S + i * K; int m = ns[i], bk = 0;
        uint32_t cap = n - i > MAXM ? MAXM : (uint32_t)(n - i);
        for (int k = 1; k < m; k++) if (a[k].cost < a[bk].cost) bk = k;
        for (int k = 0; k < m; k++) {                       /* every state: a literal, a rep match */
            uint32_t bi = a[k].cost, loi = a[k].lo;
            relax(i + 1, bi + 9, loi, 0, k);
            if (i + 1 < n && loi <= i && loi <= MAXOFF) {
                uint32_t r = 0; while (r < cap && d[i - loi + r] == d[i + r]) r++;
                for (uint32_t L = (loi > FAR ? MINM + 1 : MINM); L <= r; L++) relax(i + L, bi + ocost(loi, loi) + lcost(loi, L), loi, L, k);
            }
        }
        if (i + 1 < n) {                                    /* new offsets cost the same from any state: from the cheapest */
            uint32_t bi = a[bk].cost, loi = a[bk].lo;
            int32_t j = head[(d[i] << 8) | d[i + 1]]; int c = chain; uint32_t pm = 1;
            while (j >= 0 && c--) {
                uint32_t off = (uint32_t)(i - j);
                if (off > MAXOFF || pm >= cap) break;
                if (d[j + pm] == d[i + pm]) {
                    uint32_t l = 0; while (l < cap && d[j + l] == d[i + l]) l++;
                    if (l > pm) {
                        uint32_t mn = off > FAR ? MINM + 1 : MINM, s = pm + 1 > mn ? pm + 1 : mn;
                        if (off != loi) for (uint32_t L = s; L <= l; L++) relax(i + L, bi + ocost(off, loi) + lcost(off, L), off, L, bk);
                        pm = l;
                    }
                }
                j = prev[j];
            }
            uint32_t h = (d[i] << 8) | d[i + 1]; prev[i] = head[h]; head[h] = (int32_t)i;
        }
    }
    int bk = 0; { St *a = S + n * K; for (int k = 1; k < ns[n]; k++) if (a[k].cost < a[bk].cost) bk = k; }
    size_t np = 0;
    for (size_t p = n; p > 0; ) { St *e = S + p * K + bk; np++; bk = e->fs; p -= e->len ? e->len : 1; }
    uint32_t *pp = malloc(np * 4), *pl = malloc(np * 4), *po = malloc(np * 4);
    bk = 0; { St *a = S + n * K; for (int k = 1; k < ns[n]; k++) if (a[k].cost < a[bk].cost) bk = k; }
    { size_t k = np; for (size_t p = n; p > 0; ) { St *e = S + p * K + bk; --k; pl[k] = e->len; po[k] = e->lo; bk = e->fs; p -= e->len ? e->len : 1; pp[k] = (uint32_t)p; } }
    if (argc > 4) {                          /* the parse */
        FILE *pf = fopen(argv[4], "wb");
        uint32_t run = 0;
#define VAR(v) do { uint32_t v_ = (v); while (v_ >= 0x80) { fputc((int)(v_ & 0x7f) | 0x80, pf); v_ >>= 7; } fputc((int)v_, pf); } while (0)
        for (size_t k = 0; k < np; k++) {
            if (!pl[k]) { run++; continue; }
            if (run) { VAR(2 * run); run = 0; }
            VAR(2 * pl[k] + 1); VAR(po[k]);
        }
        if (run) VAR(2 * run);
        fclose(pf);
    }
    out = malloc(n * 2 + 64);
    uint32_t last = 1;
    for (size_t k = 0; k < np; k++) {
        if (!pl[k]) { bit(1); byte(d[pp[k]]); continue; }
        uint32_t off = po[k], L = pl[k];
        bit(0);
        if (off == last) gam(2); else { uint32_t raw = off + BIAS; gam(raw >> 8); byte(raw & 0xff); last = off; }
        uint32_t base = L - 1 - (off > FAR);
        if (base <= 3) { bit(base >> 1); bit(base & 1); } else { bit(0); bit(0); gam(base - 2); }
    }
    bit(0); gam(0x1000002); byte(0xff);
    f = fopen(argv[2], "wb"); fwrite(out, 1, on, f); fclose(f);
    printf("%s: %zu -> %zu (chain %d, %d states)\n", argv[1], n, on, chain, K);
    return 0;
}
