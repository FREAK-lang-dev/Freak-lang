/* Stress test for kernels/magneto_liveness.S (railgun_gate.py runs it):
 * random block graphs (two successors at most, loops and self edges
 * included) and random backward use/def walks, solved by the kernel on
 * its AVX2 and its scalar path in turn, compared bit for bit with a
 * plain iterative solver written here. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

int mg_k_begin(int blocks, int words);
void mg_k_use(int block, int c);
void mg_k_def(int block, int c);
void mg_k_edge(int from, int to);
int mg_k_solve(void);
size_t mg_k_out(int block, int word);
int mg_k_avx2(void);
void mg_k_force_scalar(int on);

enum { CASES = 2000, MAX_BLOCKS = 64, MAX_VALUES = 400 };

static uint64_t state = 88172645463325252ull;

static unsigned next(unsigned n) {
    state ^= state << 13;
    state ^= state >> 7;
    state ^= state << 17;
    return (unsigned)(state % n);
}

static unsigned char use[MAX_BLOCKS][MAX_VALUES], def[MAX_BLOCKS][MAX_VALUES];
static unsigned char in[MAX_BLOCKS][MAX_VALUES], out[MAX_BLOCKS][MAX_VALUES];
static int succ[MAX_BLOCKS][2];

int main(void) {
    int avx2 = mg_k_avx2();
    long checked = 0;
    for (int t = 0; t < CASES; t++) {
        int blocks = 1 + (int)next(MAX_BLOCKS);
        int values = 1 + (int)next(MAX_VALUES);
        int scalar = (t & 1) || !avx2;
        mg_k_force_scalar(scalar);
        if (mg_k_begin(blocks, (values + 62) / 63) != 0) {
            printf("magneto-liveness: case %d: the kernel refused %d blocks\n", t, blocks);
            return 1;
        }
        for (int b = 0; b < blocks; b++) {
            for (int c = 0; c < values; c++) use[b][c] = def[b][c] = in[b][c] = 0;
            int ops = (int)next(24);
            for (int k = 0; k < ops; k++) {
                int c = (int)next((unsigned)values);
                if (next(2)) {
                    mg_k_def(b, c);
                    def[b][c] = 1;
                    use[b][c] = 0;
                } else {
                    mg_k_use(b, c);
                    use[b][c] = 1;
                }
            }
            for (int s = 0; s < 2; s++) {
                succ[b][s] = next(3) ? (int)next((unsigned)blocks) : -1;
                if (succ[b][s] >= 0) mg_k_edge(b, succ[b][s]);
            }
        }
        mg_k_solve();
        for (int changed = 1; changed;) {
            changed = 0;
            for (int b = blocks - 1; b >= 0; b--) {
                for (int c = 0; c < values; c++) {
                    int o = 0;
                    for (int s = 0; s < 2; s++) o |= succ[b][s] >= 0 && in[succ[b][s]][c];
                    out[b][c] = (unsigned char)o;
                    int n = use[b][c] || (o && !def[b][c]);
                    if (n != in[b][c]) {
                        in[b][c] = (unsigned char)n;
                        changed = 1;
                    }
                }
            }
        }
        for (int b = 0; b < blocks; b++) {
            for (int c = 0; c < values; c++) {
                int got = (int)((mg_k_out(b, c / 63) >> (c % 63)) & 1);
                if (got != out[b][c]) {
                    printf("magneto-liveness: case %d (%s path): block %d value %d is %d, wants %d\n",
                           t, scalar ? "scalar" : "AVX2", b, c, got, out[b][c]);
                    return 1;
                }
                checked++;
            }
        }
    }
    mg_k_force_scalar(0);
    printf("magneto-liveness: %d cases, %ld live-out bits match (AVX2 path %s)\n", CASES, checked,
           avx2 ? "and scalar path" : "unavailable: scalar path only");
    return 0;
}
