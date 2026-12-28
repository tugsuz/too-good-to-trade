// filter_itch.c
// Reads one day of the Nasdaq TotalView-ITCH 5.0 feed from standard input. The layout is the one of the
// downloaded files: 2 bytes of length, then the message.
//
// It does two things.
//   1. It counts the messages by type.
//   2. It copies the messages of the chosen symbols, and all system events, to a file.
// The symbols are matched in the stock directory messages (type R), so the same command works for every day.
//
// It builds no order book and it shares no code with the engine. So its counts are an independent check
// of the counts of the engine, and its output file is small enough for the slow Python reference.
//
//   gzip -dc DAY.gz | ./build/filter_itch day_13_symbols.bin QQQ SPY IWM TLT 2> counts.txt
//
// The counts go to standard error.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static unsigned char buf[1 << 24];
static unsigned char keep[65536];

int main(int argc, char **argv) {
    if (argc < 3) { fprintf(stderr, "usage: filter_itch out.bin SYMBOL ...\n"); return 2; }
    FILE *out = fopen(argv[1], "wb");
    if (!out) { perror("out"); return 3; }
    size_t have = 0, pos = 0;
    uint64_t count[256] = {0}, total = 0, kept = 0, first = 0, last = 0;
    for (;;) {
        if (have - pos < 2 + 64) {                       /* fewer bytes left than one message can need: read more */
            memmove(buf, buf + pos, have - pos);
            have -= pos; pos = 0;
            size_t n = fread(buf + have, 1, sizeof buf - have, stdin);
            have += n;
        }
        if (have - pos < 2) break;
        unsigned len = ((unsigned)buf[pos] << 8) | buf[pos + 1];
        if (len == 0 || have - pos < 2 + len) break;     /* end of the stream, or a message cut short */
        const unsigned char *m = buf + pos + 2;
        unsigned locate = ((unsigned)m[1] << 8) | m[2];
        uint64_t ts = 0;
        for (int i = 5; i < 11; i++) ts = (ts << 8) | m[i];
        if (!total) first = ts;
        last = ts; total++; count[m[0]]++;
        if (m[0] == 'R') {
            for (int a = 2; a < argc; a++) {
                size_t L = strlen(argv[a]);
                if (L <= 8 && memcmp(m + 11, argv[a], L) == 0 && (L == 8 || m[11 + L] == ' ')) {
                    keep[locate] = 1;
                    fprintf(stderr, "symbol %s locate %u\n", argv[a], locate);
                }
            }
        }
        if (keep[locate] || m[0] == 'S') { fwrite(buf + pos, 1, 2 + len, out); kept++; }
        pos += 2 + len;
    }
    fclose(out);
    fprintf(stderr, "total %llu kept %llu first_ns %llu last_ns %llu\n", (unsigned long long)total, (unsigned long long)kept,
            (unsigned long long)first, (unsigned long long)last);
    for (int c = 0; c < 256; c++) if (count[c]) fprintf(stderr, "type %c %llu\n", c, (unsigned long long)count[c]);
    return 0;
}
