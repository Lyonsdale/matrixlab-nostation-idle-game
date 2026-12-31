// 和 game_test.c 相同，但編成 ESP32-C3 的指令集（RV32IMC、軟體浮點），用 qemu-riscv32 在電腦上跑：
// 確認這種處理器上畫面也逐點相同，並數每張畫面用了幾道指令（tools/test_game.sh rv32）。不用標準函式庫的檔案功能，直接呼叫 Linux。
#include "game.h"

static long sys(long n, long a, long b, long c, long d)
{
    register long a7 __asm__("a7") = n, a0 __asm__("a0") = a, a1 __asm__("a1") = b, a2 __asm__("a2") = c, a3 __asm__("a3") = d;
    __asm__ volatile("ecall" : "+r"(a0) : "r"(a7), "r"(a1), "r"(a2), "r"(a3) : "memory");
    return a0;
}

static uint8_t fb[1024];
static char text[1 << 20];

__attribute__((noinline)) void frame_begin(void) { __asm__ volatile(""); }   // 數指令用的記號：每張畫面開始前經過這裡

static unsigned long long number(const char **p)
{
    unsigned long long v = 0;
    while (**p == ' ') (*p)++;
    while (**p >= '0' && **p <= '9') v = v * 10 + (unsigned)(*(*p)++ - '0');
    return v;
}

void run(long *sp)
{
    const struct tm now = {.tm_hour = 14, .tm_min = 58};
    const char *path = (const char *)sp[2], *p = text;
    const long fd = sp[0] > 1 ? sys(56, -100, (long)path, 0, 0) : -1;       // openat
    long n = 0, got;
    while (fd >= 0 && n < (long)sizeof(text) - 1 && (got = sys(63, fd, (long)(text + n), (long)sizeof(text) - 1 - n, 0)) > 0) n += got;
    if (n <= 0) sys(93, 2, 0, 0, 0);
    const unsigned seed = (unsigned)number(&p), stage = (unsigned)number(&p), kills = (unsigned)number(&p);
    game_init(seed);
    game_test_set(stage, kills, (double)number(&p));
    unsigned icons = 5;
    while (*p == '\n') p++;
    while (*p) {
        const unsigned long long us = number(&p);
        for (; *p && *p != '\n'; p++)
            if (*p >= '0' && *p <= '9') { game_key(*p - '0'); game_release(*p - '0'); }
            else if (*p >= 'g' && *p <= 'm') game_key(*p - 'g');
            else if (*p >= 'r' && *p <= 'x') game_release(*p - 'r');
            else if (*p >= 'a' && *p <= 'f') icons = (unsigned)(*p - 'a');
            else if (*p == 'P' || *p == 'Q') game_test_doze(*p == 'P' ? 3500 : 800);
            else if (*p == 'U' || *p == 'V' || *p == 'M' || *p == 'N' || *p == 'D' || *p == 'E')
                game_timer_key((*p == 'M' || *p == 'N') ? 1 : (*p == 'D' || *p == 'E') ? 2 : 0, *p == 'U' || *p == 'M' || *p == 'D', (double)(us - 11000) / 1e6);
        while (*p == '\n') p++;
        frame_begin();
        game_frame(fb, (double)us / 1e6, &now, true, (int)(icons / 2), icons & 1);
        sys(64, 1, (long)fb, sizeof(fb), 0);                                // write
    }
    frame_begin();
    sys(93, game_test_dropped() ? 1 : 0, 0, 0, 0);                          // exit
}

__asm__(".globl _start\n_start:\n mv a0, sp\n andi sp, sp, -16\n call run\n");
